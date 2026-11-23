"""Accounts: app and dashboard as separate sides, sign-up with an emailed code, "Forgot password" by SMS or
email, and the dashboard served at the site root."""
import re
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import CitizenProfile, EmailCode, PasswordResetCode, User

FORGOT = '/api/auth/password/forgot/'
RESET = '/api/auth/password/reset/'
TOKEN = '/api/auth/token/'
SIGNUP_CODE = '/api/auth/signup/code/'
REGISTER = '/api/users/register/'
NO_SMTP = dict(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend', EMAIL_HOST='smtp.gmail.com',
               EMAIL_HOST_USER='', EMAIL_HOST_PASSWORD='')


class NoTwilio:
    client = None


def code_in(text):
    return re.search(r'\b(\d{6})\b', text).group(1)


class AccountTestCase(TestCase):
    def setUp(self):
        cache.clear()  # the sign-in throttle counts across tests
        no_sms = mock.patch('core.accounts.twilio_service', NoTwilio())  # tests that need SMS patch it again
        no_sms.start()
        self.addCleanup(no_sms.stop)
        self.api = APIClient()
        # the same mobile number on both sides: an officer who is also a citizen
        self.officer = User.objects.create_user('swapnil_t', password='Officer@123', role='zilla_parishad_admin',
                                                phone_number='+919800000101', email='officer@example.com')
        self.citizen = User.objects.create_user('9800000102', password='Citizen@123', role='citizen',
                                                phone_number='+919800000102', email='asha@gmail.com', email_verified=True)

    def sign_in(self, login, password, platform=None):
        body = {'username': login, 'password': password}
        if platform:
            body['platform'] = platform
        return self.api.post(TOKEN, body, format='json')

    def signup(self, mobile='9800000101', email='swapnil.t@gmail.com', password='Village@2026', code=None, name='Swapnil'):
        if code is None:
            reply = self.api.post(SIGNUP_CODE, {'email': email, 'mobile': mobile, 'language': 'english'}, format='json')
            self.assertEqual(reply.status_code, 200, reply.content)
            code = code_in(mail.outbox[-1].body)
        return self.api.post(REGISTER, {
            'username': mobile, 'phone_number': f'+91{mobile}', 'email': email, 'first_name': name, 'last_name': '',
            'password': password, 'password2': password, 'email_code': code}, format='json')


class SidesTests(AccountTestCase):
    def test_officer_number_does_not_block_app_sign_up(self):
        reply = self.signup()
        self.assertEqual(reply.status_code, 201, reply.content)
        twin = User.objects.get(username='9800000101')
        self.assertEqual((twin.role, twin.phone_number, twin.email_verified), ('citizen', '+919800000101', True))
        # each side signs in to its own account with the same number
        self.assertEqual(self.sign_in('9800000101', 'Village@2026', 'app').status_code, 200)
        self.assertEqual(self.sign_in('9800000101', 'Officer@123', 'dashboard').status_code, 200)
        self.assertEqual(self.sign_in('9800000101', 'Officer@123', 'app').status_code, 401)

    def test_the_wrong_side_is_refused_with_a_reason(self):
        reply = self.sign_in('swapnil_t', 'Officer@123', 'app')
        self.assertEqual((reply.status_code, reply.json()['code']), (401, 'wrong_platform'))
        reply = self.sign_in('9800000102', 'Citizen@123', 'dashboard')
        self.assertEqual((reply.status_code, reply.json()['code']), (401, 'wrong_platform'))
        self.assertIn('citizen account', reply.json()['detail'])

    def test_mobile_number_signs_in_on_each_side(self):
        self.assertEqual(self.sign_in('+91 98000 00101', 'Officer@123', 'dashboard').status_code, 200)
        self.assertEqual(self.sign_in('9800000102', 'Citizen@123', 'app').status_code, 200)

    def test_older_app_builds_without_platform_still_sign_in(self):
        self.assertEqual(self.sign_in('9800000101', 'Officer@123').status_code, 200)
        self.assertEqual(self.sign_in('swapnil_t', 'Officer@123').status_code, 200)
        self.assertEqual(self.sign_in('9800000101', 'nope-nope').status_code, 401)

    def test_refreshing_a_deleted_account_ends_the_session_instead_of_crashing(self):
        refresh = self.sign_in('9800000102', 'Citizen@123', 'app').json()['refresh']
        self.assertEqual(self.api.post('/api/auth/token/refresh/', {'refresh': refresh}, format='json').status_code, 200)
        self.citizen.delete()
        reply = self.api.post('/api/auth/token/refresh/', {'refresh': refresh}, format='json')
        self.assertEqual(reply.status_code, 401)

    def test_number_stored_without_country_code_is_found(self):
        User.objects.create_user('old_account', password='Old@12345', phone_number='9800000103')
        self.assertEqual(self.sign_in('9800000103', 'Old@12345', 'app').status_code, 200)

    def test_a_citizen_number_cannot_sign_up_twice(self):
        reply = self.api.post(SIGNUP_CODE, {'email': 'other@gmail.com', 'mobile': '9800000102'}, format='json')
        self.assertEqual((reply.status_code, reply.json()['code']), (400, 'mobile_taken'))
        self.assertEqual(mail.outbox, [])


class SignupEmailTests(AccountTestCase):
    def test_code_is_emailed_in_the_chosen_language(self):
        reply = self.api.post(SIGNUP_CODE, {'email': ' Swapnil.T@Gmail.com ', 'mobile': '9800000101', 'language': 'marathi'},
                              format='json')
        self.assertEqual(reply.json(), {'sent': True, 'via': 'email', 'to': 'sw*******@gmail.com', 'minutes': 10})
        self.assertEqual(mail.outbox[0].to, ['swapnil.t@gmail.com'])
        self.assertIn('नीती निधी', mail.outbox[0].subject)
        self.assertIn('नीती निधी', mail.outbox[0].from_email)  # sender name in the same language
        self.assertNotIn('verification code', mail.outbox[0].body)  # no English mixed in
        self.assertNotIn(code_in(mail.outbox[0].body), EmailCode.objects.get().code_hash)  # stored hashed

    def test_account_needs_the_code(self):
        self.api.post(SIGNUP_CODE, {'email': 'swapnil.t@gmail.com', 'mobile': '9800000101'}, format='json')
        right = code_in(mail.outbox[-1].body)
        wrong = '000000' if right != '000000' else '111111'
        self.assertEqual(self.signup(code='').json()['code'], 'need_code')
        self.assertEqual(self.signup(code=wrong).json()['code'], 'wrong_code')
        self.assertFalse(User.objects.filter(username='9800000101').exists())
        self.assertEqual(self.signup(code=right).status_code, 201)
        self.assertFalse(EmailCode.objects.filter(used_at__isnull=True).exists())

    def test_code_belongs_to_the_address_it_was_sent_to(self):
        self.api.post(SIGNUP_CODE, {'email': 'swapnil.t@gmail.com', 'mobile': '9800000101'}, format='json')
        code = code_in(mail.outbox[-1].body)
        self.assertEqual(self.signup(email='someone.else@gmail.com', code=code).json()['code'], 'code_expired')

    def test_email_is_required_and_must_be_real(self):
        for bad in ['', 'not-an-email', '9800000101@nitinidhi.local', 'a@example.com']:
            reply = self.api.post(SIGNUP_CODE, {'email': bad, 'mobile': '9800000101'}, format='json')
            self.assertEqual(reply.json()['code'], 'bad_email', bad)
        reply = self.api.post(REGISTER, {'username': '9800000105', 'phone_number': '+919800000105', 'first_name': 'A',
                                         'password': 'Village@2026', 'password2': 'Village@2026'}, format='json')
        self.assertIn('email', reply.json())

    def test_three_codes_an_hour_per_address(self):
        for _ in range(3):
            self.api.post(SIGNUP_CODE, {'email': 'swapnil.t@gmail.com', 'mobile': '9800000101'}, format='json')
        reply = self.api.post(SIGNUP_CODE, {'email': 'swapnil.t@gmail.com', 'mobile': '9800000101'}, format='json')
        self.assertEqual((reply.status_code, reply.json()['code']), (429, 'too_many_codes'))

    @override_settings(DEBUG=True, **NO_SMTP)
    def test_without_email_set_up_the_code_goes_to_the_log_while_debugging(self):
        with self.assertLogs('core.accounts', level='WARNING') as logs:
            reply = self.api.post(SIGNUP_CODE, {'email': 'swapnil.t@gmail.com', 'mobile': '9800000101'}, format='json')
        self.assertEqual(reply.json()['via'], 'log')
        code = re.search(r'SIGN-UP EMAIL CODE .*: (\d{6})', '\n'.join(logs.output)).group(1)
        self.assertEqual(self.signup(code=code).status_code, 201)

    @override_settings(DEBUG=False, **NO_SMTP)
    def test_without_email_set_up_sign_up_is_off(self):
        reply = self.api.post(SIGNUP_CODE, {'email': 'swapnil.t@gmail.com', 'mobile': '9800000101'}, format='json')
        self.assertEqual((reply.status_code, reply.json()['code']), (503, 'email_off'))

    def test_mail_server_failure_is_reported(self):
        with mock.patch('core.accounts.send_mail', side_effect=OSError('connection refused')):
            reply = self.api.post(SIGNUP_CODE, {'email': 'swapnil.t@gmail.com', 'mobile': '9800000101'}, format='json')
        self.assertEqual((reply.status_code, reply.json()['code']), (502, 'send_failed'))

    def test_profile_shows_the_email_but_does_not_change_it(self):
        CitizenProfile.objects.create(user=self.citizen)
        self.api.force_authenticate(self.citizen)
        reply = self.api.patch('/api/profile/', {'email': 'new@gmail.com', 'first_name': 'Asha'}, format='json')
        self.assertEqual(reply.status_code, 200, reply.content)
        self.citizen.refresh_from_db()
        self.assertEqual((self.citizen.email, self.citizen.first_name), ('asha@gmail.com', 'Asha'))
        self.assertTrue(reply.json()['email_verified'])


class ForgotPasswordTests(AccountTestCase):
    def ask(self, mobile='9800000102'):
        return self.api.post(FORGOT, {'mobile': mobile, 'language': 'hindi'}, format='json')

    def reset(self, code, password='Fresh@Pass99', mobile='9800000102'):
        return self.api.post(RESET, {'mobile': mobile, 'code': code, 'password': password}, format='json')

    def test_without_sms_the_code_goes_to_the_checked_email(self):
        reply = self.ask()
        self.assertEqual(reply.json(), {'sent': True, 'via': 'email', 'to': 'as***@gmail.com', 'minutes': 10})
        self.assertIn('नीति निधि', mail.outbox[0].subject)
        self.assertEqual(self.reset(code_in(mail.outbox[0].body)).status_code, 200)
        self.assertEqual(self.sign_in('9800000102', 'Fresh@Pass99', 'app').status_code, 200)
        self.assertEqual(self.sign_in('9800000102', 'Citizen@123', 'app').status_code, 401)

    def test_each_language_gets_its_own_email(self):
        for lang, name in [('english', 'Niti Nidhi'), ('hindi', 'नीति निधि'), ('marathi', 'नीती निधी')]:
            cache.clear()
            PasswordResetCode.objects.all().delete()
            mail.outbox = []
            self.api.post(FORGOT, {'mobile': '9800000102', 'language': lang}, format='json')
            self.assertTrue(mail.outbox[0].from_email.startswith(name), lang)
            self.assertIn(name, mail.outbox[0].subject, lang)

    def test_without_a_language_the_profile_language_is_used(self):
        CitizenProfile.objects.create(user=self.citizen, language='marathi')
        self.api.post(FORGOT, {'mobile': '9800000102'}, format='json')
        self.assertIn('नीती निधी', mail.outbox[0].subject)
        self.assertIn('पासवर्ड बदलण्याचा कोड', mail.outbox[0].body)

    def test_officer_accounts_are_not_reset_from_the_app(self):
        reply = self.ask('9800000101')  # only an officer has this number
        self.assertEqual(reply.json(), {'sent': True, 'via': 'email', 'minutes': 10})
        self.assertFalse(PasswordResetCode.objects.exists())
        self.assertEqual(mail.outbox, [])

    def test_unknown_number_gets_the_same_reply_and_no_code(self):
        self.assertEqual(self.ask('9800000999').json(), {'sent': True, 'via': 'email', 'minutes': 10})
        self.assertFalse(PasswordResetCode.objects.exists())
        self.assertEqual(self.reset('123456', mobile='9800000999').json()['code'], 'code_expired')

    def test_unchecked_email_is_not_used(self):
        self.citizen.email_verified = False
        self.citizen.save()
        reply = self.ask()
        self.assertEqual((reply.status_code, reply.json()['code']), (503, 'no_channel'))
        self.assertEqual(mail.outbox, [])

    @override_settings(DEBUG=True)
    def test_while_debugging_an_account_without_checked_email_gets_the_code_in_the_log(self):
        self.citizen.email_verified = False
        self.citizen.save()
        with self.assertLogs('core.accounts', level='WARNING') as logs:
            reply = self.ask()
        self.assertEqual(reply.json()['via'], 'log')
        code = re.search(r'PASSWORD RESET CODE .*: (\d{6})', '\n'.join(logs.output)).group(1)
        self.assertEqual(self.reset(code).status_code, 200)

    def test_bad_number(self):
        self.assertEqual(self.ask('12345').json()['code'], 'bad_mobile')

    def test_five_wrong_tries_end_the_code(self):
        self.ask()
        code = code_in(mail.outbox[0].body)
        wrong = '000000' if code != '000000' else '111111'
        for left in (4, 3, 2, 1):
            self.assertEqual(self.reset(wrong).json(), {'code': 'wrong_code', 'detail': 'That code is not right.', 'tries_left': left})
        self.assertEqual(self.reset(wrong).json()['code'], 'too_many_tries')
        self.assertEqual(self.reset(code).json()['code'], 'code_expired')

    def test_expired_and_reused_codes(self):
        self.ask()
        code = code_in(mail.outbox[0].body)
        self.assertEqual(self.reset(code).status_code, 200)
        self.assertEqual(self.reset(code, 'Other@Pass77').json()['code'], 'code_expired')
        self.ask()
        PasswordResetCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.reset(code_in(mail.outbox[1].body)).json()['code'], 'code_expired')

    def test_only_the_newest_code_works(self):
        self.ask()
        self.ask()
        first, second = code_in(mail.outbox[0].body), code_in(mail.outbox[1].body)
        if first != second:
            self.assertEqual(self.reset(first).json()['code'], 'wrong_code')
        self.assertEqual(self.reset(second).status_code, 200)

    def test_three_codes_an_hour(self):
        for _ in range(3):
            self.ask()
        self.assertEqual((self.ask().status_code, self.ask().json()['code']), (429, 'too_many_codes'))

    def test_weak_password_keeps_the_code_usable(self):
        self.ask()
        code = code_in(mail.outbox[0].body)
        self.assertEqual(self.reset(code, password='12345678').json()['code'], 'weak_password')
        self.assertEqual(self.reset(code).status_code, 200)

    def test_sms_first_when_twilio_is_set(self):
        twilio = mock.Mock(client=object())
        twilio.send_sms.return_value = {'success': True}
        with mock.patch('core.accounts.twilio_service', twilio):
            reply = self.ask()
        self.assertEqual(reply.json()['via'], 'sms')
        self.assertEqual(twilio.send_sms.call_args.args[0], '+919800000102')
        self.assertEqual(mail.outbox, [])

    def test_failed_sms_falls_back_to_email(self):
        twilio = mock.Mock(client=object())
        twilio.send_sms.return_value = {'success': False, 'error': 'geo permission'}
        with mock.patch('core.accounts.twilio_service', twilio):
            reply = self.ask()
        self.assertEqual(reply.json()['via'], 'email')
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(DEBUG=False, **NO_SMTP)
    def test_nothing_set_up_means_reset_is_off(self):
        reply = self.ask()
        self.assertEqual((reply.status_code, reply.json()['code']), (503, 'reset_off'))
        self.assertFalse(PasswordResetCode.objects.exists())


class DashboardSiteTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        dist = Path(self.tmp.name)
        (dist / 'assets').mkdir()
        (dist / 'index.html').write_text('<div id="root"></div>', encoding='utf-8')
        (dist / 'assets' / 'index-abc123.js').write_text('console.log(1)', encoding='utf-8')
        (dist / 'robots.txt').write_text('User-agent: *', encoding='utf-8')
        self.settings_override = override_settings(DASHBOARD_DIST=str(dist))
        self.settings_override.enable()

    def tearDown(self):
        self.settings_override.disable()
        self.tmp.cleanup()

    def test_pages_get_the_app(self):
        for url in ['/', '/login', '/zilla-parishad/complaints', '/gram-panchayat/scheme-watch?tab=schedule']:
            reply = self.client.get(url)
            self.assertEqual(reply.status_code, 200, url)
            self.assertIn(b'id="root"', b''.join(reply.streaming_content))
            reply.close()
            self.assertEqual(reply['Cache-Control'], 'no-cache')

    def test_pages_let_map_tiles_see_the_site(self):
        # OpenStreetMap's tile servers refuse requests without a Referer; "same-origin" sends none to them
        reply = self.client.get('/zilla-parishad')
        reply.close()
        self.assertEqual(reply['Referrer-Policy'], 'strict-origin-when-cross-origin')

    def test_assets_are_served_as_javascript_and_cached(self):
        reply = self.client.get('/assets/index-abc123.js')
        reply.close()  # files stay open until the response is closed (and Windows cannot delete open files)
        self.assertEqual(reply.status_code, 200)
        self.assertTrue(reply['Content-Type'].startswith('text/javascript'))
        self.assertIn('immutable', reply['Cache-Control'])
        robots = self.client.get('/robots.txt')
        robots.close()
        self.assertEqual(robots.status_code, 200)

    def test_missing_files_and_backend_paths_are_not_the_app(self):
        self.assertEqual(self.client.get('/assets/old-999.js').status_code, 404)
        self.assertEqual(self.client.get('/api/no-such-thing/').status_code, 404)
        self.assertEqual(self.client.get('/ivr/twiml').status_code, 404)
        self.assertEqual(self.client.get('/api/schemes/').status_code, 401)  # the API still answers

    def test_no_reading_outside_the_dashboard_folder(self):
        for url in ['/..%2f..%2fmanage.py', '/assets/..%2f..%2f..%2fsettings.py', '/%2e%2e/%2e%2e/secret.txt']:
            reply = self.client.get(url)
            self.assertIn(reply.status_code, (200, 404), url)
            if reply.status_code == 200:
                self.assertIn(b'id="root"', b''.join(reply.streaming_content), url)
            reply.close()

    def test_only_reading(self):
        self.assertEqual(self.client.post('/login').status_code, 405)

    def test_not_built_yet(self):
        with override_settings(DASHBOARD_DIST=str(Path(self.tmp.name) / 'missing')):
            reply = self.client.get('/')
        self.assertEqual(reply.status_code, 503)
        self.assertIn(b'npm run build', reply.content)
