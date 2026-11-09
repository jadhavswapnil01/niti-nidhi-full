"""Make schemes searchable by the in-app assistant.

    python manage.py build_scheme_index        # embed new or changed schemes (the scheduler also does this after each sync)

The first run embeds every scheme (a few minutes on a laptop); later runs only touch what changed.
"""
from django.core.management.base import BaseCommand

from core.assistant import index_schemes


class Command(BaseCommand):
    help = 'Embed new or changed schemes for the assistant search'

    def handle(self, *args, **opts):
        n = index_schemes(log=lambda m: self.stdout.write(m))
        self.stdout.write(self.style.SUCCESS(f'{n} scheme(s) indexed.' if n else 'Index already up to date.'))
