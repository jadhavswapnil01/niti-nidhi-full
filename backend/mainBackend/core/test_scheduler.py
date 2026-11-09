"""Tests for citizen profiles, saved schemes, scheme feeds, the scheduler and alert fan-out."""
from datetime import timedelta
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from . import scheme_sync
from .jobs import NUDGE_TITLE, announce_new_schemes, due_jobs, job_reminders, run_job
from .models import (CitizenProfile, Location, Notification, SavedScheme, Scheme, SchedulerSetting, SchemeFeed, User)


def make_user(username, role, phone):
    return User.objects.create_user(username=username, password='Pass@12345', role=role, phone_number=phone,
                                    email=f'{username}@x.in')


def scheme(name, **kw):
    defaults = dict(description='d', eligibility='e', benefits='b', department='General', criteria={}, state='')
    defaults.update(kw)
    return Scheme.objects.create(name=name, **defaults)


@override_settings(PUSH_ENABLED=False)
class ProfileAndSavedSchemeTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.c = make_user('pc', 'citizen', '+919000000061')
        self.api.force_authenticate(self.c)
        self.loc = Location.objects.create(name='Manchar', latitude=19, longitude=73.9, type='village', taluka='Ambegaon')

    def test_profile_get_creates_and_patch_updates_user_fields(self):
        r = self.api.get('/api/profile/')
        self.assertEqual((r.status_code, r.json()['completeness']), (200, 0))
        r = self.api.patch('/api/profile/', {'first_name': 'Sita', 'gender': 'female', 'occupation': 'farmer',
                                             'village': str(self.loc.id), 'annual_income': 120000,
                                             'phone_number': '+910000000000'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.c.refresh_from_db()
        self.assertEqual((self.c.first_name, self.c.panchayat_id, self.c.phone_number), ('Sita', self.loc.id, '+919000000061'))
        self.assertEqual(r.json()['village_name'], 'Manchar')
        self.assertEqual(r.json()['completeness'], 50)

    def test_save_unsave_and_list(self):
        s = scheme('Saved One')
        self.assertTrue(self.api.post(f'/api/schemes/{s.id}/save/').json()['saved'])
        self.assertTrue(self.api.get(f'/api/schemes/{s.id}/').json()['is_saved'])
        self.assertEqual([x['name'] for x in self.api.get('/api/schemes/saved/').json()], ['Saved One'])
        self.api.delete(f'/api/schemes/{s.id}/save/')
        self.assertEqual(self.api.get('/api/schemes/saved/').json(), [])

    def test_for_me_uses_stored_profile_and_eligibility_can_save_it(self):
        scheme('Farmer Help', criteria={'occupations': ['farmer']})
        scheme('Student Help', criteria={'occupations': ['student']})
        r = self.api.post('/api/schemes/check-eligibility/',
                          {'occupation': 'farmer', 'state': 'Maharashtra', 'save_profile': True}, format='json')
        self.assertEqual([x['name'] for x in r.json()['results']], ['Farmer Help'])
        self.assertEqual(CitizenProfile.objects.get(user=self.c).occupation, 'farmer')
        r = self.api.get('/api/schemes/for-me/')
        self.assertEqual([x['name'] for x in r.json()['results']], ['Farmer Help'])
        self.assertTrue(r.json()['results'][0]['is_new'])


@override_settings(PUSH_ENABLED=False)
class AnnouncementTests(TestCase):
    def setUp(self):
        self.farmer = make_user('f1', 'citizen', '+919000000071')
        CitizenProfile.objects.create(user=self.farmer, occupation='farmer', state='Maharashtra')
        self.student = make_user('s1', 'citizen', '+919000000072')
        CitizenProfile.objects.create(user=self.student, occupation='student', state='Maharashtra')
        self.no_profile = make_user('np', 'citizen', '+919000000073')
        Scheme.objects.update(announced_at=timezone.now())

    def test_only_matching_citizens_are_alerted_and_scheme_marked(self):
        s = scheme('Kisan Bonus', criteria={'occupations': ['farmer']})
        scheme('Goa Farmers', criteria={'occupations': ['farmer']}, state='Goa')
        stats = announce_new_schemes()
        self.assertEqual(stats['citizens_alerted'], 1)
        n = Notification.objects.get(recipient=self.farmer)
        self.assertIn('Kisan Bonus', n.message)
        self.assertFalse(Notification.objects.filter(recipient=self.student).exists())
        s.refresh_from_db()
        self.assertIsNotNone(s.announced_at)
        self.assertEqual(announce_new_schemes()['new_schemes'], 0)  # nothing is announced twice

    def test_citizens_without_profile_get_one_nudge_per_week(self):
        scheme('Anything', criteria={'occupations': ['farmer']})
        announce_new_schemes()
        scheme('Another', criteria={'occupations': ['farmer']})
        announce_new_schemes()
        self.assertEqual(Notification.objects.filter(recipient=self.no_profile, title=NUDGE_TITLE).count(), 1)

    def test_generic_schemes_do_not_spam_everyone(self):
        scheme('For everybody', criteria={})
        self.assertEqual(announce_new_schemes()['citizens_alerted'], 0)

    def test_authority_can_switch_alerts_off(self):
        st = SchedulerSetting.get()
        st.notify_new_schemes = False
        st.save()
        scheme('Kisan Bonus', criteria={'occupations': ['farmer']})
        announce_new_schemes()
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(Scheme.objects.filter(announced_at__isnull=True).exists())


@override_settings(PUSH_ENABLED=False)
class ReminderTests(TestCase):
    def test_7_day_then_1_day_reminder_then_close(self):
        u = make_user('r1', 'citizen', '+919000000081')
        s = scheme('Deadline Scheme', application_deadline=timezone.now() + timedelta(days=5), announced_at=timezone.now())
        SavedScheme.objects.create(user=u, scheme=s)
        self.assertEqual(job_reminders()['reminders_sent'], 1)
        self.assertEqual(job_reminders()['reminders_sent'], 0)
        self.assertEqual(job_reminders(now=s.application_deadline - timedelta(hours=5))['reminders_sent'], 1)
        self.assertEqual(Notification.objects.filter(recipient=u).count(), 2)
        self.assertEqual(job_reminders(now=s.application_deadline + timedelta(hours=1))['schemes_closed'], 1)


class FeedSyncTests(TestCase):
    def test_json_feed_creates_then_updates_without_duplicates(self):
        feed = SchemeFeed.objects.create(name='Dept feed', kind='json', url='https://example.gov.in/schemes.json', trusted=True)
        payload = {'results': [
            {'id': 'w1', 'title': 'Widow Support', 'eligibility': 'Widows above 40 years', 'benefits': 'Rs 1500 per month',
             'state': 'Maharashtra', 'documents': 'Aadhaar; Death certificate', 'last_date': '2030-01-31'},
            {'title': ''},
        ]}
        fake = mock.Mock(status_code=200)
        fake.json.side_effect = lambda: payload
        fake.raise_for_status.return_value = None
        with mock.patch('core.scheme_sync.requests.get', return_value=fake):
            stats = scheme_sync.sync_json_feed(feed)
        self.assertEqual((stats['created'], stats['skipped']), (1, 1))
        s = Scheme.objects.get(name='Widow Support')
        self.assertEqual((s.source, s.state, s.verified, s.criteria.get('min_age')), ('feed', 'Maharashtra', True, 40))
        self.assertEqual([d.document_name for d in s.required_documents.all()], ['Aadhaar', 'Death certificate'])
        self.assertIsNone(s.announced_at)
        self.assertEqual(s.application_deadline.year, 2030)
        payload['results'][0]['benefits'] = 'Rs 2000 per month'
        with mock.patch('core.scheme_sync.requests.get', return_value=fake):
            stats = scheme_sync.sync_json_feed(feed)
        self.assertEqual((stats['created'], stats['updated']), (0, 1))
        self.assertEqual(Scheme.objects.filter(name='Widow Support').count(), 1)

    def test_hf_feed_skips_when_dataset_unchanged(self):
        feed = SchemeFeed.objects.create(name='HF', kind='hf_dataset', url='x/y', state={'repo_sha': 'abc'})
        api = mock.Mock()
        api.dataset_info.return_value = mock.Mock(sha='abc')
        with mock.patch('core.scheme_sync._hf_api', return_value=api):
            self.assertIn('unchanged', scheme_sync.sync_hf_dataset(feed)['note'])
        api.list_repo_files.assert_not_called()

    def test_import_never_overwrites_admin_added_scheme(self):
        from .scheme_import import upsert_scheme
        scheme('Manual', source='manual', source_key='m-1')
        self.assertEqual(upsert_scheme('m-1', {'name': 'Changed'}, [])[0], 'skipped')
        self.assertTrue(Scheme.objects.filter(name='Manual').exists())

    def test_import_skips_duplicate_pdfs_and_keeps_official_corrections(self):
        from .scheme_import import upsert_scheme
        f = {'name': 'Kisan Aid', 'description': 'd', 'eligibility': 'Farmers', 'benefits': 'b', 'department': 'Agriculture',
             'state': '', 'source': 'myscheme_community', 'verified': False}
        self.assertEqual(upsert_scheme('ka', f, [])[0], 'created')
        self.assertEqual(upsert_scheme('ka(1)', f, [])[0], 'skipped')  # same PDF stored twice
        self.assertEqual(Scheme.objects.filter(name='Kisan Aid').count(), 1)
        s = Scheme.objects.get(source_key='ka')
        s.benefits, s.verified = 'Rs 6000 a year (corrected by ZP)', True
        s.save()
        self.assertEqual(upsert_scheme('ka', {**f, 'benefits': 'old text'}, [])[0], 'skipped')
        self.assertEqual(Scheme.objects.get(source_key='ka').benefits, 'Rs 6000 a year (corrected by ZP)')

    def test_failing_feed_is_recorded_not_fatal(self):
        SchemeFeed.objects.all().delete()
        SchemeFeed.objects.create(name='Broken', kind='json', url='https://example.invalid/x')
        with mock.patch('core.scheme_sync.requests.get', side_effect=ConnectionError('down')):
            total = scheme_sync.sync_all_feeds()
        self.assertEqual(total['failed_feeds'], 1)
        self.assertTrue(SchemeFeed.objects.get(name='Broken').last_status.startswith('error'))


@override_settings(PUSH_ENABLED=False)
class SchedulerApiTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.zp = make_user('zpa', 'zilla_parishad_admin', '+919000000091')
        self.gp = make_user('gpa', 'gram_panchayat_admin', '+919000000092')
        self.cit = make_user('cta', 'citizen', '+919000000093')

    def test_only_zp_admin_can_change_interval_and_value_is_validated(self):
        self.api.force_authenticate(self.gp)
        self.assertEqual(self.api.get('/api/admin/scheduler/').status_code, 200)
        self.assertEqual(self.api.patch('/api/admin/scheduler/', {'scheme_sync_interval_minutes': 10}, format='json').status_code, 403)
        self.api.force_authenticate(self.cit)
        self.assertEqual(self.api.get('/api/admin/scheduler/').status_code, 403)
        self.api.force_authenticate(self.zp)
        self.assertEqual(self.api.patch('/api/admin/scheduler/', {'scheme_sync_interval_minutes': 1}, format='json').status_code, 400)
        r = self.api.patch('/api/admin/scheduler/', {'scheme_sync_interval_minutes': 45}, format='json')
        self.assertEqual(r.json()['settings']['scheme_sync_interval_minutes'], 45)
        self.assertEqual(SchedulerSetting.get().updated_by, self.zp)

    def test_due_jobs_follow_interval_and_runs_are_logged(self):
        SchemeFeed.objects.all().delete()
        self.assertIn('scheme_sync', due_jobs())
        run = run_job('scheme_sync')
        self.assertEqual(run.status, 'ok', run.message)
        self.assertNotIn('scheme_sync', due_jobs())
        self.assertIn('scheme_sync', due_jobs(now=timezone.now() + timedelta(minutes=31)))

    def test_feed_headers_are_never_returned(self):
        self.api.force_authenticate(self.zp)
        r = self.api.post('/api/scheme-feeds/', {'name': 'Data.gov', 'kind': 'json', 'url': 'https://api.data.gov.in/x',
                                                 'headers': {'api-key': 'SECRET'}}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertNotIn('SECRET', self.api.get('/api/admin/scheduler/').content.decode())
        bad = self.api.post('/api/scheme-feeds/', {'name': 'x', 'kind': 'json', 'url': 'not-a-url'}, format='json')
        self.assertEqual(bad.status_code, 400)

    def test_run_now_is_zp_only(self):
        self.api.force_authenticate(self.gp)
        self.assertEqual(self.api.post('/api/admin/scheduler/run/', {'job': 'sla'}, format='json').status_code, 403)
        self.api.force_authenticate(self.zp)
        self.assertEqual(self.api.post('/api/admin/scheduler/run/', {'job': 'nope'}, format='json').status_code, 400)


@override_settings(PUSH_ENABLED=False)
class AlertFanoutTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.admin = make_user('zpn', 'zilla_parishad_admin', '+919000000101')
        self.loc = Location.objects.create(name='Saswad', latitude=18.3, longitude=74, type='town', taluka='Purandar')
        self.c1 = make_user('n1', 'citizen', '+919000000102')
        self.c2 = make_user('n2', 'citizen', '+919000000103')
        CitizenProfile.objects.create(user=self.c2, notify_news=False)

    def test_urgent_news_reaches_citizens_who_did_not_opt_out(self):
        self.api.force_authenticate(self.admin)
        r = self.api.post('/api/news/', {'title': 'Flood warning', 'content': 'Stay away from the river', 'category': 'alert',
                                         'priority': 'urgent', 'publishing_authority': 'ZP Pune'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(Notification.objects.filter(recipient=self.c1, notification_type='news').exists())
        self.assertFalse(Notification.objects.filter(recipient=self.c2).exists())
        self.api.post('/api/news/', {'title': 'Fair', 'content': 'x', 'category': 'event', 'priority': 'normal',
                                     'publishing_authority': 'ZP'}, format='json')
        self.assertEqual(Notification.objects.filter(recipient=self.c1).count(), 1)

    def test_vacancy_alert_goes_to_job_seekers_in_same_taluka(self):
        seeker = make_user('js', 'citizen', '+919000000104')
        seeker.panchayat = self.loc
        seeker.save()
        CitizenProfile.objects.create(user=seeker, occupation='unemployed')
        far = make_user('jf', 'citizen', '+919000000105')
        CitizenProfile.objects.create(user=far, occupation='unemployed')
        self.api.force_authenticate(self.admin)
        r = self.api.post('/api/job-vacancies/', {
            'title': 'Data entry operator', 'department': 'Revenue', 'location': str(self.loc.id),
            'location_text': 'Saswad', 'salary_range': '15000', 'eligibility': '12th pass', 'description': 'x',
            'deadline': (timezone.now() + timedelta(days=10)).isoformat()}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(Notification.objects.filter(recipient=seeker, notification_type='job_alert').exists())
        self.assertFalse(Notification.objects.filter(recipient=far).exists())

    def test_clients_cannot_create_notifications_and_can_count_unread(self):
        self.api.force_authenticate(self.c1)
        r = self.api.post('/api/notifications/', {'recipient': str(self.c2.id), 'title': 'phish', 'message': 'x'}, format='json')
        self.assertEqual(r.status_code, 405)
        Notification.objects.create(recipient=self.c1, title='t', message='m')
        self.assertEqual(self.api.get('/api/notifications/unread-count/').json()['unread'], 1)


class CitizenDocumentListTests(TestCase):
    def test_citizen_sees_own_certificates_with_links_and_masked_aadhaar(self):
        import shutil, tempfile
        tmp = tempfile.mkdtemp()
        try:
            with override_settings(MEDIA_ROOT=tmp, PUSH_ENABLED=False):
                from .documents import issue_document
                admin = make_user('dz', 'zilla_parishad_admin', '+919000000111')
                cit = make_user('dc', 'citizen', '+919000000112')
                other = make_user('do', 'citizen', '+919000000113')
                loc = Location.objects.create(name='Bhor', latitude=18, longitude=73, type='town')
                issue_document(doc_type='income_certificate', citizen=cit, issued_by=admin, authority=loc,
                               holder_name='Asha', aadhaar='123412341234')
                api = APIClient()
                api.force_authenticate(cit)
                body = api.get('/api/documents/AADHAR-005/').json()
                self.assertEqual(body['count'], 1)
                d = body['results'][0]
                self.assertEqual((d['document_type_label'], d['aadhar_card_id'], d['is_valid']),
                                 ('Income Certificate', 'XXXXXXXX1234', True))
                self.assertIn('/api/verify/0x', d['verify_url'])
                self.assertTrue(d['document_file'].startswith('http'))
                self.assertNotIn('123412341234', api.get('/api/documents/').content.decode())
                api.force_authenticate(other)
                self.assertEqual(api.get('/api/documents/').json()['count'], 0)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class CampaignApiTests(TestCase):
    def test_dashboard_can_create_campaign_without_sending_created_by(self):
        admin = make_user('ca', 'zilla_parishad_admin', '+919000000301')
        api = APIClient()
        api.force_authenticate(admin)
        r = api.post('/api/campaigns/', {'name': 'Polio drive', 'message': 'Vaccination on Sunday',
                                         'scheduled_at': '2030-01-01T10:00:00', 'phone_numbers': ['9876543210', '98765 43210', 'bad']},
                     format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['created_by'], str(admin.id))
        self.assertEqual([x['phone_number'] for x in r.json()['recipients']], ['+919876543210'])
