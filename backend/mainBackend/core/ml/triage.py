"""Complaint triage: suggests the category and how urgent a complaint is, from its text.

Model: multilingual sentence embedding (meaning, works across English/Hindi/Marathi) + hashed character
n-grams (catches romanised words like "pani", "bijli", "rasta" that the embedding model handles poorly),
fed to two logistic-regression classifiers. Trained by `manage.py train_triage` on the hand-labelled seed set
(core/ml/data/complaints_seed.csv) plus complaints whose category an official confirmed.

On top of the model, plain safety rules force "critical" for clear dangers (live wire, fire, open borewell,
outbreak...). Rules are explainable, so officials see why a complaint was raised.
"""
import csv
import logging
import re
import threading
from datetime import datetime
from pathlib import Path

import numpy as np
from django.conf import settings

from .embeddings import embed

logger = logging.getLogger(__name__)
SEED_CSV = Path(__file__).resolve().parent / 'data' / 'complaints_seed.csv'
PRIORITY_RANK = {'low': 0, 'medium': 1, 'high': 2, 'critical': 3}
SPARSE_WEIGHT = 0.6
_lock = threading.Lock()
_cache = {}

# ---------------------------------------------------------------- safety rules (any language)
SAFETY_RULES = [
    ('live electric wire / electrocution risk',
     r'live wires?|wires? (?:has |have |is |are )?(?:fell|fallen|lying|hanging|snapped)|electric shock|current (?:in|on) (?:the )?(?:pole|water|fence)|sparks?\b'
     r'|तार\s*(?:सड़क\s*पर\s*)?गिर|करंट|चिंगारी|तार\s*(?:रस्त्यावर\s*)?पडल|ठिणग|शॉक|taar\s*(?:road\s*pe\s*)?gir|karant|current lag'),
    # \b does not work inside Devanagari (vowel signs are not word characters), so the edges are spelled out:
    # आग (fire) on its own, not the start of आगे (ahead)
    ('fire', r'fire broke|caught fire|on fire|is burning|(?<![ऀ-ॣ०-ॿ])आग(?![ऀ-ॣ०-ॿ])'
             r'|aag lag'),
    ('building or wall may collapse', r'collapse|may fall any|cracks? in the (?:building|wall)|गिर सकती|ढह|कोसळ|gir sakti'),
    ('open borewell / well', r'open borewell|borewell (?:is )?(?:open|uncovered|not covered)|खुला बोरवेल|उघडी कूपनलिका|borewell khula'),
    ('illness outbreak or contaminated water',
     # दस्त (diarrhoea), but not दस्तावेज़ / दस्तऐवज (document), दस्तखत (signature), दस्तूर (custom)
     r'diarrh|cholera|vomit|outbreak|dengue|typhoid|jaundice|उल्टी|दस्त(?!ाव|ऐव|ख|ूर)|जुलाब|उलट्या|डेंग्यू|डेंगू|कावीळ|dengue'),
    ('animal attack', r'dog bite|snake ?bite|attacking (?:children|people)|कुत्ते.*काट|सर्पदंश|साप चाव|कुत्र.*(?:चाव|हल्ला)|kutte.*kaat'),
    ('injury or death', r'\bdied\b|\bdeath\b|injured|accident|मौत|मृत्यू|मृत्यु|अपघात|दुर्घटना|घायल|जखमी|ghayal'),
    ('pregnant woman / emergency transport', r'pregnan|delivery case|गर्भवती|प्रसूती|प्रसव'),
    ('flood / washed away', r'washed away|\bflood|बाढ़|वाहून गेल|बह गया|beh gaya'),
]
_SAFETY = [(why, re.compile(rx, re.IGNORECASE)) for why, rx in SAFETY_RULES]


def safety_reason(text):
    for why, rx in _SAFETY:
        if rx.search(text or ''):
            return why
    return ''


# ---------------------------------------------------------------- features
def _hasher():
    from sklearn.feature_extraction.text import HashingVectorizer
    return HashingVectorizer(analyzer='char_wb', ngram_range=(2, 4), n_features=2 ** 14,
                             alternate_sign=False, norm='l2', lowercase=True)


# Hindi/Marathi typed in English letters ("nal me pani nahi aa raha") is common on phones but the embedding
# model barely understands it. We spot it by its everyday words and also read a rough Devanagari version.
_ROMAN_HINTS = set('hai hain nahi nahin nhi aahe aahet ahe nahit ka ki ke ko me mein se par pe raha rahi rahe zala zali '
                   'jhala kela keli karo kara milala milali mila mili aaya aayi gaya gayi hota hoti hua hui gaon gav gavat '
                   'pani paani bijli vij light rasta rasta sadak kachra gatar davakhana dawakhana shala shalet master'.split())


def is_romanised_indic(text):
    t = str(text or '')
    if not t.isascii():
        return False
    words = re.findall(r'[a-z]+', t.lower())
    return sum(w in _ROMAN_HINTS for w in words) >= 1


def to_devanagari(text):
    from indic_transliteration import sanscript
    return sanscript.transliterate(str(text).lower(), sanscript.ITRANS, sanscript.DEVANAGARI)


def dense_features(texts):
    """Sentence embeddings; romanised Hindi/Marathi gets the average of its own and its Devanagari reading."""
    dense = embed(texts)
    roman = [i for i, t in enumerate(texts) if is_romanised_indic(t)]
    if roman:
        try:
            alt = embed([to_devanagari(texts[i]) for i in roman])
            mixed = dense[roman] + alt
            dense[roman] = mixed / np.linalg.norm(mixed, axis=1, keepdims=True)
        except ImportError:  # transliteration library missing: plain embedding still works
            pass
    return dense


def features(texts, dense=None):
    from scipy.sparse import csr_matrix, hstack
    dense = dense_features(texts) if dense is None else np.atleast_2d(dense)
    return hstack([csr_matrix(dense), _hasher().transform(texts) * SPARSE_WEIGHT]).tocsr()


def load_seed():
    with open(SEED_CSV, encoding='utf-8') as f:
        return [dict(r) for r in csv.DictReader(f)]


def _classifier():
    from sklearn.linear_model import LogisticRegression
    return LogisticRegression(C=4.0, max_iter=4000, class_weight='balanced')


def evaluate(rows, folds=5, seed=7):
    """Stratified k-fold cross-validation. Returns a dict of metrics (category and priority)."""
    from sklearn.metrics import accuracy_score, f1_score
    from sklearn.model_selection import StratifiedKFold
    texts = [r['text'] for r in rows]
    X = features(texts)
    out = {}
    for target in ('category', 'priority'):
        idx = [i for i, r in enumerate(rows) if r.get(target)]
        y = np.array([rows[i][target] for i in idx])
        Xt = X[idx]
        pred = np.empty(len(idx), dtype=object)
        in_top3 = np.zeros(len(idx), dtype=bool)
        skf = StratifiedKFold(n_splits=min(folds, np.bincount(np.unique(y, return_inverse=True)[1]).min()), shuffle=True, random_state=seed)
        for tr, te in skf.split(Xt, y):
            clf = _classifier().fit(Xt[tr], y[tr])
            proba = clf.predict_proba(Xt[te])
            pred[te] = clf.classes_[proba.argmax(axis=1)]
            top3 = clf.classes_[np.argsort(proba, axis=1)[:, ::-1][:, :3]]
            in_top3[te] = [y[j] in top3[k] for k, j in enumerate(te)]
        langs = np.array([rows[i].get('lang', '') for i in idx])
        out[target] = {
            'n': len(idx),
            'accuracy': round(float(accuracy_score(y, pred)), 3),
            'top3_accuracy': round(float(in_top3.mean()), 3),
            'macro_f1': round(float(f1_score(y, pred, average='macro')), 3),
            'by_language': {lg: round(float(accuracy_score(y[langs == lg], pred[langs == lg])), 3)
                            for lg in sorted(set(langs)) if lg},
            'per_class_f1': dict(zip(sorted(set(y)), [round(float(v), 3) for v in
                                                     f1_score(y, pred, average=None, labels=sorted(set(y)))])),
        }
        if target == 'priority':
            # how often the model is at most one level off (the costly mistakes are bigger jumps)
            dist = np.abs(np.array([PRIORITY_RANK[p] for p in pred]) - np.array([PRIORITY_RANK[t] for t in y]))
            out[target]['within_one_level'] = round(float((dist <= 1).mean()), 3)
    return out


def train(rows):
    texts = [r['text'] for r in rows]
    X = features(texts)
    models = {}
    for target in ('category', 'priority'):
        idx = [i for i, r in enumerate(rows) if r.get(target)]
        models[target] = _classifier().fit(X[idx], np.array([rows[i][target] for i in idx]))
    return models


def artifact_path():
    return Path(getattr(settings, 'ML_TRIAGE_PATH', Path(__file__).resolve().parent / 'artifacts' / 'triage.joblib'))


def save(models, meta, path=None):
    import joblib
    path = Path(path or artifact_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({'models': models, 'meta': {**meta, 'trained_at': datetime.now().isoformat(timespec='seconds')}}, path)
    _cache.clear()
    return path


def _bundle():
    """The trained model, reloaded when the file changes (the scheduler retrains it weekly)."""
    path = artifact_path()
    key = str(path)
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        stamp = None
    cached = _cache.get(key)
    if cached is None or cached[0] != stamp:
        with _lock:
            cached = _cache.get(key)
            if cached is None or cached[0] != stamp:
                if stamp is None:
                    cached = (None, None)
                else:
                    import joblib
                    cached = (stamp, joblib.load(path))
                _cache[key] = cached
    return cached[1]


def model_info():
    b = _bundle()
    return b['meta'] if b else None


def is_ready():
    return _bundle() is not None


def predict(text, dense=None):
    """Returns a suggestion dict, or None when no model has been trained yet."""
    text = str(text or '').strip()
    if not text:
        return None
    reason = safety_reason(text)
    bundle = _bundle()
    if bundle is None:
        return {'category': '', 'category_confidence': None, 'alternatives': [], 'uncertain': True,
                'priority': 'critical' if reason else '', 'priority_confidence': None, 'reason': reason} if reason else None
    X = features([text], dense=dense)
    cat = bundle['models']['category']
    pc = cat.predict_proba(X)[0]
    order = np.argsort(pc)[::-1]
    pri = bundle['models']['priority']
    pp = pri.predict_proba(X)[0]
    p_best = int(np.argmax(pp))
    priority, p_conf = str(pri.classes_[p_best]), float(pp[p_best])
    if reason:
        priority, p_conf = 'critical', max(p_conf, 0.9)
    return {
        'category': str(cat.classes_[order[0]]),
        'category_confidence': round(float(pc[order[0]]), 3),
        'alternatives': [{'category': str(cat.classes_[i]), 'confidence': round(float(pc[i]), 3)} for i in order[1:3]],
        'uncertain': bool(pc[order[0]] < 0.35),
        'priority': priority,
        'priority_confidence': round(p_conf, 3),
        'reason': reason,
    }
