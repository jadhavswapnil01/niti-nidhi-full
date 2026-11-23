"""Create in-app notifications and push them to citizens' phones (Expo's push service, which uses FCM on Android).

When a phone buzzes:
- Every notification appears in the app's bell list straight away.
- The phone push goes out at once, except during quiet hours (authorities set them, default 9 pm to 7 am). Then it
  waits for the morning. Urgent official alerts (urgent news) always go out at once.
- In the morning each citizen gets their waiting pushes, minus anything already read in the app; three or more
  become a single summary push so the phone doesn't buzz again and again.
- Each type has its own Android channel ("Complaint updates", "New schemes & reminders", ...), so people can mute
  one kind without losing the rest.
- Expo's delivery receipts are checked every half hour: phones that uninstalled the app are forgotten, and setup
  problems (such as the FCM key not uploaded to Expo) show up in the dashboard's scheduler card.
"""
import logging
from collections import defaultdict
from datetime import timedelta

import requests
from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone

from .models import DeviceToken, Notification, PushTicket

logger = logging.getLogger(__name__)
EXPO_PUSH_URL = 'https://exp.host/--/api/v2/push/send'
EXPO_RECEIPTS_URL = 'https://exp.host/--/api/v2/push/getReceipts'
EXPO_BATCH = 100  # Expo accepts up to 100 messages per request
SUMMARY_FROM = 3
# the app creates these channels (lib/push.js); keep the ids in sync
CHANNEL = {'complaint_update': 'complaints', 'document_ready': 'documents', 'job_alert': 'jobs',
           'scheme_announcement': 'schemes', 'news': 'news', 'general': 'default'}
SUMMARY_TITLE = {'english': '{n} new updates', 'hindi': '{n} नई सूचनाएं', 'marathi': '{n} नवीन सूचना'}
RECEIPT_HINTS = {
    'InvalidCredentials': 'Expo has no FCM key for this app: upload the Firebase service account key (eas credentials).',
    'MismatchSenderId': 'The app was built with a different Firebase project than the key uploaded to Expo.',
    'MessageRateExceeded': 'Too many pushes to one phone in a short time.',
}


def _is_expo_token(token):
    return token.startswith(('ExponentPushToken', 'ExpoPushToken'))


def _headers():
    h = {'Accept': 'application/json', 'Content-Type': 'application/json'}
    if settings.EXPO_ACCESS_TOKEN:
        h['Authorization'] = f'Bearer {settings.EXPO_ACCESS_TOKEN}'
    return h


# ------------------------------------------------------------------ quiet hours
def quiet_until(now=None):
    """When the current quiet period ends, or None if pushes may go out now."""
    from .models import SchedulerSetting
    s = SchedulerSetting.get()
    start, end = s.quiet_hours_start, s.quiet_hours_end
    if start == end:  # switched off
        return None
    local = timezone.localtime(now or timezone.now())
    h = local.hour
    quiet = (h >= start or h < end) if start > end else (start <= h < end)
    if not quiet:
        return None
    until = local.replace(hour=end, minute=0, second=0, microsecond=0)
    return until if until > local else until + timedelta(days=1)


# ------------------------------------------------------------------ sending
def _message(token, title, body, data, ntype, urgent):
    return {
        'to': token, 'title': title[:178], 'body': body[:500], 'data': data, 'sound': 'default',
        'channelId': 'urgent' if urgent else CHANNEL.get(ntype, 'default'),
        'priority': 'high' if urgent or ntype == 'complaint_update' else 'default',
        'ttl': 12 * 3600 if urgent else 3 * 86400,  # an old warning is worse than none
    }


def _send_expo(messages):
    """Send to Expo in batches. Never raises. Returns how many Expo accepted."""
    if not settings.PUSH_ENABLED or not messages:
        return 0
    accepted = 0
    for i in range(0, len(messages), EXPO_BATCH):
        batch = messages[i:i + EXPO_BATCH]
        try:
            resp = requests.post(EXPO_PUSH_URL, json=batch, headers=_headers(), timeout=10)
            tickets = resp.json().get('data') or []
        except Exception as exc:  # network down, bad JSON, ...
            logger.warning('Push batch failed: %s', exc)
            continue
        keep = []
        for msg, ticket in zip(batch, tickets):
            if ticket.get('status') == 'ok':
                accepted += 1
                if ticket.get('id'):
                    keep.append(PushTicket(ticket_id=ticket['id'], token=msg['to']))
            elif (ticket.get('details') or {}).get('error') == 'DeviceNotRegistered':
                DeviceToken.objects.filter(token=msg['to']).delete()  # app uninstalled
            else:
                logger.warning('Push refused: %s', ticket.get('message'))
        PushTicket.objects.bulk_create(keep, ignore_conflicts=True)
    return accepted


def _tokens_for(user_ids):
    out = defaultdict(list)
    for uid, token in DeviceToken.objects.filter(user_id__in=list(user_ids)).values_list('user_id', 'token'):
        if _is_expo_token(token):
            out[uid].append(token)
    return out


def _data_for(note):
    kind = ContentType.objects.get_for_id(note.related_content_type_id).model if note.related_content_type_id else None
    return {'type': note.notification_type, 'id': str(note.related_object_id) if note.related_object_id else None, 'kind': kind}


def _in_their_language(notes):
    """{notification id: (title, message)} in each recipient's language; English when not translated in time."""
    from .models import CitizenProfile
    from .translation import LANGS, enabled, translate
    if not enabled() or not notes:
        return {}
    langs = dict(CitizenProfile.objects.filter(user_id__in={n.recipient_id for n in notes}).values_list('user_id', 'language'))
    groups = defaultdict(list)
    for n in notes:
        if langs.get(n.recipient_id) in LANGS:
            groups[langs[n.recipient_id]].append(n)
    out = {}
    for lang, group in groups.items():
        try:
            done = translate([x for n in group for x in (n.title, n.message)], lang, wait=6)
        except Exception:  # never hold a push back because of translation
            logger.exception('Could not translate pushes')
            continue
        for n in group:
            out[n.pk] = (done.get(n.title.strip(), n.title), done.get(n.message.strip(), n.message))
    return out


def _push_now(notes, urgent_ids=frozenset()):
    tokens = _tokens_for({n.recipient_id for n in notes})
    texts = _in_their_language([n for n in notes if tokens.get(n.recipient_id)])
    messages = [_message(t, *texts.get(n.pk, (n.title, n.message)), _data_for(n), n.notification_type, n.pk in urgent_ids)
                for n in notes for t in tokens.get(n.recipient_id, [])]
    Notification.objects.filter(pk__in=[n.pk for n in notes]).update(push_state='sent')
    return _send_expo(messages)


def _dispatch(pairs, now=None):
    """pairs: [(notification, urgent)]. Push now, or keep for the morning during quiet hours."""
    if not settings.PUSH_ENABLED or not pairs:
        return
    later = quiet_until(now)
    now_list = [n for n, urgent in pairs if urgent or later is None]
    waiting = [n for n, urgent in pairs if not (urgent or later is None)]
    if waiting:
        Notification.objects.filter(pk__in=[n.pk for n in waiting]).update(push_state='queued', push_after=later)
    if now_list:
        _push_now(now_list, {n.pk for n, urgent in pairs if urgent})


def send_queued(now=None, limit=2000):
    """Run on every scheduler tick: once quiet hours end, send what waited (one summary for 3 or more)."""
    now = now or timezone.now()
    if not settings.PUSH_ENABLED or quiet_until(now):
        return 0
    due = list(Notification.objects.filter(push_state='queued', push_after__lte=now)
               .select_related('recipient__profile').order_by('created_at')[:limit])
    if not due:
        return 0
    claimed = Notification.objects.filter(pk__in=[n.pk for n in due], push_state='queued').update(push_state='sent')
    if not claimed:  # another process got them
        return 0
    read = [n.pk for n in due if n.is_read]
    if read:
        Notification.objects.filter(pk__in=read).update(push_state='skipped')
    by_user = defaultdict(list)
    for n in due:
        if not n.is_read:
            by_user[n.recipient_id].append(n)
    tokens = _tokens_for(by_user)
    texts = _in_their_language([n for uid, notes in by_user.items() if tokens.get(uid) for n in notes])
    messages = []
    for uid, notes in by_user.items():
        for t in tokens.get(uid, []):
            if len(notes) >= SUMMARY_FROM:
                profile = getattr(notes[0].recipient, 'profile', None)
                title = SUMMARY_TITLE.get(getattr(profile, 'language', 'english'), SUMMARY_TITLE['english']).format(n=len(notes))
                body = ' · '.join(texts.get(n.pk, (n.title,))[0] for n in notes[:3]) + (' ...' if len(notes) > 3 else '')
                messages.append(_message(t, title, body, {'type': 'summary', 'id': None, 'kind': None}, 'general', False))
            else:
                messages += [_message(t, *texts.get(n.pk, (n.title, n.message)), _data_for(n), n.notification_type, False)
                             for n in notes]
    _send_expo(messages)
    return sum(len(v) for v in by_user.values())


def check_receipts(now=None):
    """Read Expo's delivery receipts (ready ~15 min after sending, kept 24 h)."""
    now = now or timezone.now()
    if not settings.PUSH_ENABLED:
        return {'note': 'push disabled'}
    PushTicket.objects.filter(created_at__lt=now - timedelta(hours=23)).delete()
    due = list(PushTicket.objects.filter(created_at__lte=now - timedelta(minutes=15)).order_by('created_at')[:3000])
    stats = {'checked': 0, 'delivered': 0, 'errors': {}}
    done = []
    for i in range(0, len(due), 1000):
        part = due[i:i + 1000]
        try:
            r = requests.post(EXPO_RECEIPTS_URL, json={'ids': [t.ticket_id for t in part]}, headers=_headers(), timeout=15)
            receipts = r.json().get('data') or {}
        except Exception as exc:
            logger.warning('Push receipts failed: %s', exc)
            stats['note'] = 'Could not reach Expo; will try again'
            break
        for t in part:
            rec = receipts.get(t.ticket_id)
            if rec is None:
                continue  # not ready yet
            done.append(t.ticket_id)
            stats['checked'] += 1
            if rec.get('status') == 'ok':
                stats['delivered'] += 1
                continue
            code = (rec.get('details') or {}).get('error') or 'Unknown'
            stats['errors'][code] = stats['errors'].get(code, 0) + 1
            if code == 'DeviceNotRegistered':
                DeviceToken.objects.filter(token=t.token).delete()
            if code in RECEIPT_HINTS:
                stats['hint'] = RECEIPT_HINTS[code]
                logger.error('Push delivery problem: %s', RECEIPT_HINTS[code])
    PushTicket.objects.filter(ticket_id__in=done).delete()
    return stats


# ------------------------------------------------------------------ public API
def send_push(user, title, body, data=None):
    """Push without storing a notification (e.g. a test push). Respects nothing but PUSH_ENABLED."""
    tokens = _tokens_for([user.pk]).get(user.pk, [])
    return _send_expo([_message(t, title, body, data or {}, (data or {}).get('type', 'general'), False) for t in tokens])


def _push_data(kind, obj):
    # 'kind' (model name) lets the app open the exact screen, e.g. a job application vs a vacancy
    return {'type': kind, 'id': str(obj.pk) if obj is not None else None,
            'kind': obj._meta.model_name if obj is not None else None}


def _related(obj):
    if obj is None:
        return {}
    return {'related_content_type': ContentType.objects.get_for_model(obj), 'related_object_id': obj.pk}


def notify(user, title, message, notification_type='general', obj=None, push=True, urgent=False):
    if user is None:
        return None
    note = Notification.objects.create(
        recipient=user, title=title, message=message, notification_type=notification_type, **_related(obj))
    if push:
        _dispatch([(note, urgent)])
    return note


def notify_bulk(items, push=True):
    """items: iterable of dicts {user, title, message, type, obj, urgent}. One DB insert + batched pushes.

    Use this for fan-out (new schemes, urgent news) instead of calling notify() in a loop."""
    items = [i for i in items if i.get('user') is not None]
    if not items:
        return 0
    notes = Notification.objects.bulk_create([
        Notification(recipient=i['user'], title=i['title'], message=i['message'],
                     notification_type=i.get('type', 'general'), **_related(i.get('obj')))
        for i in items
    ], batch_size=500)
    if push:
        _dispatch([(n, bool(i.get('urgent'))) for n, i in zip(notes, items)])
    return len(items)


def alert_zilla_parishad(complaint, title, message):
    """Tell every Zilla Parishad officer (on the dashboard) that a complaint is now theirs to handle: a Gram
    Panchayat escalated it, its deadline passed, or its village has no panchayat login yet."""
    from .models import User
    admins = User.objects.filter(role='zilla_parishad_admin', is_active=True)
    return notify_bulk([{'user': u, 'title': title, 'message': message, 'type': 'complaint_update', 'obj': complaint}
                        for u in admins], push=False)
