"""Background jobs run by `manage.py run_scheduler` (or on demand from the dashboard).

    scheme_sync  every N minutes (authority sets N, default 30): pull new schemes from the enabled feeds,
                 then alert citizens whose profile matches each new scheme (also covers schemes admins add).
    sla          every 15 minutes: escalate complaints that missed their deadline.
    reminders    hourly: remind citizens about saved schemes whose last date is near; close expired schemes.
    push_check   every 30 minutes: read Expo's delivery receipts (forget uninstalled phones, flag setup problems).
                 Pushes held back during quiet hours are sent on every scheduler tick once the quiet hours end.
    learning     weekly: retrain the complaint model when officials confirmed or corrected new categories,
                 and fill in search vectors that are missing (e.g. if the model was unavailable for a while).
    translate    every 5 minutes: translate new or changed schemes, news, jobs and notifications into Hindi and
                 Marathi with the translation service on this machine (core/translation.py), up to 4 minutes a run.
                 Normally `manage.py translate_worker` does this without pauses and logs its own runs, so this job
                 only starts when the worker is not running.
"""
import contextlib
import logging
import threading
import zlib
from datetime import timedelta

from django.db import close_old_connections, connection
from django.utils import timezone

from .models import (CitizenProfile, JobRun, Notification, SavedScheme, Scheme, SchedulerSetting, User)
from .notifications import notify_bulk
from .scheme_matching import is_worth_alerting

logger = logging.getLogger(__name__)
NUDGE_TITLE = 'New government schemes added'


# ------------------------------------------------------------------ alerts about new schemes
def _quote(name, limit=60):
    return f"“{name[:limit]}{'...' if len(name) > limit else ''}”"


def announce_new_schemes(now=None):
    now = now or timezone.now()
    setting = SchedulerSetting.get()
    new = list(Scheme.objects.filter(announced_at__isnull=True, status='active'))
    if not new:
        return {'new_schemes': 0, 'citizens_alerted': 0, 'nudged': 0}

    alerts, nudged = [], 0
    if setting.notify_new_schemes:
        profiles = CitizenProfile.objects.filter(
            notify_new_schemes=True, user__is_active=True, user__role='citizen').select_related('user')
        for p in profiles:
            prof = p.as_matching_profile()
            picks = []
            for sch in new:
                ok, matched, verdict = is_worth_alerting(sch, prof)
                if ok:
                    picks.append((0 if verdict == 'eligible' else 1, -matched, sch.name, sch))
            if not picks:
                continue
            picks.sort(key=lambda x: x[:3])
            top = [x[3] for x in picks]
            if len(top) == 1:
                msg = f"{_quote(top[0].name)} may suit you. Open it to check eligibility and documents."
                title = 'A new scheme for you'
            else:
                more = f" and {len(top) - 2} more" if len(top) > 2 else ''
                msg = f"{len(top)} new schemes match your profile, including {_quote(top[0].name, 40)}" + \
                      (f", {_quote(top[1].name, 40)}" if len(top) > 1 else '') + more + '.'
                title = 'New schemes for you'
            alerts.append({'user': p.user, 'title': title, 'message': msg, 'type': 'scheme_announcement', 'obj': top[0]})

        # citizens who never filled a profile get at most one gentle nudge a week
        relevant = [s for s in new if not s.state or s.state.lower() == 'maharashtra']
        if relevant:
            recently = Notification.objects.filter(title=NUDGE_TITLE, created_at__gte=now - timedelta(days=7)) \
                .values_list('recipient_id', flat=True)
            for user in User.objects.filter(role='citizen', is_active=True, profile__isnull=True).exclude(pk__in=recently):
                alerts.append({'user': user, 'title': NUDGE_TITLE,
                               'message': f"{len(relevant)} new scheme(s) were added. Fill your profile once and "
                                          f"we'll tell you which ones you qualify for.",
                               'type': 'scheme_announcement', 'obj': None})
                nudged += 1
        notify_bulk(alerts)

    Scheme.objects.filter(pk__in=[s.pk for s in new]).update(announced_at=now)
    return {'new_schemes': len(new), 'citizens_alerted': len(alerts) - nudged, 'nudged': nudged}


# ------------------------------------------------------------------ jobs
def job_scheme_sync():
    from .scheme_sync import sync_all_feeds
    setting = SchedulerSetting.get()
    stats = sync_all_feeds() if setting.scheme_sync_enabled else {'note': 'feed sync disabled by authority'}
    if stats.get('leads'):
        admins = User.objects.filter(role='zilla_parishad_admin', is_active=True)
        notify_bulk([{'user': a, 'title': f"{stats['leads']} possible new scheme(s) to review",
                      'message': 'Spotted in official press releases / news feeds. Review them in Scheme Watch.',
                      'type': 'scheme_announcement', 'obj': None} for a in admins], push=False)
    stats['announce'] = announce_new_schemes()
    try:  # new and changed schemes become searchable by the assistant right away
        from . import local_ai
        from .assistant import index_schemes
        stats['indexed'] = index_schemes(limit=500)
        stats['search_vectors'] = local_ai.index_schemes(limit=500)  # GPU service's model; 0 when it is off
    except Exception as exc:  # the model may be missing on a fresh machine; sync itself still succeeded
        logger.warning('Scheme indexing failed: %s', exc)
    return stats


def job_sla():
    from .management.commands.process_sla import escalate_overdue
    return {'escalated': escalate_overdue()}


def job_reminders(now=None):
    now = now or timezone.now()
    if not SchedulerSetting.get().reminders_enabled:
        return {'note': 'reminders disabled by authority'}
    alerts = []
    soon = SavedScheme.objects.filter(
        scheme__status='active', scheme__application_deadline__gt=now,
        scheme__application_deadline__lte=now + timedelta(days=7)).select_related('scheme', 'user')
    for sv in soon:
        left = sv.scheme.application_deadline - now
        if left <= timedelta(days=1) and not sv.reminded_1d:
            alerts.append({'user': sv.user, 'title': 'Last day to apply',
                           'message': f"Applications for {_quote(sv.scheme.name)} close within 24 hours.",
                           'type': 'scheme_announcement', 'obj': sv.scheme})
            sv.reminded_1d = sv.reminded_7d = True
            sv.save(update_fields=['reminded_1d', 'reminded_7d'])
        elif left > timedelta(days=1) and not sv.reminded_7d:
            alerts.append({'user': sv.user, 'title': 'Scheme deadline coming up',
                           'message': f"{_quote(sv.scheme.name)} closes in {left.days} day(s). Keep your documents ready.",
                           'type': 'scheme_announcement', 'obj': sv.scheme})
            sv.reminded_7d = True
            sv.save(update_fields=['reminded_7d'])
    notify_bulk(alerts)
    closed = Scheme.objects.filter(status='active', application_deadline__lt=now).update(status='closed')
    return {'reminders_sent': len(alerts), 'schemes_closed': closed}


def job_learning():
    from . import complaint_ai
    from .management.commands.train_triage import train_and_save
    from .ml import triage
    from .models import Complaint
    from . import local_ai
    from .assistant import index_schemes
    stats = {'vectors_added': complaint_ai.backfill_vectors(), 'schemes_indexed': index_schemes(),
             'search_vectors': local_ai.index_schemes()}
    info = triage.model_info()
    confirmed = Complaint.objects.filter(category_confirmed=True).count()
    if info is None or confirmed > (info.get('confirmed_complaints') or 0):
        meta = train_and_save(evaluate=False, log=logger.info)
        stats.update({'retrained': True, 'confirmed_complaints': meta['confirmed_complaints']})
    else:
        stats.update({'retrained': False, 'note': 'no new confirmed categories since the last training'})
    return stats


def job_push_check():
    from .notifications import check_receipts
    return check_receipts()


def job_anchor():
    from .chain import anchor_pending
    return anchor_pending()


def job_translate():
    from .translation import run_backlog
    return run_backlog(seconds=240)


# ------------------------------------------------------------------ scheduled calling campaigns
def start_due_campaigns(now=None):
    """Start campaigns an official scheduled for later once their time comes.

    Cheap (one indexed query), so the scheduler calls it on every tick instead of logging a JobRun each time."""
    from .calling import start_campaign
    from .models import BulkCallingCampaign
    now = now or timezone.now()
    started = []
    for c in BulkCallingCampaign.objects.filter(status='scheduled', auto_start=True, scheduled_at__lte=now):
        if not c.recipients.filter(status='pending').exists():
            BulkCallingCampaign.objects.filter(pk=c.pk).update(auto_start=False)  # nobody to call
            continue
        # claim it first so two scheduler processes can never start the same campaign twice
        if not BulkCallingCampaign.objects.filter(pk=c.pk, status='scheduled').update(status='in_progress'):
            continue
        c.refresh_from_db()
        start_campaign(c)
        started.append(c.name)
        if c.created_by_id:
            from .notifications import notify
            notify(c.created_by, 'Scheduled calls started', f"“{c.name[:60]}” is calling {c.recipients.count()} people now.",
                   'general', c, push=False)
    return started


JOBS = {
    'scheme_sync': (job_scheme_sync, lambda s: s.scheme_sync_interval_minutes),
    'sla': (job_sla, lambda s: s.sla_interval_minutes),
    'reminders': (job_reminders, lambda s: 60),
    'learning': (job_learning, lambda s: 7 * 24 * 60),
    'push_check': (job_push_check, lambda s: 30),
    'translate': (job_translate, lambda s: 5),
    'anchor': (job_anchor, lambda s: 2),  # certificates onto the blockchain (core/chain.py)
}


@contextlib.contextmanager
def job_lock(name):
    """Postgres advisory lock so the scheduler and a dashboard 'run now' never run the same job twice."""
    if connection.vendor != 'postgresql':
        yield True
        return
    key = zlib.crc32(f'nitinidhi-job-{name}'.encode())
    with connection.cursor() as cur:
        cur.execute('SELECT pg_try_advisory_lock(%s)', [key])
        got = cur.fetchone()[0]
    try:
        yield got
    finally:
        if got:
            with connection.cursor() as cur:
                cur.execute('SELECT pg_advisory_unlock(%s)', [key])


def run_job(name, trigger='schedule'):
    func, _ = JOBS[name]
    with job_lock(name) as got:
        if not got:
            return JobRun.objects.create(job=name, trigger=trigger, status='skipped',
                                         message='Already running', finished_at=timezone.now())
        run = JobRun.objects.create(job=name, trigger=trigger)
        try:
            run.stats = func() or {}
            run.status = 'ok'
        except Exception as exc:
            logger.exception('Job %s failed', name)
            run.status, run.message = 'error', str(exc)[:2000]
        run.finished_at = timezone.now()
        run.save()
        return run


def run_job_in_background(name, trigger='manual'):
    def _target():
        close_old_connections()
        try:
            run_job(name, trigger)
        finally:
            close_old_connections()
    threading.Thread(target=_target, daemon=True).start()


def due_jobs(now=None):
    now = now or timezone.now()
    setting = SchedulerSetting.get()
    due = []
    for name, (_, interval) in JOBS.items():
        last = JobRun.objects.filter(job=name).exclude(status='skipped').order_by('-started_at').first()
        if not last or now - last.started_at >= timedelta(minutes=max(int(interval(setting)), 1)):
            due.append(name)
    return due


def next_run_times(now=None):
    now = now or timezone.now()
    setting = SchedulerSetting.get()
    out = {}
    for name, (_, interval) in JOBS.items():
        last = JobRun.objects.filter(job=name).exclude(status='skipped').order_by('-started_at').first()
        out[name] = (last.started_at + timedelta(minutes=int(interval(setting)))) if last else now
    return out
