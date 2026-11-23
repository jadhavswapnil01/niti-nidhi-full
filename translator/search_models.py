"""Search models for Sahayak and the app's scheme search, on this machine's GPU next to the translator.

    bge-m3                (BAAI, MIT)        sentence vectors in 100+ languages; a Marathi question and an English scheme
                                             text land close together. 1024 numbers per text.
    bge-reranker-v2-m3    (BAAI, Apache-2.0) reads a question and a scheme text together and says how well they fit,
                                             0-1. Slower than vectors, so it only re-orders the ~30 best candidates.

Both are pinned to exact revisions and load from the local cache (downloaded once). They are loaded right after the
translation model at start-up. Their requests do not wait for the translator's turn: a citizen waiting for an
answer should not sit behind a long translation batch, and the GPU runs both side by side.
"""
import logging
import os
import threading
import time

log = logging.getLogger('translator')

EMBED_MODEL = os.getenv('SEARCH_EMBED_MODEL', 'BAAI/bge-m3')
EMBED_REVISION = os.getenv('SEARCH_EMBED_REVISION', '5617a9f61b028005a4858fdac845db406aefb181')
RERANK_MODEL = os.getenv('SEARCH_RERANK_MODEL', 'BAAI/bge-reranker-v2-m3')
RERANK_REVISION = os.getenv('SEARCH_RERANK_REVISION', '953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e')
MAX_LENGTH = 512  # tokens per text (scheme passages are cut to fit)
EMBED_BATCH = 32
RERANK_BATCH = 16


class SearchModels:
    def __init__(self):
        self.ready = False
        self.error = ''
        self.lock = threading.Lock()  # one search request on the GPU at a time (they are short)
        self.stats = {'embedded': 0, 'reranked': 0, 'seconds': 0.0}

    def load(self, device=None):
        try:
            import torch
            from transformers import AutoModel, AutoModelForSequenceClassification, AutoTokenizer
            self.torch = torch
            self.device = device or ('cuda' if torch.cuda.is_available() else 'cpu')
            dtype = torch.float16 if self.device == 'cuda' else torch.float32
            started = time.monotonic()

            def get(cls, name, revision):
                try:
                    tok = AutoTokenizer.from_pretrained(name, revision=revision, local_files_only=True)
                    mdl = cls.from_pretrained(name, revision=revision, torch_dtype=dtype, local_files_only=True)
                except OSError:
                    log.info('Downloading %s (first start)...', name)
                    tok = AutoTokenizer.from_pretrained(name, revision=revision)
                    mdl = cls.from_pretrained(name, revision=revision, torch_dtype=dtype)
                return tok, mdl.to(self.device).eval()

            self.embed_tok, self.embed_model = get(AutoModel, EMBED_MODEL, EMBED_REVISION)
            self.rerank_tok, self.rerank_model = get(AutoModelForSequenceClassification, RERANK_MODEL, RERANK_REVISION)
            self.ready = True
            log.info('Search models ready on %s in %.0f s', self.device, time.monotonic() - started)
        except Exception as exc:  # the translator keeps working; Django falls back to its own search
            log.exception('Could not load the search models')
            self.error = str(exc)[:500]

    def _run(self, fn, batches):
        torch = self.torch
        out = []
        started = time.monotonic()
        with self.lock, torch.inference_mode():
            for batch in batches:
                try:
                    out.extend(fn(batch))
                except torch.cuda.OutOfMemoryError:  # the translator is using most of the memory right now
                    torch.cuda.empty_cache()
                    for one in batch:
                        out.extend(fn([one]))
        self.stats['seconds'] += time.monotonic() - started
        return out

    def embed(self, texts):
        """Normalised 1024-number vectors (the [CLS] position, as bge-m3 is trained)."""
        def fn(batch):
            enc = self.embed_tok(batch, padding=True, truncation=True, max_length=MAX_LENGTH, return_tensors='pt').to(self.device)
            vec = self.embed_model(**enc).last_hidden_state[:, 0]
            vec = self.torch.nn.functional.normalize(vec.float(), dim=-1)
            return vec.cpu().tolist()
        out = self._run(fn, [texts[i:i + EMBED_BATCH] for i in range(0, len(texts), EMBED_BATCH)])
        self.stats['embedded'] += len(texts)
        return out

    def rerank(self, query, passages):
        """How well each passage answers the query, 0-1."""
        def fn(batch):
            enc = self.rerank_tok([[query, p] for p in batch], padding=True, truncation=True, max_length=MAX_LENGTH,
                                  return_tensors='pt').to(self.device)
            logits = self.rerank_model(**enc).logits.view(-1).float()
            return self.torch.sigmoid(logits).cpu().tolist()
        out = self._run(fn, [passages[i:i + RERANK_BATCH] for i in range(0, len(passages), RERANK_BATCH)])
        self.stats['reranked'] += len(passages)
        return out
