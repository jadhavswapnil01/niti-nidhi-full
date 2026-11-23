"""Speed and quality check for the translator: the same sample with different beam widths (and engines).

    .venv\\Scripts\\python bench.py sample.json --beams 4 2 [--target marathi] [--limit 300]

sample.json: a list of English texts (export some with the Django shell). Prints, per setting: sentences per
second, how many sentences were kept in English (a figure could not be carried over), and how close each setting's
output is to the first one's (character n-gram F-score, 100 = identical). Set TRANSLATOR_DEVICE=cpu to run it
while the GPU is busy (speeds are then not comparable with the GPU, quality is).
"""
import argparse
import json
import time
from collections import Counter

from engine import Engine, plan


def chrf(hyp, ref, n=6):
    """Character n-gram F-score (like chrF), 0-100."""
    hyp, ref = hyp.replace(' ', ''), ref.replace(' ', '')
    scores = []
    for k in range(1, n + 1):
        h = Counter(hyp[i:i + k] for i in range(len(hyp) - k + 1))
        r = Counter(ref[i:i + k] for i in range(len(ref) - k + 1))
        if not h or not r:
            continue
        common = sum((h & r).values())
        p, rc = common / sum(h.values()), common / sum(r.values())
        scores.append(0 if not p or not rc else 2 * p * rc / (p + rc))
    return 100 * sum(scores) / len(scores) if scores else 100.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('sample')
    ap.add_argument('--beams', type=int, nargs='+', default=[4, 2])
    ap.add_argument('--target', default='hindi')
    ap.add_argument('--limit', type=int, default=300, help='sentences')
    args = ap.parse_args()

    texts = json.load(open(args.sample, encoding='utf-8'))
    sentences = []
    for t in texts:
        for p in plan(t):
            if isinstance(p, tuple) and p[0] not in sentences:
                sentences.append(p[0])
    sentences = sentences[:args.limit]
    engine = Engine()
    engine.load()
    if not engine.ready:
        raise SystemExit(engine.error)
    print(f'{len(sentences)} sentences on {engine.device} {engine.gpu}')
    first = None
    for beams in args.beams:
        engine.memory.clear()
        kept_before = engine.stats.get('kept_english', 0)
        started = time.monotonic()
        out = engine.translate(sentences, args.target, beams=beams)
        took = time.monotonic() - started
        kept = engine.stats.get('kept_english', 0) - kept_before
        same = '' if first is None else f'  agreement with beams {args.beams[0]}: {sum(chrf(a, b) for a, b in zip(out, first)) / len(out):.1f}'
        print(f'beams {beams}: {len(sentences) / took:.2f} sentences/s ({took:.0f} s), kept in English {kept}{same}')
        if first is None:
            first = out
        json.dump(out, open(f'bench_out_beams{beams}.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)


if __name__ == '__main__':
    main()
