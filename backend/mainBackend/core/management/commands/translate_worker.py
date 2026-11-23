"""Keeps translating into Hindi and Marathi all the time (started and stopped by run/start-backend.ps1 and
run/stop-backend.ps1).

The scheduler's 'translate' job only works 4 minutes in every 5, and the gap between runs leaves the graphics card
idle. This worker goes straight from one 4-minute window to the next while there is anything waiting, and pages a
citizen is opening still go first (the translation service lets them in between its batches).

Each window is logged as a 'translate' job run (trigger 'worker'), so the dashboard's Scheme Watch page shows the
progress as before. Because the last translate run is then always recent, the scheduler does not start its own
translate job; if this worker stops, the scheduler takes over again within 5 minutes.

    python manage.py translate_worker              # runs until stopped
    python manage.py translate_worker --once       # one window, then stop
"""
import logging
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

from core.jobs import job_lock
from core.models import JobRun
from core.translation import LANGS, run_backlog

logger = logging.getLogger(__name__)
WINDOW = 240  # seconds of work per logged run
IDLE = 120  # nothing waiting: look again after this long
DOWN = 30  # translation service not answering: look again after this long


def work_once(seconds=WINDOW, langs=LANGS):
    """One window of work, logged like a scheduler run. Returns the JobRun, or None when the scheduler or a
    dashboard 'run now' is translating at this moment."""
    with job_lock('translate') as got:  # the same lock as the scheduler's job: never both at once
        if not got:
            return None
        run = JobRun.objects.create(job='translate', trigger='worker')
        try:
            run.stats = run_backlog(seconds=seconds, langs=langs)
            run.status = 'ok'
        except Exception as exc:
            logger.exception('Translation window failed')
            run.status, run.message = 'error', str(exc)[:2000]
        run.finished_at = timezone.now()
        run.save()
        return run


class Command(BaseCommand):
    help = 'Translate new and old text into Hindi and Marathi continuously while the translation service is free'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='one window, then stop')

    def handle(self, *args, **opts):
        while True:
            close_old_connections()
            run = work_once()
            if run:
                stats = run.stats or {}
                self.stdout.write(f"{time.strftime('%H:%M:%S')}  {run.status}: translated {stats.get('translated', 0)}, "
                                  f"{stats.get('waiting', 0)} waiting" + (f"  ({stats['note']})" if stats.get('note') else ''))
                self.stdout.flush()
            if opts['once']:
                return
            if not run:
                time.sleep(DOWN)  # someone else is translating right now
            elif run.status != 'ok' or (run.stats or {}).get('note'):
                time.sleep(DOWN)
            elif not (run.stats or {}).get('waiting'):
                time.sleep(IDLE)
