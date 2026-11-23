"""Make schemes searchable by the in-app assistant and the app's scheme search.

    python manage.py build_scheme_index        # vectors for new or changed schemes (the scheduler also does this after each sync)

Two sets: the small CPU model's (always) and the GPU service's multilingual model's (bge-m3, when translator/server.py
is running with its search models). The first run does every scheme (a few minutes on a laptop; about one with the
GPU); later runs only touch what changed.
"""
from django.core.management.base import BaseCommand

from core import local_ai
from core.assistant import index_schemes


class Command(BaseCommand):
    help = 'Embed new or changed schemes for the assistant search'

    def handle(self, *args, **opts):
        n = index_schemes(log=lambda m: self.stdout.write(m))
        self.stdout.write(self.style.SUCCESS(f'{n} scheme(s) indexed.' if n else 'Index already up to date.'))
        if local_ai.available():
            m = local_ai.index_schemes(log=lambda m: self.stdout.write(m))
            self.stdout.write(self.style.SUCCESS(f'{m} scheme(s) given GPU search vectors.' if m else 'GPU search vectors up to date.'))
        else:
            self.stdout.write('GPU search models are not running: skipped their vectors (search works without them).')
