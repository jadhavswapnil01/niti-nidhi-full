"""Runs the background jobs on their schedules. Keep one of these running next to the web server:

    python manage.py run_scheduler            # runs forever, checks every 30 seconds
    python manage.py run_scheduler --once     # run whatever is due right now and exit (for cron/Task Scheduler)
    python manage.py run_scheduler --job scheme_sync   # run one job immediately

Intervals come from the SchedulerSetting row that authorities edit in the dashboard, so changes apply
on the next check without restarting anything.
"""
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

from core.jobs import JOBS, due_jobs, run_job, start_due_campaigns
from core.notifications import send_queued


class Command(BaseCommand):
    help = 'Run scheme sync, complaint-deadline and reminder jobs on schedule; start scheduled call campaigns'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true')
        parser.add_argument('--job', choices=sorted(JOBS))
        parser.add_argument('--tick', type=int, default=30, help='seconds between checks')

    def log(self, run):
        self.stdout.write(f"{timezone.localtime():%Y-%m-%d %H:%M:%S} {run.job:<12} {run.status:<8} "
                          f"{run.stats if run.status == 'ok' else run.message}")
        self.stdout.flush()

    def handle(self, *args, **opts):
        if opts['job']:
            self.log(run_job(opts['job'], trigger='manual'))
            return
        self.stdout.write(f"Scheduler started ({', '.join(JOBS)}).")
        self.stdout.flush()
        while True:
            close_old_connections()
            try:
                for name in due_jobs():
                    self.log(run_job(name))
                for name in start_due_campaigns():
                    self.stdout.write(f"{timezone.localtime():%Y-%m-%d %H:%M:%S} campaign     started  {name}")
                    self.stdout.flush()
                sent = send_queued()  # pushes held back during quiet hours
                if sent:
                    self.stdout.write(f"{timezone.localtime():%Y-%m-%d %H:%M:%S} push         sent     {sent} waiting notification(s)")
                    self.stdout.flush()
            except Exception as exc:  # database restart etc. - keep the loop alive
                self.stderr.write(f'scheduler tick failed: {exc}')
            if opts['once']:
                break
            time.sleep(opts['tick'])
