"""English -> Hindi / Marathi with AI4Bharat's IndicTrans2 (open source, MIT), running on this machine.

Texts are cut into sentences (keeping line breaks and list markers such as "1." or "•" exactly where they were),
the sentences are translated in batches on the GPU when there is one, and the pieces are put back together.
Sentences already translated in this run are reused, so boilerplate that repeats across schemes costs nothing.
"""
import contextlib
import logging
import os
import threading
import time
from collections import OrderedDict

import regex as re

from processor import FLORES, finish, prepare

log = logging.getLogger('translator')

# The model: AI4Bharat's IndicTrans2 English -> Indian languages. Pinned to an exact revision so its code and
# weights never change underneath us. Override with TRANSLATOR_MODEL / TRANSLATOR_REVISION.
MODEL = os.getenv('TRANSLATOR_MODEL', 'naklitechie/indictrans2-en-indic-dist-200M')
REVISION = os.getenv('TRANSLATOR_REVISION', 'a814dab1ae6e4ee4c7d785b7e1dcb0ac8e36bcd6')
BEAMS = int(os.getenv('TRANSLATOR_BEAMS', '4'))  # 4 is as good as 5 here and ~25% faster
MAX_TOKENS = int(os.getenv('TRANSLATOR_MAX_TOKENS', '256'))  # what the model was trained on per sentence
BATCH_SIZE = int(os.getenv('TRANSLATOR_BATCH_SIZE', '64'))  # measured on an RTX 4050: bigger batches were slower
# most tokens (sentences x padded length x beams) one GPU batch may start with; the real limit also follows the free
# graphics memory and shrinks after running out of it (see Budget)
BATCH_TOKENS = int(os.getenv('TRANSLATOR_BATCH_TOKENS', '48000'))
MAX_SENTENCE = 450  # longer sentences are cut at ';' or ',' (the model reads up to ~256 tokens at a time)

# ------------------------------------------------------------------ cutting text into sentences
_LATIN = re.compile(r'[A-Za-z]')
# a list marker at the start of a line: "1.", "(2)", "a)", "iv.", "•", "-", "*"
_MARKER = re.compile(r'^(\s*(?:[-–•*●▪◦➢➤►✓✔]+|\(?\d{1,3}[.)]|\(?[a-zA-Z][)]|\(?[ivxIVX]{1,4}[.)])\s+)')
_BOUNDARY = re.compile(r'(?<=[.!?])\s+(?=["\'(\[]?[A-Z0-9₹])')
_ABBREV = {
    'rs', 'no', 'nos', 'dr', 'mr', 'mrs', 'ms', 'smt', 'shri', 'sh', 'kum', 'govt', 'dept', 'i.e', 'e.g', 'etc', 'viz',
    'st', 'sr', 'jr', 'ltd', 'pvt', 'approx', 'max', 'min', 'sl', 's.no', 'yr', 'yrs', 'vol', 'fig', 'sec', 'art', 'ref',
    'co', 'inc', 'vs', 'hrs', 'prof', 'col', 'capt', 'lt', 'hon', 'ph.d', 'u.s', 'u.k', 'p.m', 'a.m', 'a.p', 'u.p',
    'm.p', 'h.p', 'j&k', 'w.e.f', 'p.a', 'b.sc', 'm.sc', 'b.a', 'm.a', 'b.com', 'm.com', 'b.tech', 'm.tech', 'b.e', 'm.e',
}


def _needs(piece):
    return len(_LATIN.findall(piece)) >= 2


# links and e-mail addresses stay exactly as they are: they are cut out before translating
_KEEP = re.compile(r'(https?://\S+|www\.\S+|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|\b[\w-]+\.(?:gov|nic|org|com|in)(?:\.in)?(?:/\S*)?)')


def _tidy(text):
    """Scraped pages glue sentences together ("citizen of India.The applicant", "Form.2. Birth") and put bullets
    mid-line; give them back their spaces and lines so each sentence is translated on its own."""
    text = str(text).replace('\ufeff', '').replace('\u200b', '').replace('\r', '')
    text = re.sub(r'(?<=[a-z)])\.(?=[A-Z][a-z])', '. ', text)
    text = re.sub(r'(?<=[a-z)])\.(?=\d{1,2}\.\s?[A-Z])', '.\n', text)
    # numbered points run together: "...village.2) In the project", "...the farm 3) Seeds", "...a. (ii) The"
    text = re.sub(r'(?<=[a-z.;,:])[ \t]*(?=\(?\d{1,2}\)[ \t]?[A-Z])', '\n', text)
    text = re.sub(r'(?<=[a-z.;,:])[ \t]*(?=\((?:i|ii|iii|iv|v|vi|vii|viii|ix|x)\)[ \t]?[A-Z])', '\n', text)
    text = re.sub(r'(?<=\S)[ \t]*•[ \t]*', '\n• ', text)
    # the next point's number glued to the end of the last one: "Bio-data of the applicant3. Undertaking ...", "SLEC:1."
    text = re.sub(r'(?<=[a-z])(\d{1,2})\.(?=[ \t]+[A-Z]|[ \t]*$)', r'.\n\1.', text, flags=re.M)
    text = re.sub(r'(?<=[:;])[ \t]*(\d{1,2}\.)(?=[ \t]|$)', r'\n\1', text, flags=re.M)
    text = re.sub(r'(?<=\d), (?=\d{2,3}\b)', ',', text)  # "Rs. 20, 000"
    return text


# "2 lakh" = "2 लाख" = "2,00,000": amounts in words become plain figures before comparing
_SCALES = [(re.compile(r'(\d+(?:\.\d+)?)\s*(?:lakhs?|lacs?|लाख\w*)', re.I), 100000),
           (re.compile(r'(\d+(?:\.\d+)?)\s*(?:crores?|करोड़\w*|करोड\w*|कोटी\w*)', re.I), 10 ** 7),
           (re.compile(r'(\d+(?:\.\d+)?)\s*(?:thousand|हज़ार\w*|हजार\w*)', re.I), 1000)]


def numbers(text):
    """The figures in a text, the way a person reads them: "1,20,000" = "1.2 lakh" = "1.20 लाख", "32.00" = "32",
    "Step 03" = "3", "01-04-2018" = "1-4-2018". Used to check that a translation kept every figure."""
    t = str(text).translate(_DEVANAGARI_DIGITS)
    t = re.sub(r'(?<=\d),\s?(?=\d)', '', t)
    for pattern, size in _SCALES:
        t = pattern.sub(lambda m, size=size: str(round(float(m.group(1)) * size)), t)
    t = re.sub(r'(\d)\.0+(?!\d)', r'\1', t)
    return sorted(n.lstrip('0') or '0' for n in re.findall(r'\d+', t))


_DEVANAGARI_DIGITS = {ord(c): str(i) for i, c in enumerate('०१२३४५६७८९')}


def _sentences(line):
    parts = _BOUNDARY.split(line)
    out = []
    for part in parts:
        if out:
            last = out[-1].rstrip().split(' ')[-1].rstrip('.').lower()
            if last in _ABBREV or len(last) == 1:  # "Rs. 5000", "Dr. Ambedkar", initials such as "B. R."
                out[-1] = f'{out[-1]} {part}'
                continue
        out.append(part)
    final = []
    for s in out:
        while len(s) > MAX_SENTENCE:
            cut = max(s.rfind('; ', 0, MAX_SENTENCE), s.rfind(', ', 0, MAX_SENTENCE))
            if cut < MAX_SENTENCE // 3:
                cut = s.rfind(' ', 0, MAX_SENTENCE)
            if cut <= 0:
                break
            final.append(s[:cut + 1].strip())
            s = s[cut + 1:].strip()
        final.append(s)
    return [s for s in final if s]


def plan(text):
    """-> list of pieces: plain strings stay as they are, 1-tuples (sentence,) get translated."""
    pieces = []
    for n, line in enumerate(_tidy(text).split('\n')):
        if n:
            pieces.append('\n')
        if not line.strip():
            pieces.append(line)
            continue
        marker = _MARKER.match(line)
        if marker:
            pieces.append(marker.group(1))
            line = line[marker.end():]
        lead = line[:len(line) - len(line.lstrip())]
        if lead:
            pieces.append(lead)
        for i, sentence in enumerate(_sentences(line.strip())):
            if i:
                pieces.append(' ')
            for j, bit in enumerate(_KEEP.split(sentence)):  # odd bits are links / addresses
                if j % 2 or not _needs(bit):
                    pieces.append(bit)
                else:
                    lead, core, tail = re.match(r'^(\s*)(.*?)(\s*)$', bit, re.S).groups()
                    pieces.extend([lead, (core,), tail])
    return pieces


# ------------------------------------------------------------------ how much goes on the GPU at once
def tokens_of(sentence):
    """Roughly how many model tokens an English sentence becomes (about 3 characters each, plus the tags)."""
    return len(sentence) // 3 + 4


class Budget:
    """How much one GPU batch may hold, counted the way graphics memory fills up: every sentence is padded to the
    longest in its batch, needs room for its answer, and beam search keeps that many copies of each.

    Before, every batch tried the full size again after running out of memory, then split in half: the card was
    full (other programs use it too) and much of its time went into failed tries. Now running out of memory makes
    the budget a quarter smaller and it stays that way; after 20 clean batches in a row it grows 5%, never past
    where it started."""
    SHRINK, GROW, CLEAN_RUN = 0.75, 1.05, 20

    def __init__(self, tokens, floor=2048):
        self.tokens = self.start = max(int(tokens), floor)
        self.floor = floor
        self.clean = 0

    @staticmethod
    def answer_room(longest):
        return min(MAX_TOKENS, int(longest * 2.5) + 16)  # the same room generate() gets

    def cost(self, lengths, beams):
        longest = max(lengths)
        return beams * len(lengths) * (longest + self.answer_room(longest))

    def on_oom(self):
        self.tokens = max(self.floor, int(self.tokens * self.SHRINK))
        self.clean = 0

    def on_ok(self):
        self.clean += 1
        if self.clean >= self.CLEAN_RUN:
            self.clean = 0
            self.tokens = min(self.start, int(self.tokens * self.GROW))


def make_batches(sentences, beams, budget, max_size=BATCH_SIZE):
    """Sentences grouped for the GPU: similar lengths together (less padding), each batch within the budget."""
    batches, batch, lengths = [], [], []
    for s in sorted(sentences, key=len):
        n = tokens_of(s)
        if batch and (len(batch) >= max_size or budget.cost(lengths + [n], beams) > budget.tokens):
            batches.append(batch)
            batch, lengths = [], []
        batch.append(s)
        lengths.append(n)
    if batch:
        batches.append(batch)
    return batches


def start_budget(torch, model):
    """From the graphics memory free now: about 4 x layers x width bytes per token (keys and values of the
    decoder's own and cross attention, in half precision), using 70% of what is free.
    Memory PyTorch keeps cached for reuse counts as free: when this is measured again after the search and speech
    models load, the batches that already ran hold their memory there, and the card alone looks almost full."""
    if next(model.parameters()).device.type != 'cuda':
        return Budget(BATCH_TOKENS)
    free, _ = torch.cuda.mem_get_info()
    free += max(0, torch.cuda.memory_reserved() - torch.cuda.memory_allocated())
    cfg = model.config
    per_token = 4 * getattr(cfg, 'decoder_layers', 18) * getattr(cfg, 'decoder_embed_dim', 512) * 2
    return Budget(min(BATCH_TOKENS, free * 0.7 / per_token))


# ------------------------------------------------------------------ the model
class Turns:
    """One batch at a time on the GPU. A citizen waiting for a page ("urgent") goes before the background
    catch-up, which lets them in between two of its batches."""

    def __init__(self):
        self.cv = threading.Condition()
        self.busy = False
        self.urgent = 0

    @contextlib.contextmanager
    def take(self, urgent):
        with self.cv:
            if urgent:
                self.urgent += 1
            try:
                while self.busy or (not urgent and self.urgent):
                    self.cv.wait()
            finally:
                if urgent:
                    self.urgent -= 1
            self.busy = True
        try:
            yield
        finally:
            with self.cv:
                self.busy = False
                self.cv.notify_all()


class Engine:
    def __init__(self):
        self.ready = False
        self.error = ''
        self.device = ''  # known once the model is loaded: 'cuda' or 'cpu'
        self.gpu = ''  # the graphics card's name
        self.turns = Turns()
        self.memory = OrderedDict()  # (target, sentence) -> translation, newest last
        self.memory_size = 50000
        self.memory_lock = threading.Lock()
        self.stats = {'sentences': 0, 'reused': 0, 'seconds': 0.0, 'out_of_memory': 0}
        self.budget = Budget(BATCH_TOKENS)

    def load(self):
        try:
            import torch
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
            self.torch = torch
            # TRANSLATOR_DEVICE=cpu forces the processor (e.g. a test while the GPU is busy)
            wanted = os.getenv('TRANSLATOR_DEVICE', '').lower()
            self.device = wanted if wanted in ('cpu', 'cuda') else ('cuda' if torch.cuda.is_available() else 'cpu')
            if self.device == 'cuda' and not torch.cuda.is_available():
                self.device = 'cpu'
            self.gpu = torch.cuda.get_device_name(0) if self.device == 'cuda' else ''
            started = time.monotonic()
            log.info('Loading %s (%s) on %s...', MODEL, REVISION[:8], self.device)
            dtype = torch.float16 if self.device == 'cuda' else torch.float32

            def fetch(local):
                tok = AutoTokenizer.from_pretrained(MODEL, revision=REVISION, trust_remote_code=True, local_files_only=local)
                mdl = AutoModelForSeq2SeqLM.from_pretrained(MODEL, revision=REVISION, trust_remote_code=True,
                                                            torch_dtype=dtype, local_files_only=local)
                return tok, mdl
            try:  # the copy downloaded before: starts without the internet
                self.tokenizer, model = fetch(True)
            except OSError:  # first start: download it (about 1.1 GB)
                log.info('Downloading the model (first start)...')
                self.tokenizer, model = fetch(False)
            self.model = model.to(self.device).eval()
            if self.device == 'cpu':
                torch.set_num_threads(max(1, (os.cpu_count() or 2) - 2))
            self.budget = start_budget(torch, self.model)
            self.ready = True
            log.info('Model ready in %.0f s; batches start at %d tokens', time.monotonic() - started, self.budget.tokens)
        except Exception as exc:  # keep the server up so /health can say what is wrong
            log.exception('Could not load the translation model')
            self.error = str(exc)[:500]

    def _generate(self, lines, target, beams):
        torch = self.torch
        inputs = self.tokenizer([prepare(s, target) for s in lines], truncation=True, max_length=MAX_TOKENS,
                                padding='longest', return_tensors='pt', return_attention_mask=True).to(self.device)
        longest = int(inputs['input_ids'].shape[1])
        with torch.inference_mode():
            out = self.model.generate(**inputs, use_cache=True, num_beams=beams, num_return_sequences=1,
                                      max_new_tokens=Budget.answer_room(longest), early_stopping=True)
        decoded = self.tokenizer.batch_decode(out, skip_special_tokens=True, clean_up_tokenization_spaces=True)
        out = []
        for src, d in zip(lines, decoded):
            text = finish(d, target).strip()
            # a figure that changed or went missing would mislead (an amount, an age, a date): keep the English
            if numbers(text) != numbers(src) or not text:
                self.stats['kept_english'] = self.stats.get('kept_english', 0) + 1
                text = src
            out.append(text)
        return out

    def _batch(self, lines, target, beams):
        """Translate one batch. Out of graphics memory: the budget shrinks (and stays smaller for the next
        batches) and this batch is redone in halves."""
        try:
            out = self._generate(lines, target, beams)
            self.budget.on_ok()
            return out
        except self.torch.cuda.OutOfMemoryError:
            self.torch.cuda.empty_cache()
            self.budget.on_oom()
            self.stats['out_of_memory'] += 1
            if len(lines) == 1:
                raise
            mid = len(lines) // 2
            return self._batch(lines[:mid], target, beams) + self._batch(lines[mid:], target, beams)

    def translate(self, texts, target, urgent=False, beams=None):
        """beams: beam search width (1-5); None = BEAMS, the best setting. The background catch-up asks for fewer
        for long scheme text, which is much faster."""
        if target not in FLORES:
            raise ValueError(f'unknown language {target}')
        beams = min(max(int(beams or BEAMS), 1), 5)
        plans = [plan(t) for t in texts]
        wanted = []
        seen = set()
        for pieces in plans:
            for p in pieces:
                if isinstance(p, tuple) and p[0] not in seen:
                    seen.add(p[0])
                    wanted.append(p[0])
        done = {}
        todo = []
        for s in wanted:
            with self.memory_lock:
                hit = self.memory.get((target, s))
            if hit is not None:
                done[s] = hit
                self.stats['reused'] += 1
            else:
                todo.append(s)
        if todo:
            started = time.monotonic()
            # grouped by length (less padding) and sized to the GPU budget, which may shrink between batches
            pending = sorted(todo, key=len)
            while pending:
                batch = make_batches(pending, beams, self.budget)[0]
                pending = pending[len(batch):]
                with self.turns.take(urgent):
                    outputs = self._batch(batch, target, beams)
                for src, out in zip(batch, outputs):
                    done[src] = out
                    self._remember(target, src, out)
            self.stats['sentences'] += len(todo)
            self.stats['seconds'] += time.monotonic() - started
        return [''.join(done[p[0]] if isinstance(p, tuple) else p for p in pieces) for pieces in plans]

    def _remember(self, target, src, out):
        with self.memory_lock:
            self.memory[(target, src)] = out
            if len(self.memory) > self.memory_size:
                self.memory.popitem(last=False)
