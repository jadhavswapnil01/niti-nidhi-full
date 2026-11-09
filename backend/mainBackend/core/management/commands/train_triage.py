"""Train the complaint triage model (category + urgency suggestions).

    python manage.py train_triage            # cross-validate, print the scores, train on everything, save
    python manage.py train_triage --no-eval  # just retrain (the scheduler does this weekly)

Training data: the hand-labelled seed set in core/ml/data/complaints_seed.csv (English, Hindi, Marathi and
romanised Hindi/Marathi) plus every real complaint whose category an official confirmed (resolved it or
corrected the category). So the model keeps improving as the offices use the dashboard.
"""
import json

from django.conf import settings
from django.core.management.base import BaseCommand

from core.ml import triage
from core.models import Complaint


def training_rows():
    rows = triage.load_seed()
    seed_n = len(rows)
    for c in Complaint.objects.filter(category_confirmed=True).only('title', 'description', 'category'):
        # real complaints teach the category; their priority was chosen by the citizen, so it is not used
        rows.append({'text': f'{c.title}. {c.description}', 'lang': 'real', 'category': c.category, 'priority': ''})
    return rows, seed_n


def train_and_save(evaluate=True, log=print):
    rows, seed_n = training_rows()
    metrics = triage.evaluate(rows) if evaluate else None
    models = triage.train(rows)
    meta = {'seed_rows': seed_n, 'confirmed_complaints': len(rows) - seed_n, 'embed_model': settings.ML_EMBED_MODEL,
            'sparse_weight': triage.SPARSE_WEIGHT, 'metrics': metrics}
    path = triage.save(models, meta)
    log(f'Saved {path} ({seed_n} seed + {len(rows) - seed_n} confirmed complaints)')
    return meta


class Command(BaseCommand):
    help = 'Train the complaint category/urgency model'

    def add_arguments(self, parser):
        parser.add_argument('--no-eval', action='store_true', help='skip cross-validation')

    def handle(self, *args, **opts):
        meta = train_and_save(evaluate=not opts['no_eval'], log=self.stdout.write)
        if meta['metrics']:
            m = meta['metrics']
            self.stdout.write(f"Category: accuracy {m['category']['accuracy']:.0%}, right one in top 3 {m['category']['top3_accuracy']:.0%}, "
                              f"macro F1 {m['category']['macro_f1']:.2f}")
            self.stdout.write(f"  by language: {json.dumps(m['category']['by_language'])}")
            self.stdout.write(f"Urgency: accuracy {m['priority']['accuracy']:.0%}, within one level {m['priority']['within_one_level']:.0%}")
