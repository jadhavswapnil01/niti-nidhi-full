"""Finding the schemes a question is about, in English, Hindi, Marathi or romanised text.

Used by Sahayak (core/assistant.py) and the app's scheme search. Three ranked lists are merged:

1. keywords: BM25 over each scheme's English text plus its stored Hindi and Marathi translations (name, summary,
   description), so "शेततळे अनुदान" finds "Magel Tyala Shettale" by the words of its Marathi name. Hindi and Marathi
   words are cut to their first letters as well ("शेतकऱ्यांसाठी" and "शेतकरी" share "शेतक"), so endings do not matter.
2. meaning: multilingual sentence embeddings (assistant.py's scheme vectors).
3. names: the question's letters against scheme names, so "sukanya samridhi" still finds "Sukanya Samriddhi".

The lists are merged by Reciprocal Rank Fusion (each list votes 1/(60 + rank)): a scheme ranked well by two lists
beats one ranked first by only one, and no list's raw scores need to be comparable. When the local GPU service is up
(translator/server.py), the best candidates are then re-ranked by a cross-encoder that reads question and scheme
together, which is the most accurate step; without it the merged order is used.

Scores returned are 0-1 confidences, highest first (thresholds in assistant.py use them).
"""
import logging
import math
import re
import threading
import time

import numpy as np
from django.db.models import Count, Max

from . import local_ai
from .models import Scheme, Translation

logger = logging.getLogger(__name__)

RRF_K = 60
CANDIDATES = 100  # from each list
_lock = threading.Lock()
_cache = {}

# ------------------------------------------------------------------ words
_STOP = set((
    'the and for are you your with what which how can get from this that there any about give want need tell scheme '
    'schemes yojana yojna is in of to me my do does i a an or on at by be it we our us need want please some '
    'all who whom will would should could also than then them they he she his her its into get got gets'
).split()) | {
    'के', 'की', 'का', 'को', 'में', 'से', 'और', 'है', 'हैं', 'था', 'थी', 'लिए', 'मुझे', 'मेरे', 'मेरी', 'क्या', 'कैसे', 'योजना',
    'योजनाएं', 'मला', 'माझ्या', 'माझा', 'माझी', 'आहे', 'आहेत', 'साठी', 'काय', 'कसे', 'कशी', 'आणि', 'व', 'या', 'ही', 'हे', 'तो',
    'योजनेसाठी', 'योजनेची', 'कोणती', 'कौन', 'सी', 'वाली', 'मिळेल', 'मिलेगा', 'पाहिजे', 'चाहिए',
}
_WORDS = re.compile(r'[a-z0-9]+|[ऀ-ॣ०-ॿ]+')
_NASAL = re.compile(r'[नमणङञ]्(?=[क-ह])')  # "पेन्शन" and "पेंशन" are the same word


def normalize(text):
    t = str(text or '').lower()
    t = t.replace('‌', '').replace('‍', '').replace('﻿', '').replace('़', '')  # joiners, nukta
    t = t.replace('ऱ', 'र').replace('ँ', 'ं').replace('ॅ', 'े').replace('ॉ', 'ो')
    return _NASAL.sub('ं', t)


def _stem(word):
    if len(word) > 4 and word.endswith('ies'):
        return word[:-3] + 'y'
    if len(word) > 5 and word.endswith('es') and word[-3] in 'sxz':
        return word[:-2]
    if len(word) > 3 and word.endswith('s') and not word.endswith('ss'):
        return word[:-1]
    return word


def tokens(text):
    out = []
    for w in _WORDS.findall(normalize(text)):
        if w in _STOP or len(w) < 2:
            continue
        if w.isascii():
            out.append(_stem(w))
        else:
            out.append(w)
            if len(w) >= 5:  # Hindi/Marathi endings change, the start of the word does not
                out.append('~' + w[:4])
    return out


def trigrams(text):
    t = ' '.join(_WORDS.findall(normalize(text)))
    t = f' {t} '
    return {t[i:i + 3] for i in range(len(t) - 2)}


# ------------------------------------------------------------------ BM25
class Bm25:
    def __init__(self, docs, k1=1.4, b=0.7):
        self.n = len(docs)
        lengths = np.array([len(d) for d in docs], dtype=np.float32)
        self.norm = k1 * (1 - b + b * lengths / max(float(lengths.mean()) if self.n else 1.0, 1.0))
        self.k1 = k1
        postings = {}
        for i, doc in enumerate(docs):
            counts = {}
            for t in doc:
                counts[t] = counts.get(t, 0) + 1
            for t, c in counts.items():
                postings.setdefault(t, ([], []))
                postings[t][0].append(i)
                postings[t][1].append(c)
        self.postings = {t: (np.array(ix, dtype=np.int32), np.array(tf, dtype=np.float32)) for t, (ix, tf) in postings.items()}

    def scores(self, query_tokens):
        out = np.zeros(self.n, dtype=np.float32)
        for t in set(query_tokens):
            hit = self.postings.get(t)
            if hit is None:
                continue
            ix, tf = hit
            idf = math.log(1 + (self.n - len(ix) + 0.5) / (len(ix) + 0.5))
            out[ix] += idf * tf * (self.k1 + 1) / (tf + self.norm[ix])
        return out


# ------------------------------------------------------------------ the index
class Index:
    def __init__(self, rows, translations):
        from .local_ai import scheme_text
        from .scheme_matching import benefit_summary
        self.ids, self.states, docs, self.name_grams = [], [], [], []
        self.passages, self.vector_texts = [], []  # what the GPU re-ranker reads / what its vectors are made from
        for sid, name, tags, description, benefits, eligibility, state in rows:
            summary = benefit_summary(benefits or description)
            extra = [translations.get(t, '') for t in (name, summary, description)]
            text = ' '.join([name, name, name, ' '.join(str(x) for x in (tags or [])[:10]), summary,
                             (description or '')[:600], (eligibility or '')[:400], *extra])
            self.ids.append(sid)
            self.states.append((state or '').lower())
            docs.append(tokens(text))
            self.name_grams.append(trigrams(f"{name} {translations.get(name, '')}"))
            self.vector_texts.append(scheme_text(name, tags, summary, description, eligibility, translations.get(name, '')))
            self.passages.append(scheme_text(name, None, summary, (description or '')[:450], (eligibility or '')[:250],
                                             translations.get(name, '')))
        self.bm25 = Bm25(docs)
        self.row = {sid: i for i, sid in enumerate(self.ids)}

    def allowed(self, state):
        state = (state or '').lower()
        return np.array([s == '' or s == state for s in self.states], dtype=bool)


def _translations(rows):
    from .scheme_matching import benefit_summary
    from .translation import key
    texts = []
    for _, name, _, description, benefits, _, _ in rows:
        texts += [name, benefit_summary(benefits or description), description]
    by_key = {key(t.strip()): t for t in texts if t}
    found = {}
    keys = list(by_key)
    for i in range(0, len(keys), 1000):
        for h, text in Translation.objects.filter(source_hash__in=keys[i:i + 1000], kept=False).values_list('source_hash', 'text'):
            src = by_key[h]
            found[src] = f"{found.get(src, '')} {text}".strip()  # Hindi and Marathi together
    return found


def reset():
    _cache.clear()


def index():
    """The keyword index, rebuilt when schemes change (checked on every search) or translations grew (every minute)."""
    stamp = Scheme.objects.filter(status='active').aggregate(n=Count('id'), t=Max('updated_at'))
    now = time.monotonic()
    have = _cache.get('index')
    if have and have[0] == (stamp['n'], stamp['t']) and now - _cache.get('checked', 0) < 60:
        return have[1]
    translated = Translation.objects.filter(kept=False).count() // 200
    if have and have[0] == (stamp['n'], stamp['t']) and _cache.get('translated') == translated:
        _cache['checked'] = now
        return have[1]
    with _lock:
        rows = list(Scheme.objects.filter(status='active').values_list(
            'id', 'name', 'tags', 'description', 'benefits', 'eligibility', 'state'))
        idx = Index(rows, _translations(rows))
        _cache.update({'index': ((stamp['n'], stamp['t']), idx), 'checked': now, 'translated': translated})
    return idx


# ------------------------------------------------------------------ searching
def _top(scores, mask, n):
    scores = np.where(mask, scores, -np.inf)
    order = np.argsort(-scores)[:n]
    return [i for i in order if np.isfinite(scores[i]) and scores[i] > 0]


def search(query, state='Maharashtra', k=15, qvec=None, extra=''):
    """[(confidence 0-1, Scheme)] best first, for schemes of this state and central ones."""
    from . import assistant
    idx = index()
    if not idx.ids:
        return []
    mask = idx.allowed(state)
    q_tokens = tokens(f'{query} {extra}')
    lists = []

    bm25 = idx.bm25.scores(q_tokens) if q_tokens else np.zeros(len(idx.ids), dtype=np.float32)
    lists.append(_top(bm25, mask, CANDIDATES))
    best_bm25 = float(bm25[mask].max()) if mask.any() and q_tokens else 0.0

    # meaning: the GPU service's multilingual vectors when they are there, else the small CPU model's
    dense = local_ai.dense(query, idx)
    if dense is None:
        dense = np.zeros(len(idx.ids), dtype=np.float32)
        if qvec is None:
            qvec = assistant.query_vector(query)[0]
        ids, mat = assistant._matrix()
        for sid, sim in zip(ids, mat @ qvec if ids else []):
            i = idx.row.get(sid)
            if i is not None:
                dense[i] = sim
    if dense.any():
        lists.append(_top(dense + 1.0, mask & (dense != 0), CANDIDATES))  # +1: cosines can be negative

    q_grams = trigrams(query)
    fuzzy = np.zeros(len(idx.ids), dtype=np.float32)
    if len(q_grams) >= 4:
        for i, grams in enumerate(idx.name_grams):
            if mask[i] and grams:
                fuzzy[i] = len(q_grams & grams) / len(q_grams)
        lists.append(_top(np.where(fuzzy >= 0.5, fuzzy, 0), mask, 30))

    fused = {}
    for ranked in lists:
        for rank, i in enumerate(ranked):
            fused[i] = fused.get(i, 0.0) + 1.0 / (RRF_K + rank + 1)
    order = sorted(fused, key=lambda i: -fused[i])[:max(k, 30)]
    if not order:
        return []

    # a 0-1 confidence: how close in meaning, raised by keyword and name evidence
    def confidence(i):
        kw = float(bm25[i]) / best_bm25 if best_bm25 > 0 else 0.0
        return float(min(1.0, max(0.0, dense[i] + 0.25 * kw + 0.3 * max(0.0, fuzzy[i] - 0.4))))

    reranked = _rerank(query, order, idx)
    if reranked is not None:
        order, scores = reranked
    else:
        scores, cap = [], 1.0
        for i in order:  # follows the merged order, so it never rises down the list
            cap = min(cap, confidence(i))
            scores.append(cap)
    by_id = Scheme.objects.filter(pk__in=[idx.ids[i] for i in order[:k]]).prefetch_related('required_documents').in_bulk()
    return [(round(s, 4), by_id[idx.ids[i]]) for i, s in zip(order[:k], scores[:k]) if idx.ids[i] in by_id]


def _rerank(query, order, idx):
    """(order, scores) from the GPU cross-encoder, or None when it is not available."""
    return local_ai.rerank_schemes(query, order, idx)
