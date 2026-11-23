"""Translate everything the app shows into Hindi and Marathi now (the scheduler then keeps up with new data).

    python manage.py translate_content                 # until everything is done
    python manage.py translate_content --minutes 30    # stop after 30 minutes (run again to go on)
    python manage.py translate_content --lang hindi

Needs the translation service running (translator/server.py). Already translated text is skipped, so it is safe
to stop and start again.
"""
import time

from django.core.management.base import BaseCommand

from core.translation import LANGS, run_backlog


class Command(BaseCommand):
    help = 'Translate schemes, news, jobs and notifications into Hindi and Marathi'

    def add_arguments(self, parser):
        parser.add_argument('--minutes', type=float, default=0, help='stop after this long (0 = until done)')
        parser.add_argument('--lang', choices=LANGS, action='append', help='only this language (can repeat)')

    def handle(self, *args, **opts):
        langs = tuple(opts['lang'] or LANGS)
        stop = time.monotonic() + opts['minutes'] * 60 if opts['minutes'] else None
        total = 0
        while True:
            left = 300 if stop is None else min(300, stop - time.monotonic())
            if left <= 0:
                break
            stats = run_backlog(seconds=left, langs=langs)
            total += stats.get('translated', 0)
            self.stdout.write(f"{time.strftime('%H:%M:%S')}  translated {total} so far, {stats.get('waiting', 0)} waiting"
                              + (f"  ({stats['note']})" if stats.get('note') else ''))
            self.stdout.flush()
            if stats.get('note') or not stats.get('waiting'):
                break
        self.stdout.write(self.style.SUCCESS(f'Done: {total} texts translated.'))
