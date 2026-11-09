"""AI help for complaints: category/urgency suggestions, spotting repeat reports, and "me too" support.

Everything here only *suggests* or *raises* - it never lowers a priority or rejects a complaint, and any failure
is logged and ignored so filing a complaint (app or IVR) always works.
"""
import logging
from datetime import timedelta

import numpy as np
from django.conf import settings
from django.db.models import F
from django.utils import timezone

from .ml import triage
from .ml.embeddings import from_bytes, to_bytes
from .models import Complaint, ComplaintHistory, ComplaintSupport, ComplaintVector
from .notifications import notify_bulk

logger = logging.getLogger(__name__)
OPEN = ('pending', 'in_progress', 'escalated')
RANK = triage.PRIORITY_RANK
SAME_PROBLEM_DAYS = 45
REPORTS_FOR_HIGH = 3  # this many citizens reporting the same problem makes it at least "high"


def complaint_text(c):
    return f'{c.title}. {c.description}'.strip()


def _model_name():
    return 'fake-ngrams' if getattr(settings, 'ML_FAKE_EMBEDDINGS', False) else settings.ML_EMBED_MODEL


def _root(c):
    seen = set()
    while c.duplicate_of_id and c.pk not in seen:
        seen.add(c.pk)
        c = c.duplicate_of
    return c


def reports_count(c):
    """Citizens affected: the original reporter, people who filed the same problem again, and 'me too' presses."""
    return 1 + c.duplicates.count() + c.supporters_count


def _raise_priority(c, new, why):
    """Raise (never lower) a complaint's priority, shorten its deadline, and record why in its history."""
    if RANK.get(new, 0) <= RANK.get(c.priority, 0):
        return False
    old = c.priority
    c.priority = new
    c.due_at = min(c.due_at or timezone.now() + timedelta(days=365), c.compute_due_at(timezone.now()))
    ComplaintHistory.objects.create(complaint=c, changed_by=None, old_status=c.status, new_status=c.status,
                                    comments=f'Priority raised from {old} to {new} automatically: {why}.')
    return True


def similar_open(vec, location_id, exclude_id=None, category=None, limit=3):
    """Open complaints from the same place in the last weeks that describe the same problem."""
    if vec is None or not location_id:
        return []
    since = timezone.now() - timedelta(days=SAME_PROBLEM_DAYS)
    rows = ComplaintVector.objects.filter(
        complaint__location_id=location_id, complaint__status__in=OPEN, complaint__created_at__gte=since,
        model_name=_model_name()).exclude(complaint_id=exclude_id).select_related('complaint')
    threshold = settings.ML_SIMILAR_THRESHOLD
    found = []
    for r in rows:
        sim = float(np.dot(vec, from_bytes(r.vector)))
        same_category = category and r.complaint.category == category
        # a little more lenient when the category also matches
        if sim >= threshold + 0.1 or (same_category and sim >= threshold):
            found.append((r.complaint, sim))
    found.sort(key=lambda x: -x[1])
    return found[:limit]


def triage_new_complaint(c):
    """Run right after a complaint is filed: suggestions, automatic raise for dangers, repeat-report link."""
    try:
        text = complaint_text(c)
        vec = triage.dense_features([text])[0]
        ComplaintVector.objects.update_or_create(complaint=c, defaults={'vector': to_bytes(vec), 'model_name': _model_name()})
        fields = []
        pred = triage.predict(text, dense=vec)
        if pred:
            c.ai_category = pred['category'] or ''
            c.ai_category_confidence = pred['category_confidence']
            c.ai_priority = pred['priority'] or ''
            c.ai_reason = (pred['reason'] or '')[:300]
            fields += ['ai_category', 'ai_category_confidence', 'ai_priority', 'ai_reason']
            if pred['reason']:
                if _raise_priority(c, 'critical', f'it mentions a danger ({pred["reason"]})'):
                    fields += ['priority', 'due_at']
            elif pred['priority'] and (pred['priority_confidence'] or 0) >= 0.75:
                if _raise_priority(c, pred['priority'], 'the description reads as urgent'):
                    fields += ['priority', 'due_at']
        same = similar_open(vec, c.location_id, exclude_id=c.pk, category=c.category)
        if same:
            c.duplicate_of = _root(same[0][0])
            fields.append('duplicate_of')
        if fields:
            c.save(update_fields=list(dict.fromkeys(fields + ['updated_at'])))
        if c.duplicate_of_id:
            bump_for_reports(c.duplicate_of)
    except Exception:  # never block filing a complaint
        logger.exception('Triage failed for complaint %s', c.pk)


def backfill_vectors(limit=500):
    """Vectors for recent complaints that have none (filed while the model was unavailable) or an old model's."""
    model = _model_name()
    todo = list(Complaint.objects.filter(created_at__gte=timezone.now() - timedelta(days=SAME_PROBLEM_DAYS))
                .exclude(vector__model_name=model).order_by('-created_at')[:limit])
    if not todo:
        return 0
    vecs = triage.dense_features([complaint_text(c) for c in todo])
    for c, v in zip(todo, vecs):
        ComplaintVector.objects.update_or_create(complaint=c, defaults={'vector': to_bytes(v), 'model_name': model})
    return len(todo)


def bump_for_reports(c):
    n = reports_count(c)
    if n >= REPORTS_FOR_HIGH and _raise_priority(c, 'high', f'{n} citizens reported this problem'):
        c.save(update_fields=['priority', 'due_at', 'updated_at'])


def suggest(text, location_id=None, user=None):
    """Live help while a citizen types: likely category, urgency and complaints already filed about it."""
    text = str(text or '').strip()[:2000]
    if len(text) < 8:
        return {'suggestion': None, 'similar': []}
    vec = triage.dense_features([text])[0]
    pred = triage.predict(text, dense=vec)
    similar = []
    for comp, sim in similar_open(vec, location_id, category=(pred or {}).get('category')):
        root = _root(comp)
        similar.append({
            'id': str(root.id), 'ticket_number': root.ticket_number, 'title': root.title, 'status': root.status,
            'created_at': root.created_at, 'reports': reports_count(root), 'similarity': round(sim, 2),
            'is_mine': bool(user and root.citizen_id == user.id),
            'supported': bool(user and ComplaintSupport.objects.filter(complaint=root, user=user).exists()),
        })
    unique = list({s['id']: s for s in similar}.values())
    return {'suggestion': pred, 'similar': unique}


def add_support(c, user):
    """Returns (created, complaint). Citizens can't support their own complaint or a closed one."""
    c = _root(c)
    if c.citizen_id == user.id:
        raise ValueError('This is your own complaint - you will get its updates already.')
    if c.status not in OPEN:
        raise ValueError('This complaint is already resolved.')
    _, created = ComplaintSupport.objects.get_or_create(complaint=c, user=user)
    if created:
        Complaint.objects.filter(pk=c.pk).update(supporters_count=F('supporters_count') + 1)
        c.refresh_from_db()
        bump_for_reports(c)
    return created, c


def share_resolution(c, notes, by=None):
    """When a complaint is resolved, close its repeat reports too and tell everyone who reported or supported it."""
    now = timezone.now()
    linked = list(c.duplicates.filter(status__in=OPEN))
    for d in linked:
        ComplaintHistory.objects.create(complaint=d, changed_by=by, old_status=d.status, new_status='resolved',
                                        comments=f'Resolved together with {c.ticket_number}.')
        d.status, d.resolved_at, d.category_confirmed = 'resolved', now, True
        d.resolution_notes = f'Same problem as {c.ticket_number}. {notes}'.strip()
        d.save(update_fields=['status', 'resolved_at', 'resolution_notes', 'category_confirmed', 'updated_at'])
    # each repeat reporter is pointed at their own complaint; supporters at the public ticket (via the message)
    from .ivr import is_phone_only, tell_citizen
    by_phone = [d for d in linked if is_phone_only(d)]
    for d in by_phone:  # people who complained on the phone line get an SMS
        tell_citizen(d, 'Complaint resolved', f'Your complaint {d.ticket_number} was resolved together with {c.ticket_number}.')
    alerts = [{'user': d.citizen, 'title': 'Complaint resolved',
               'message': f'Your complaint {d.ticket_number} was resolved together with {c.ticket_number}.',
               'type': 'complaint_update', 'obj': d} for d in linked if d.citizen_id != c.citizen_id and d not in by_phone]
    told = {a['user'].pk for a in alerts} | {c.citizen_id}
    alerts += [{'user': s.user, 'title': 'Problem resolved',
                'message': f'The problem you supported ({c.ticket_number}: "{c.title[:60]}") has been resolved.',
                'type': 'complaint_update', 'obj': None}
               for s in c.supports.select_related('user') if s.user_id not in told]
    notify_bulk(alerts)
    return len(linked), len(alerts)
