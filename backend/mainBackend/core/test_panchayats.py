"""Gram Panchayat logins (one per village) and the complaint path: Gram Panchayat first, then the Zilla Parishad
when the panchayat escalates it or its deadline passes."""
import csv
import tempfile
from datetime import timedelta
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .management.commands.process_sla import escalate_overdue
from .models import Complaint, Location, Notification, User


def make(username, role, phone='', panchayat=None, password='Pass@12345'):
    return User.objects.create_user(username=username, password=password, role=role, phone_number=phone,
                                    panchayat=panchayat, email=f'{username}@x.in')


class AccountsSetup(TestCase):
    def setUp(self):
        self.paud = Location.objects.create(name='Paud', latitude=18.5, longitude=73.6, type='village',
                                            panchayat_name='Paud Gram Panchayat', taluka='Mulshi')
        self.wagholi = Location.objects.create(name='Wagholi', latitude=18.6, longitude=73.9, type='village',
                                               panchayat_name='Wagholi Gram Panchayat', taluka='Haveli')
        self.baramati = Location.objects.create(name='Baramati', latitude=18.2, longitude=74.6, type='town', is_urban=True)
        self.gp_paud = make('gp_demo', 'gram_panchayat_admin', '+919000000901', self.paud)
        self.zp = make('zp_officer', 'zilla_parishad_admin', '+919000000902')
        self.citizen = make('asha_gp', 'citizen', '+919000000903')
        self.api = APIClient()
        self.tmp = tempfile.TemporaryDirectory()
        self.csv = Path(self.tmp.name) / 'gp-credentials.csv'

    def tearDown(self):
        self.tmp.cleanup()

    def rows(self):
        with open(self.csv, encoding='utf-8') as f:
            return list(csv.DictReader(f))


class CreateAccountsTests(AccountsSetup):
    def test_one_login_per_village_and_running_again_adds_nothing(self):
        call_command('create_gp_accounts', csv=str(self.csv), verbosity=0)
        gp = User.objects.get(role='gram_panchayat_admin', panchayat=self.wagholi)
        self.assertEqual(gp.username, 'gp_wagholi')
        self.assertTrue(gp.must_change_password)
        self.assertEqual(gp.phone_number, '')
        self.assertFalse(User.objects.filter(role='gram_panchayat_admin', panchayat=self.baramati).exists())  # a town
        self.assertEqual(User.objects.filter(role='gram_panchayat_admin', panchayat=self.paud).count(), 1)  # gp_demo kept
        [row] = self.rows()
        self.assertEqual((row['village'], row['username']), ('Wagholi', 'gp_wagholi'))
        self.assertTrue(gp.check_password(row['password']))
        self.assertGreaterEqual(len(row['password']), 14)
        call_command('create_gp_accounts', csv=str(self.csv), verbosity=0)
        self.assertEqual(User.objects.filter(role='gram_panchayat_admin').count(), 2)

    def test_reset_gives_a_new_password(self):
        call_command('create_gp_accounts', csv=str(self.csv), verbosity=0)
        old = self.rows()[0]['password']
        call_command('create_gp_accounts', csv=str(self.csv), reset='gp_wagholi', verbosity=0)
        gp = User.objects.get(username='gp_wagholi')
        new = [r for r in self.rows() if r['username'] == 'gp_wagholi'][-1]['password']
        self.assertNotEqual(old, new)
        self.assertTrue(gp.check_password(new))
        self.assertTrue(gp.must_change_password)

    def test_several_officials_may_have_no_phone_yet(self):
        make('gp_a', 'gram_panchayat_admin', '', self.wagholi)
        make('gp_b', 'gram_panchayat_admin', '', self.baramati)  # no unique clash on a blank number
        with self.assertRaises(Exception):
            make('gp_c', 'gram_panchayat_admin', '+919000000901')  # a real number is still unique


class PasswordTests(AccountsSetup):
    def setUp(self):
        super().setUp()
        self.gp = make('gp_wagholi', 'gram_panchayat_admin', '', self.wagholi, password='Temp@Pass-123')
        self.gp.must_change_password = True
        self.gp.save()
        self.api.force_authenticate(self.gp)

    def test_me_says_the_password_must_be_changed(self):
        self.assertTrue(self.api.get('/api/users/me/').json()['must_change_password'])

    def test_change_password_checks_the_old_one_and_the_rules(self):
        url = '/api/auth/change-password/'
        self.assertEqual(self.api.post(url, {'old_password': 'wrong', 'new_password': 'Better@Pass-456'}, format='json').status_code, 400)
        self.assertEqual(self.api.post(url, {'old_password': 'Temp@Pass-123', 'new_password': '123'}, format='json').status_code, 400)
        r = self.api.post(url, {'old_password': 'Temp@Pass-123', 'new_password': 'Better@Pass-456',
                                'first_name': 'Sunil', 'last_name': 'Pawar', 'phone_number': '+919800000001'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.gp.refresh_from_db()
        self.assertFalse(self.gp.must_change_password)
        self.assertTrue(self.gp.check_password('Better@Pass-456'))
        self.assertEqual((self.gp.first_name, self.gp.phone_number), ('Sunil', '+919800000001'))

    def test_phone_already_used_by_another_official_is_refused(self):
        r = self.api.post('/api/auth/change-password/', {'old_password': 'Temp@Pass-123', 'new_password': 'Better@Pass-456',
                                                         'phone_number': '+919000000902'}, format='json')
        self.assertEqual(r.status_code, 400)


class PanchayatAccountsPageTests(AccountsSetup):
    def test_zp_sees_every_village_with_its_login_and_open_complaints(self):
        Complaint.objects.create(title='No water', description='tap dry', category='water_supply', location=self.paud,
                                 citizen=self.citizen, citizen_name='Asha', citizen_phone='9')
        self.api.force_authenticate(self.zp)
        rows = {r['village']: r for r in self.api.get('/api/panchayat-accounts/').json()}
        self.assertEqual(set(rows), {'Paud', 'Wagholi'})
        self.assertEqual(rows['Paud']['username'], 'gp_demo')
        self.assertEqual(rows['Paud']['open_complaints'], 1)
        self.assertIsNone(rows['Wagholi']['username'])

    def test_zp_creates_a_login_and_resets_a_password(self):
        self.api.force_authenticate(self.zp)
        r = self.api.post('/api/panchayat-accounts/', {'location': str(self.wagholi.id)}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        gp = User.objects.get(username=r.json()['username'])
        self.assertTrue(gp.check_password(r.json()['password']))
        r = self.api.post(f'/api/panchayat-accounts/{gp.id}/reset-password/')
        self.assertEqual(r.status_code, 200)
        gp.refresh_from_db()
        self.assertTrue(gp.check_password(r.json()['password']))
        self.assertTrue(gp.must_change_password)

    def test_only_the_zilla_parishad(self):
        self.api.force_authenticate(self.gp_paud)
        self.assertEqual(self.api.get('/api/panchayat-accounts/').status_code, 403)
        self.api.force_authenticate(self.citizen)
        self.assertEqual(self.api.get('/api/panchayat-accounts/').status_code, 403)


@override_settings(PUSH_ENABLED=False)
class EscalationFlowTests(AccountsSetup):
    def complaint(self, place=None, **kw):
        return Complaint.objects.create(title='Broken handpump', description='no water for 3 days', category='water_supply',
                                        location=place or self.paud, citizen=self.citizen, citizen_name='Asha',
                                        citizen_phone='9', **kw)

    def test_escalation_by_the_panchayat_alerts_the_zilla_parishad(self):
        c = self.complaint()
        self.api.force_authenticate(self.gp_paud)
        r = self.api.post(f'/api/complaints/{c.id}/escalate/', {'reason': 'Needs district funds'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(Notification.objects.filter(recipient=self.zp, title__icontains=c.ticket_number).exists())

    def test_missed_deadline_alerts_the_zilla_parishad(self):
        c = self.complaint()
        Complaint.objects.filter(pk=c.pk).update(due_at=timezone.now() - timedelta(hours=1))
        escalate_overdue()
        self.assertTrue(Notification.objects.filter(recipient=self.zp, title__icontains=c.ticket_number).exists())

    def test_panchayat_follows_its_escalated_complaints_without_changing_them(self):
        c = self.complaint(status='escalated', escalated_to='zilla_parishad')
        self.api.force_authenticate(self.gp_paud)
        tickets = [x['ticket_number'] for x in self.api.get('/api/complaints/').json()['results']]
        self.assertIn(c.ticket_number, tickets)
        self.assertEqual(self.api.patch(f'/api/complaints/{c.id}/', {'priority': 'low'}, format='json').status_code, 403)
        self.assertEqual(self.api.post(f'/api/complaints/{c.id}/resolve/', {'resolution_notes': 'done'}, format='json').status_code, 403)
        self.api.force_authenticate(self.zp)  # the Zilla Parishad handles it
        self.assertEqual(self.api.post(f'/api/complaints/{c.id}/resolve/', {'resolution_notes': 'done'}, format='json').status_code, 200)

    def test_complaint_in_a_village_without_a_panchayat_login_goes_to_the_zp_at_once(self):
        self.api.force_authenticate(self.citizen)
        r = self.api.post('/api/complaints/', {'title': 'Street light broken', 'description': 'dark road at night for a week',
                                               'category': 'electricity', 'location': str(self.wagholi.id),
                                               'citizen_name': 'Asha', 'citizen_phone': '+919000000903'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(Notification.objects.filter(recipient=self.zp, title__icontains=r.json()['complaint_id']).exists())
