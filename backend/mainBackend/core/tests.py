from django.test import TestCase
from rest_framework.test import APIClient
from .models import User, Location, Complaint


def make_user(username, role, phone):
    return User.objects.create_user(username=username, password='Pass@12345', role=role, phone_number=phone, email=f'{username}@x.in')


class PermissionTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.admin = make_user('zp', 'zilla_parishad_admin', '+919000000001')
        self.citizen = make_user('cit', 'citizen', '+919000000002')
        self.other = make_user('cit2', 'citizen', '+919000000003')
        self.loc = Location.objects.create(name='Hinjewadi', latitude=18.59, longitude=73.73, type='village')

    def test_public_register_cannot_create_admin(self):
        from django.core import mail
        self.api.post('/api/auth/signup/code/', {'email': 'evil@gmail.com', 'mobile': '9000000009'}, format='json')
        code = mail.outbox[-1].body.split('code is ')[1][:6]
        r = self.api.post('/api/users/register/', {
            'username': 'evil', 'email': 'evil@gmail.com', 'phone_number': '+919000000009', 'email_code': code,
            'password': 'Str0ng!Pass#1', 'password2': 'Str0ng!Pass#1', 'role': 'zilla_parishad_admin'}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(User.objects.get(username='evil').role, 'citizen')

    def test_citizen_cannot_list_users(self):
        self.api.force_authenticate(self.citizen)
        self.assertEqual(self.api.get('/api/users/').status_code, 403)

    def test_citizen_can_read_own_profile_not_others(self):
        self.api.force_authenticate(self.citizen)
        self.assertEqual(self.api.get(f'/api/users/{self.citizen.id}/').status_code, 200)
        self.assertEqual(self.api.get(f'/api/users/{self.other.id}/').status_code, 404)

    def test_citizen_cannot_promote_self(self):
        self.api.force_authenticate(self.citizen)
        self.api.patch(f'/api/users/{self.citizen.id}/', {'role': 'zilla_parishad_admin', 'first_name': 'New'}, format='json')
        self.citizen.refresh_from_db()
        self.assertEqual(self.citizen.role, 'citizen')
        self.assertEqual(self.citizen.first_name, 'New')

    def test_citizen_cannot_create_news_or_approve(self):
        self.api.force_authenticate(self.citizen)
        r = self.api.post('/api/news/', {'title': 't', 'content': 'c', 'category': 'alert', 'publishing_authority': 'x'}, format='json')
        self.assertEqual(r.status_code, 403)

    def test_documents_require_login(self):
        self.assertEqual(self.api.get('/api/documents/').status_code, 401)
        self.assertEqual(self.api.post('/api/documents/', {'doc_hash': 'h'}, format='json').status_code, 401)

    def test_citizen_cannot_issue_documents(self):
        self.api.force_authenticate(self.citizen)
        self.assertEqual(self.api.post('/api/documents/', {'doc_hash': 'h'}, format='json').status_code, 403)

    def test_citizen_only_sees_own_complaints_and_cannot_resolve(self):
        c = Complaint.objects.create(title='a', description='d', category='roads', location=self.loc,
                                     citizen=self.citizen, citizen_name='c', citizen_phone='1', is_urban=True)
        self.api.force_authenticate(self.other)
        self.assertEqual(self.api.get('/api/complaints/').json()['count'], 0)
        self.api.force_authenticate(self.citizen)
        self.assertEqual(self.api.get('/api/complaints/').json()['count'], 1)
        r = self.api.post(f'/api/complaints/{c.id}/resolve/', {'resolution_notes': 'x'}, format='json')
        self.assertEqual(r.status_code, 403)


class DistrictScopeTests(TestCase):
    def test_zp_can_oversee_but_not_act_on_gp_complaints(self):
        loc = Location.objects.create(name='Paud', latitude=18.5, longitude=73.6, type='village')
        gp = make_user('gpx', 'gram_panchayat_admin', '+919000000071'); gp.panchayat = loc; gp.save()
        zp = make_user('zpx', 'zilla_parishad_admin', '+919000000072')
        cz = make_user('czx', 'citizen', '+919000000073')
        api = APIClient()
        api.force_authenticate(cz)
        api.post('/api/complaints/', {'title': 'Handpump broken', 'description': 'd', 'category': 'water_supply',
                                      'priority': 'high', 'location': str(loc.id), 'citizen_name': 'A', 'citizen_phone': '+919000000073',
                                      'is_urban': False}, format='json')
        api.force_authenticate(zp)
        self.assertEqual(api.get('/api/complaints/').json()['count'], 0)  # not the ZP's to handle
        rows = api.get('/api/complaints/?scope=district').json()['results']
        self.assertEqual(len(rows), 1)  # but visible for oversight
        r = api.patch(f"/api/complaints/{rows[0]['id']}/?scope=district", {'status': 'in_progress'}, format='json')
        self.assertEqual(r.status_code, 404)  # read-only scope


class TicketNumberTests(TestCase):
    def test_numbers_keep_increasing_past_999(self):
        u = make_user('t', 'citizen', '+919000000010')
        loc = Location.objects.create(name='L', latitude=1, longitude=1, type='village')
        Complaint.objects.create(ticket_number='GP-2026-999', title='a', description='d', category='roads',
                                 location=loc, citizen=u, citizen_name='c', citizen_phone='1')
        c = Complaint(title='b', description='d', category='roads', location=loc, citizen=u, citizen_name='c', citizen_phone='1')
        c.save()
        self.assertTrue(c.ticket_number.endswith('-1000'), c.ticket_number)


from .scheme_rules import extract_criteria, check_scheme
from .models import Scheme


class SchemeRuleTests(TestCase):
    def test_extracts_age_income_and_gender(self):
        c = extract_criteria(['Female'], 'Only women aged 18 to 40 years with annual family income below Rs. 2.5 lakh are eligible.')
        self.assertEqual((c['min_age'], c['max_age'], c['max_income'], c['gender']), (18, 40, 250000, 'female'))
        self.assertNotIn('soft', c)

    def test_preference_list_is_soft_not_exclusive(self):
        c = extract_criteria(['Female'], 'All entrepreneurs. Additional 5% subsidy for women, SC/ST and persons with disability.')
        self.assertIn('gender', c['soft'])
        status, _ = check_scheme(c, {'gender': 'male', 'age': 30})
        self.assertNotEqual(status, 'not_eligible')

    def test_hard_rules_exclude_and_unknown_gives_maybe(self):
        c = {'max_income': 100000, 'min_age': 60}
        self.assertEqual(check_scheme(c, {'income': 500000, 'age': 70})[0], 'not_eligible')
        self.assertEqual(check_scheme(c, {'income': 50000, 'age': 70})[0], 'eligible')
        self.assertEqual(check_scheme(c, {'income': 50000})[0], 'maybe')

    def test_money_parser_does_not_crash_on_stray_commas(self):
        extract_criteria([], 'family income should not exceed ,, lakh')


class SchemeApiTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.citizen = make_user('c1', 'citizen', '+919000000021')
        Scheme.objects.create(name='Widow Pension', description='d', eligibility='Women above 40 years', benefits='b',
                              department='Women', criteria={'gender': 'female', 'min_age': 40}, state='')
        Scheme.objects.create(name='Student Aid', description='d', eligibility='Students', benefits='b',
                              department='Education', criteria={'occupations': ['student']}, state='')
        Scheme.objects.create(name='Goa Only', description='d', eligibility='x', benefits='b',
                              department='Business', criteria={}, state='Goa')

    def test_check_eligibility_filters_and_ranks(self):
        self.api.force_authenticate(self.citizen)
        r = self.api.post('/api/schemes/check-eligibility/', {'gender': 'male', 'age': 25, 'occupation': 'student', 'state': 'Maharashtra'}, format='json')
        names = [x['name'] for x in r.json()['results']]
        self.assertEqual(names, ['Student Aid'])  # widow pension excluded, Goa scheme excluded by state

    def test_citizen_cannot_create_scheme(self):
        self.api.force_authenticate(self.citizen)
        r = self.api.post('/api/schemes/', {'name': 'x', 'description': 'd', 'eligibility': 'e', 'benefits': 'b', 'department': 'x'}, format='json')
        self.assertEqual(r.status_code, 403)

    def test_region_filter_and_official_edits_refresh_rules(self):
        admin = make_user('zp9', 'zilla_parishad_admin', '+919000000029')
        self.api.force_authenticate(admin)
        names = {x['name'] for x in self.api.get('/api/schemes/?region=Maharashtra').json()['results']}
        self.assertEqual(names, {'Widow Pension', 'Student Aid'})  # the Goa scheme is not relevant here
        r = self.api.post('/api/schemes/', {'name': 'Kisan Help', 'description': 'd', 'benefits': 'b', 'department': 'Agriculture',
                                            'eligibility': 'Farmers aged 18 years and above'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()['verified'])  # entered by an official
        self.assertEqual(r.json()['criteria'].get('min_age'), 18)
        r = self.api.patch(f"/api/schemes/{r.json()['id']}/", {'eligibility': 'Women aged 21 to 60 years'}, format='json')
        crit = r.json()['criteria']
        self.assertEqual((crit.get('gender'), crit.get('min_age'), crit.get('max_age')), ('female', 21, 60))
        prev = self.api.post('/api/schemes/preview-criteria/', {'eligibility': 'BPL families'}, format='json').json()
        self.assertTrue(prev.get('bpl'))
        self.api.force_authenticate(self.citizen)
        self.assertEqual(self.api.post('/api/schemes/preview-criteria/', {'eligibility': 'x'}, format='json').status_code, 403)

    def test_list_does_not_leak_beneficiaries(self):
        self.api.force_authenticate(self.citizen)
        data = self.api.get('/api/schemes/').json()['results'][0]
        self.assertNotIn('beneficiaries', data)


from datetime import timedelta
from django.test import override_settings
from django.utils import timezone
from .models import Notification, ComplaintHistory
from .management.commands.process_sla import escalate_overdue


@override_settings(PUSH_ENABLED=False)
class ComplaintLifecycleTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.admin = make_user('zp2', 'zilla_parishad_admin', '+919000000031')
        self.citizen = make_user('cz', 'citizen', '+919000000032')
        self.other = make_user('cz2', 'citizen', '+919000000033')
        loc = Location.objects.create(name='Wagholi', latitude=18.5, longitude=73.9, type='village')
        self.c = Complaint.objects.create(title='Broken pipe', description='water leaking', category='water_supply',
                                          location=loc, citizen=self.citizen, citizen_name='Cz', citizen_phone='9',
                                          priority='high', is_urban=True)

    def test_due_date_follows_priority(self):
        self.assertAlmostEqual((self.c.due_at - self.c.created_at).total_seconds(), 72 * 3600, delta=5)

    def test_overdue_complaint_is_auto_escalated_once(self):
        Complaint.objects.filter(pk=self.c.pk).update(due_at=timezone.now() - timedelta(hours=1))
        self.assertEqual(escalate_overdue(), 1)
        self.c.refresh_from_db()
        self.assertEqual((self.c.status, self.c.escalated_to, self.c.auto_escalated), ('escalated', 'zilla_parishad', True))
        self.assertTrue(ComplaintHistory.objects.filter(complaint=self.c, new_status='escalated').exists())
        self.assertTrue(Notification.objects.filter(recipient=self.citizen).exists())
        self.assertEqual(escalate_overdue(), 0)

    def test_resolve_notifies_citizen(self):
        self.api.force_authenticate(self.admin)
        r = self.api.post(f'/api/complaints/{self.c.id}/resolve/', {'resolution_notes': 'fixed'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(Notification.objects.filter(recipient=self.citizen, title='Complaint resolved').exists())

    def test_feedback_and_reopen_rules(self):
        self.api.force_authenticate(self.citizen)
        self.assertEqual(self.api.post(f'/api/complaints/{self.c.id}/feedback/', {'rating': 5}, format='json').status_code, 400)  # not resolved yet
        self.c.status = 'resolved'; self.c.save()
        self.assertEqual(self.api.post(f'/api/complaints/{self.c.id}/feedback/', {'rating': 9}, format='json').status_code, 400)
        r = self.api.post(f'/api/complaints/{self.c.id}/feedback/', {'rating': 4, 'comment': 'ok'}, format='json')
        self.assertEqual(r.json()['feedback_rating'], 4)
        self.assertEqual(self.api.post(f'/api/complaints/{self.c.id}/reopen/', {}, format='json').status_code, 400)  # needs a reason
        r = self.api.post(f'/api/complaints/{self.c.id}/reopen/', {'reason': 'leaking again'}, format='json')
        self.assertEqual((r.status_code, r.json()['status'], r.json()['reopened_count']), (200, 'pending', 1))

    def test_other_citizen_cannot_rate_or_reopen(self):
        self.c.status = 'resolved'; self.c.save()
        self.api.force_authenticate(self.other)
        self.assertEqual(self.api.post(f'/api/complaints/{self.c.id}/reopen/', {'reason': 'x'}, format='json').status_code, 404)

    def test_public_tracking_has_no_personal_data(self):
        r = self.api.get(f'/api/track/{self.c.ticket_number}/')
        self.assertEqual(r.status_code, 200)
        body = r.content.decode()
        self.assertNotIn('Cz', body)
        self.assertNotIn('9000000032', body)
        self.assertEqual(r.json()['status'], 'pending')
        self.assertEqual(self.api.get('/api/track/NOPE-1/').status_code, 404)

    def test_register_device_token(self):
        self.api.force_authenticate(self.citizen)
        r = self.api.post('/api/devices/register/', {'token': 'ExponentPushToken[abc]', 'platform': 'android'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.citizen.device_tokens.count(), 1)


from unittest import mock
from .calling import normalize_phone, start_campaign, provider_mode
from .models import BulkCallingCampaign, CampaignRecipient, CallLog


class CallingTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.admin = make_user('zp3', 'zilla_parishad_admin', '+919000000041')
        self.citizen = make_user('cz3', 'citizen', '+919000000042')

    def test_phone_normalisation(self):
        self.assertEqual(normalize_phone('98765 43210'), '+919876543210')
        self.assertEqual(normalize_phone('09876543210'), '+919876543210')
        self.assertEqual(normalize_phone('+91 98765-43210'), '+919876543210')
        self.assertIsNone(normalize_phone('12345'))
        self.assertIsNone(normalize_phone('abc'))

    def test_numbers_written_with_spaces_and_csv_layouts(self):
        from .calling import extract_phone_numbers
        found, invalid = extract_phone_numbers('phone,name\n98765 43210,Asha\n+91 81234-56789\n9876543211 8123456780\n12345')
        self.assertEqual(found, ['+919876543210', '+918123456789', '+919876543211', '+918123456780'])
        self.assertEqual(invalid, 1)

    def test_add_recipients_dedupes_and_reports_invalid(self):
        c = BulkCallingCampaign.objects.create(name='n', message='m', scheduled_at=timezone.now(), created_by=self.admin)
        self.api.force_authenticate(self.admin)
        r = self.api.post(f'/api/campaigns/{c.id}/add-recipients/', {'numbers': '9876543210, 9876543210; 99999; 8123456789'}, format='json')
        self.assertEqual((r.json()['added'], r.json()['invalid'], r.json()['duplicates']), (2, 1, 1))

    def test_citizen_cannot_touch_campaigns(self):
        self.api.force_authenticate(self.citizen)
        self.assertEqual(self.api.get('/api/campaigns/').status_code, 403)

    def test_simulated_campaign_completes_and_is_logged(self):
        self.assertEqual(provider_mode(), 'simulated')  # no Twilio keys in tests
        c = BulkCallingCampaign.objects.create(name='n', message='m', scheduled_at=timezone.now(), created_by=self.admin)
        CampaignRecipient.objects.create(campaign=c, phone_number='+919876543210')
        CampaignRecipient.objects.create(campaign=c, phone_number='+918123456789')
        start_campaign(c, background=False)
        c.refresh_from_db()
        self.assertEqual((c.status, c.completed_calls, c.failed_calls), ('completed', 2, 0))
        self.assertEqual(CallLog.objects.filter(campaign=c, provider='simulated').count(), 2)

    def test_start_requires_recipients(self):
        c = BulkCallingCampaign.objects.create(name='n', message='m', scheduled_at=timezone.now(), created_by=self.admin)
        self.api.force_authenticate(self.admin)
        self.assertEqual(self.api.post(f'/api/campaigns/{c.id}/start/').status_code, 400)

    @override_settings(PUSH_ENABLED=False)
    def test_scheduled_campaign_starts_itself_when_due(self):
        from unittest import mock
        from datetime import timedelta
        from . import calling
        from .jobs import start_due_campaigns
        now = timezone.now()
        due = BulkCallingCampaign.objects.create(name='due', message='m', scheduled_at=now - timedelta(minutes=1),
                                                 created_by=self.admin, auto_start=True)
        later = BulkCallingCampaign.objects.create(name='later', message='m', scheduled_at=now + timedelta(hours=2),
                                                   created_by=self.admin, auto_start=True)
        manual = BulkCallingCampaign.objects.create(name='manual', message='m', scheduled_at=now - timedelta(minutes=1),
                                                    created_by=self.admin)
        empty = BulkCallingCampaign.objects.create(name='empty', message='m', scheduled_at=now - timedelta(minutes=1),
                                                   created_by=self.admin, auto_start=True)
        for c in (due, later, manual):
            CampaignRecipient.objects.create(campaign=c, phone_number='+919876543210')
        real = calling.start_campaign
        with mock.patch.object(calling, 'start_campaign', side_effect=lambda c: real(c, background=False)):
            self.assertEqual(start_due_campaigns(), ['due'])
            self.assertEqual(start_due_campaigns(), [])  # never twice
        statuses = {c.name: c.status for c in BulkCallingCampaign.objects.all()}
        self.assertEqual(statuses, {'due': 'completed', 'later': 'scheduled', 'manual': 'scheduled', 'empty': 'scheduled'})
        self.assertFalse(BulkCallingCampaign.objects.get(pk=empty.pk).auto_start)
        self.assertTrue(self.admin.notifications.filter(title='Scheduled calls started').exists())

    def test_retry_failed_calls_again(self):
        from unittest import mock
        from . import calling
        c = BulkCallingCampaign.objects.create(name='n', message='m', scheduled_at=timezone.now(), created_by=self.admin,
                                               status='completed')
        CampaignRecipient.objects.create(campaign=c, phone_number='+919876543210', status='busy')
        CampaignRecipient.objects.create(campaign=c, phone_number='+918123456789', status='success')
        self.api.force_authenticate(self.admin)
        real = calling.start_campaign
        with mock.patch('core.views.start_campaign', side_effect=lambda camp: real(camp, background=False)):
            r = self.api.post(f'/api/campaigns/{c.id}/retry-failed/')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['retried'], 1)
        c.refresh_from_db()
        self.assertEqual((c.status, c.completed_calls, c.failed_calls), ('completed', 2, 0))
        self.assertEqual(self.api.post(f'/api/campaigns/{c.id}/retry-failed/').status_code, 400)  # nothing left
        counts = self.api.get(f'/api/campaigns/{c.id}/').json()['counts']
        self.assertEqual((counts['total'], counts['success']), (2, 2))

    def test_status_webhook_rejected_without_valid_signature(self):
        r = self.client.post('/api/twilio/call-status', {'CallSid': 'CA1', 'CallStatus': 'completed'})
        self.assertEqual(r.status_code, 403)


import tempfile, shutil


class DocumentIssueTests(TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        self._ov = override_settings(MEDIA_ROOT=self._tmp, PUSH_ENABLED=False)
        self._ov.enable()
        self.api = APIClient()
        self.admin = make_user('zp4', 'zilla_parishad_admin', '+919000000051')
        self.citizen = make_user('cz4', 'citizen', '+919000000052')
        self.loc = Location.objects.create(name='Pirangut', latitude=18.5, longitude=73.6, type='village', panchayat_name='Pirangut Gram Panchayat')
        self.body = {'document_type': 'income_certificate', 'citizen_phone': '+919000000052', 'citizen_aadhaar': '123412341234',
                     'citizen_name': 'Asha Patil', 'details': {'annual_income': '90000'}, 'location': str(self.loc.id)}

    def tearDown(self):
        self._ov.disable()
        shutil.rmtree(self._tmp, ignore_errors=True)

    def issue(self):
        self.api.force_authenticate(self.admin)
        r = self.api.post('/api/documents/issue/', self.body, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def test_issue_then_public_verify(self):
        d = self.issue()
        self.assertEqual(d['citizen_aadhaar'], 'XXXXXXXX1234')  # never returned in full
        anon = APIClient()
        r = anon.get(f"/api/verify/{d['blockchain_hash']}/")
        self.assertEqual(r.status_code, 200)
        j = r.json()
        self.assertTrue(j['valid'])
        self.assertEqual(j['holder'], 'Asha P.')
        self.assertNotIn('123412341234', r.content.decode())
        from .models import IssuedDocument
        self.assertTrue(IssuedDocument.objects.get(blockchain_hash=d['blockchain_hash']).document_file.name.endswith('.pdf'))

    def test_tampered_document_fails_verification(self):
        d = self.issue()
        from .models import IssuedDocument
        doc = IssuedDocument.objects.get(blockchain_hash=d['blockchain_hash'])
        doc.metadata['facts']['holder'] = 'Someone Else'
        doc.save()
        self.assertFalse(APIClient().get(f"/api/verify/{d['blockchain_hash']}/").json()['valid'])

    def test_revoked_and_unknown(self):
        d = self.issue()
        self.api.post(f"/api/documents/{d['id']}/revoke/", {'reason': 'error'}, format='json')
        self.assertFalse(APIClient().get(f"/api/verify/{d['blockchain_hash']}/").json()['valid'])
        self.assertEqual(APIClient().get('/api/verify/0xdeadbeef/').status_code, 404)

    def test_browser_scan_gets_readable_page(self):
        d = self.issue()
        browser = 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'
        r = APIClient().get(f"/api/verify/{d['blockchain_hash']}/", HTTP_ACCEPT=browser)
        self.assertEqual(r.status_code, 200)
        self.assertIn('text/html', r['Content-Type'])
        html = r.content.decode()
        self.assertIn('Genuine certificate', html)
        self.assertIn('Asha P.', html)
        self.assertNotIn('123412341234', html)
        # revoked: still a page, clearly marked not valid
        self.api.post(f"/api/documents/{d['id']}/revoke/", {'reason': 'error'}, format='json')
        html = APIClient().get(f"/api/verify/{d['blockchain_hash']}/", HTTP_ACCEPT=browser).content.decode()
        self.assertIn('Not valid', html)
        self.assertEqual(APIClient().get('/api/verify/0xdeadbeef/', HTTP_ACCEPT=browser).status_code, 404)

    def test_document_notification_links_to_its_object(self):
        self.issue()
        self.api.force_authenticate(self.citizen)
        notes = self.api.get('/api/notifications/').json()['results']
        self.assertEqual(notes[0]['related_type'], 'issueddocument')

    def test_citizen_cannot_issue_and_input_is_validated(self):
        self.api.force_authenticate(self.citizen)
        self.assertEqual(self.api.post('/api/documents/issue/', self.body, format='json').status_code, 403)
        self.api.force_authenticate(self.admin)
        bad = dict(self.body, citizen_aadhaar='123')
        self.assertEqual(self.api.post('/api/documents/issue/', bad, format='json').status_code, 400)
        bad = dict(self.body, citizen_phone='+919111111111')
        self.assertEqual(self.api.post('/api/documents/issue/', bad, format='json').status_code, 400)
