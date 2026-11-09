"""Phone pushes: quiet hours, the morning send-out, urgent alerts, Android channels, receipts and logout."""
from datetime import datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from . import notifications
from .models import CitizenProfile, DeviceToken, Notification, PushTicket, SchedulerSetting, User

IST = ZoneInfo('Asia/Kolkata')


def at(hour, minute=0, day=10):
    return datetime(2026, 11, day, hour, minute, tzinfo=IST)


def expo_ok(n=1):
    reply = mock.Mock(status_code=200)
    reply.json.return_value = {'data': [{'status': 'ok', 'id': f'ticket-{i}'} for i in range(n)]}
    return reply


@override_settings(PUSH_ENABLED=True, EXPO_ACCESS_TOKEN='')
class PushTimingTests(TestCase):
    def setUp(self):
        self.asha = User.objects.create_user('asha_push', password='Pass@12345', role='citizen', phone_number='+919000000601')
        CitizenProfile.objects.create(user=self.asha, language='marathi')
        DeviceToken.objects.create(user=self.asha, token='ExponentPushToken[asha]', platform='android')

    def notify_at(self, when, **kw):
        with mock.patch('core.notifications.timezone.now', return_value=when), \
                mock.patch('core.notifications.requests.post', return_value=expo_ok()) as post:
            note = notifications.notify(self.asha, kw.pop('title', 'Complaint update'), 'Work has started', kw.pop('type', 'complaint_update'), **kw)
        return note, post

    def test_quiet_hours_window(self):
        self.assertIsNone(notifications.quiet_until(at(10)))
        self.assertEqual(notifications.quiet_until(at(23)), at(7, day=11))
        self.assertEqual(notifications.quiet_until(at(2)), at(7))
        SchedulerSetting.objects.filter(pk=1).update(quiet_hours_start=13, quiet_hours_end=15)
        self.assertEqual(notifications.quiet_until(at(14)), at(15))
        SchedulerSetting.objects.filter(pk=1).update(quiet_hours_start=0, quiet_hours_end=0)
        self.assertIsNone(notifications.quiet_until(at(2)))  # switched off

    def test_daytime_push_goes_out_now_on_its_channel(self):
        note, post = self.notify_at(at(11))
        msg = post.call_args.kwargs['json'][0]
        self.assertEqual((msg['to'], msg['channelId'], msg['priority']), ('ExponentPushToken[asha]', 'complaints', 'high'))
        note.refresh_from_db()
        self.assertEqual(note.push_state, 'sent')
        self.assertTrue(PushTicket.objects.filter(ticket_id='ticket-0').exists())

    def test_night_push_waits_for_the_morning(self):
        note, post = self.notify_at(at(23, 30), title='A new scheme for you', type='scheme_announcement')
        post.assert_not_called()
        note.refresh_from_db()
        self.assertEqual((note.push_state, note.push_after), ('queued', at(7, day=11)))
        with mock.patch('core.notifications.requests.post', return_value=expo_ok()) as post:
            self.assertEqual(notifications.send_queued(at(6, 59, day=11)), 0)  # still quiet
            self.assertEqual(notifications.send_queued(at(7, 1, day=11)), 1)
        self.assertEqual(post.call_args.kwargs['json'][0]['channelId'], 'schemes')
        self.assertEqual(notifications.send_queued(at(7, 2, day=11)), 0)  # only once

    def test_urgent_alerts_ignore_quiet_hours(self):
        with mock.patch('core.notifications.timezone.now', return_value=at(2)), \
                mock.patch('core.notifications.requests.post', return_value=expo_ok()) as post:
            notifications.notify_bulk([{'user': self.asha, 'title': 'Urgent alert: flood warning', 'message': 'Move to high ground',
                                        'type': 'news', 'urgent': True}])
        msg = post.call_args.kwargs['json'][0]
        self.assertEqual((msg['channelId'], msg['priority']), ('urgent', 'high'))

    def test_morning_skips_read_ones_and_summarises_many(self):
        for i in range(4):
            self.notify_at(at(22, i), title=f'Update {i}', type='news')
        Notification.objects.filter(title='Update 0').update(is_read=True)  # seen in the app at night
        with mock.patch('core.notifications.requests.post', return_value=expo_ok()) as post:
            self.assertEqual(notifications.send_queued(at(8, day=11)), 3)
        sent = post.call_args.kwargs['json']
        self.assertEqual(len(sent), 1)  # one summary, not three buzzes
        self.assertEqual(sent[0]['title'], '3 नवीन सूचना')  # in the citizen's language
        self.assertEqual(Notification.objects.get(title='Update 0').push_state, 'skipped')

    def test_receipts_forget_uninstalled_phones_and_flag_missing_fcm_key(self):
        DeviceToken.objects.create(user=self.asha, token='ExponentPushToken[old]', platform='android')
        old = timezone.now() - timedelta(minutes=20)
        for tid, tok in [('t1', 'ExponentPushToken[old]'), ('t2', 'ExponentPushToken[asha]'), ('t3', 'ExponentPushToken[asha]')]:
            PushTicket.objects.create(ticket_id=tid, token=tok)
        PushTicket.objects.update(created_at=old)
        reply = mock.Mock(status_code=200)
        reply.json.return_value = {'data': {
            't1': {'status': 'error', 'details': {'error': 'DeviceNotRegistered'}},
            't2': {'status': 'error', 'details': {'error': 'InvalidCredentials'}},
            't3': {'status': 'ok'}}}
        with mock.patch('core.notifications.requests.post', return_value=reply):
            stats = notifications.check_receipts()
        self.assertEqual((stats['checked'], stats['delivered']), (3, 1))
        self.assertIn('FCM', stats['hint'])
        self.assertFalse(DeviceToken.objects.filter(token='ExponentPushToken[old]').exists())
        self.assertEqual(PushTicket.objects.count(), 0)

    def test_logout_unregisters_this_phone_only(self):
        api = APIClient()
        api.force_authenticate(self.asha)
        DeviceToken.objects.create(user=self.asha, token='ExponentPushToken[tablet]', platform='android')
        r = api.delete('/api/devices/register/', {'token': 'ExponentPushToken[asha]'}, format='json')
        self.assertEqual(r.json(), {'registered': False})
        self.assertEqual(list(DeviceToken.objects.filter(user=self.asha).values_list('token', flat=True)), ['ExponentPushToken[tablet]'])
