"""Escalate complaints that missed their deadline. Run regularly (every 15-60 minutes):

    python manage.py process_sla
    python manage.py process_sla --loop 30      # keep running, check every 30 minutes
"""
import time

from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import Complaint, ComplaintHistory
from core.ivr import tell_citizen
from core.notifications import alert_zilla_parishad


def escalate_overdue(now=None):
    now = now or timezone.now()
    overdue = Complaint.objects.filter(status__in=['pending', 'in_progress'], due_at__lt=now, auto_escalated=False)
    count = 0
    for c in overdue:
        old = c.status
        c.status = 'escalated'
        c.escalated_to = 'zilla_parishad'
        c.auto_escalated = True
        c.escalation_reason = f"Auto-escalated: not resolved within the {c.priority}-priority deadline."
        c.save()
        ComplaintHistory.objects.create(
            complaint=c, changed_by=None, old_status=old, new_status='escalated', comments=c.escalation_reason)
        tell_citizen(c, 'Complaint escalated',
                     f"Your complaint {c.ticket_number} was not resolved in time and has been escalated to the Zilla Parishad.")
        alert_zilla_parishad(c, f"Missed deadline: {c.ticket_number}",
                             f"{c.location.name}: {c.title[:120]} was not resolved within the {c.priority}-priority "
                             f"deadline and is now with the Zilla Parishad.")
        count += 1
    return count


class Command(BaseCommand):
    help = 'Auto-escalate complaints past their deadline'

    def add_arguments(self, parser):
        parser.add_argument('--loop', type=int, default=0, help='repeat every N minutes')

    def handle(self, *args, **opts):
        while True:
            n = escalate_overdue()
            self.stdout.write(f'{timezone.now():%Y-%m-%d %H:%M} escalated {n} overdue complaint(s)')
            if not opts['loop']:
                break
            time.sleep(opts['loop'] * 60)
