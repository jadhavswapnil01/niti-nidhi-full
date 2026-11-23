"""How well Sahayak's search finds the right schemes and help notes (no Gemini call, no quota used).

    python manage.py assistant_eval            # summary
    python manage.py assistant_eval --misses   # also every question it got wrong

Questions and the answers expected for them are in core/ml/data/assistant_eval.json (English, Hindi, Marathi and
romanised text). Reports:
  schemes@5   share of scheme questions with an expected scheme among the first 5 found
  schemes@1   ... as the very first
  MRR         mean of 1/rank of the first expected scheme (1.0 = always first)
  help        share of help questions given the right help note
  false help  share of scheme questions wrongly given a help note (e.g. the "fraud" note for a housing question)
  small talk  share of greetings/thanks answered at once without the LLM
  latency     search time per question (p50 / p90)
"""
import json
import statistics
import time
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

EVAL_FILE = Path(settings.BASE_DIR) / 'core' / 'ml' / 'data' / 'assistant_eval.json'


def _rank(names, expected):
    for i, name in enumerate(names):
        if any(e.lower() in name.lower() for e in expected):
            return i + 1
    return None


def evaluate(cases=None):
    from core import assistant
    cases = cases if cases is not None else json.loads(EVAL_FILE.read_text(encoding='utf-8'))
    rows, times = [], []
    for case in cases:
        q, lang = case['q'], case.get('lang', 'english')
        if lang == 'romanised':
            lang = 'english'
        if case.get('smalltalk'):
            quick = getattr(assistant, 'quick_reply', None)
            rows.append({**case, 'ok': bool(quick and quick(q, lang))})
            continue
        started = time.perf_counter()
        found = assistant.find(q, None, lang)
        times.append(time.perf_counter() - started)
        names = [s.name for _, s, _, _ in found['schemes']]
        help_id = found['help']['id'] if found['help'] else None
        row = {**case, 'found': names[:5], 'help_found': help_id}
        if 'schemes' in case:
            row['rank'] = _rank(names[:5], case['schemes'])
        if 'help' in case:
            row['help_ok'] = help_id == case['help']
        rows.append(row)
    scheme_rows = [r for r in rows if 'schemes' in r]
    help_rows = [r for r in rows if r.get('help') is not None]
    no_help_rows = [r for r in rows if 'schemes' in r and 'help' not in r or r.get('help', 'x') is None]
    talk = [r for r in rows if r.get('smalltalk')]
    times.sort()
    return {
        'schemes@5': sum(1 for r in scheme_rows if r['rank']) / max(len(scheme_rows), 1),
        'schemes@1': sum(1 for r in scheme_rows if r['rank'] == 1) / max(len(scheme_rows), 1),
        'mrr': sum(1 / r['rank'] for r in scheme_rows if r['rank']) / max(len(scheme_rows), 1),
        'help': sum(1 for r in help_rows if r['help_ok']) / max(len(help_rows), 1),
        'false_help': sum(1 for r in no_help_rows if r.get('help_found')) / max(len(no_help_rows), 1),
        'small_talk': sum(1 for r in talk if r['ok']) / max(len(talk), 1),
        'p50_ms': 1000 * statistics.median(times) if times else 0,
        'p90_ms': 1000 * times[int(0.9 * (len(times) - 1))] if times else 0,
        'rows': rows,
    }


class Command(BaseCommand):
    help = "Measure how well Sahayak's search finds the right schemes and help notes"

    def add_arguments(self, parser):
        parser.add_argument('--misses', action='store_true', help='list every question answered wrongly')
        parser.add_argument('--json', help='also write the full result to this file')

    def handle(self, *args, **opts):
        from core import assistant
        assistant.find('warm up', None, 'english')  # loads the models first, so latency is per question
        res = evaluate()
        self.stdout.write(
            f"schemes@5 {res['schemes@5']:.0%}  schemes@1 {res['schemes@1']:.0%}  MRR {res['mrr']:.2f}  "
            f"help {res['help']:.0%}  false help {res['false_help']:.0%}  small talk {res['small_talk']:.0%}  "
            f"latency p50 {res['p50_ms']:.0f} ms / p90 {res['p90_ms']:.0f} ms")
        if opts['misses']:
            for r in res['rows']:
                bad = ('schemes' in r and not r.get('rank')) or (r.get('help') is not None and not r.get('help_ok')) \
                    or (r.get('help', 'x') is None and r.get('help_found')) or (r.get('smalltalk') and not r.get('ok'))
                if bad:
                    self.stdout.write(f"  MISS [{r.get('lang')}] {r['q']}  -> {r.get('found', '')} help={r.get('help_found')}")
        if opts['json']:
            Path(opts['json']).write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
