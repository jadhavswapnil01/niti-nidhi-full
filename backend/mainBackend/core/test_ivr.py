"""Phone line (main-ivr): complaints filed by phone, status read-out, Sahayak answers and SMS updates."""
from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from . import ivr
from .models import Complaint, Location, Notification, User

KEY = 'test-ivr-key'


@override_settings(IVR_API_KEY=KEY, IVR_FALLBACK_LOCATION='Pune')
class IVRTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.api.credentials(HTTP_X_IVR_KEY=KEY)
        self.village = Location.objects.create(name='Hinjewadi', latitude=18.59, longitude=73.73, type='village')
        self.other_village = Location.objects.create(name='Pirangut', latitude=18.5, longitude=73.6, type='village')
        self.city = Location.objects.create(name='Pune', latitude=18.52, longitude=73.85, type='city', is_urban=True)
        self.gp = User.objects.create_user('gp1', password='Pass@12345', role='gram_panchayat_admin',
                                           phone_number='+919000000701', panchayat=self.village)
        self.citizen = User.objects.create_user('sita', password='Pass@12345', role='citizen',
                                                phone_number='+919000000702', panchayat=self.other_village)

    def file(self, **data):
        body = {'phone': '+919812345678', 'description': 'Hamare gaon mein teen din se paani nahi aa raha hai',
                'language': 'hi'}
        body.update(data)
        return self.api.post('/api/ivr/complaints/', body, format='json')

    # ------------------------------------------------------------ access
    def test_key_is_required(self):
        anon = APIClient()
        self.assertEqual(anon.post('/api/ivr/complaints/', {}, format='json').status_code, 403)
        anon.credentials(HTTP_X_IVR_KEY='wrong')
        self.assertEqual(anon.get('/api/ivr/status/?phone=9812345678').status_code, 403)
        self.assertEqual(anon.post('/api/ivr/ask/', {'question': 'x'}, format='json').status_code, 403)

    @override_settings(IVR_API_KEY='')
    def test_phone_line_off_without_a_key(self):
        anon = APIClient()
        anon.credentials(HTTP_X_IVR_KEY='')
        self.assertEqual(anon.post('/api/ivr/complaints/', {}, format='json').status_code, 403)

    def test_a_citizen_login_is_not_enough(self):
        anon = APIClient()
        anon.force_authenticate(self.citizen)
        self.assertEqual(anon.get('/api/ivr/status/?phone=9812345678').status_code, 403)

    # ------------------------------------------------------------ filing
    def test_unknown_caller_with_village_said_in_devanagari(self):
        r = self.file(place='हिंजवडी', category='water_supply', title='Paani nahi')
        self.assertEqual(r.status_code, 201, r.content)
        out = r.json()
        self.assertTrue(out['complaint_id'])
        self.assertEqual(out['place'], 'Hinjewadi')
        self.assertFalse(out['linked_to_app'])
        c = Complaint.objects.get(ticket_number=out['complaint_id'])
        self.assertEqual(c.location, self.village)
        self.assertEqual(c.citizen.username, ivr.SYSTEM_USERNAME)
        self.assertFalse(c.citizen.is_active)
        self.assertFalse(c.citizen.has_usable_password())
        self.assertEqual(c.citizen_phone, '+919812345678')
        self.assertEqual(c.category, 'water_supply')
        self.assertFalse(c.is_urban)
        self.assertIsNotNone(c.due_at)
        # the village office hears about it
        self.assertTrue(Notification.objects.filter(recipient=self.gp, title__contains=c.ticket_number).exists())

    def test_village_said_in_english_letters(self):
        r = self.file(place='hinjavadi gaon')
        self.assertEqual(r.json()['place'], 'Hinjewadi')

    def test_unclear_village_goes_to_the_district_office_with_the_words_kept(self):
        r = self.file(place='Xyzabc')
        self.assertEqual(r.status_code, 201, r.content)
        c = Complaint.objects.get(ticket_number=r.json()['complaint_id'])
        self.assertEqual(c.location, self.city)
        self.assertTrue(c.is_urban)
        self.assertIn('Place as said on the call: Xyzabc', c.description)

    def test_registered_caller_is_linked_to_their_app_account(self):
        r = self.file(phone='09000000702')  # same number, spoken/sent another way
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()['linked_to_app'])
        c = Complaint.objects.get(ticket_number=r.json()['complaint_id'])
        self.assertEqual(c.citizen, self.citizen)
        self.assertEqual(c.location, self.other_village)  # no village said: their own panchayat

    def test_category_is_guessed_when_not_given(self):
        r = self.file(category='nonsense')
        self.assertIn(r.json()['category'], {k for k, _ in Complaint.CATEGORY_CHOICES})

    def test_empty_problem_is_refused(self):
        r = self.file(description='  hi ')
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Complaint.objects.exists())

    # ------------------------------------------------------------ status
    def test_status_by_phone(self):
        first = self.file(phone='9812345678').json()['complaint_id']
        self.file(phone='+919811111111')
        mine = self.file(phone='+919000000702').json()['complaint_id']
        r = self.api.get('/api/ivr/status/?phone=+919812345678')
        self.assertEqual([c['ticket_number'] for c in r.json()['complaints']], [first])
        self.assertEqual(r.json()['complaints'][0]['status'], 'pending')
        r = self.api.get('/api/ivr/status/', {'phone': '9000000702'})
        self.assertEqual([c['ticket_number'] for c in r.json()['complaints']], [mine])
        self.assertEqual(self.api.get('/api/ivr/status/?phone=abc').json(), {'complaints': []})

    # ------------------------------------------------------------ Sahayak
    def test_ask_answers_in_plain_sentences(self):
        r = self.api.post('/api/ivr/ask/', {'question': 'kisan ke liye kaun si yojana hai', 'language': 'hi',
                                            'phone': '9000000702'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertEqual(body['mode'], 'search')  # Gemini is off in tests
        self.assertTrue(body['answer'])
        self.assertNotIn('\n', body['answer'])
        self.assertNotIn('http', body['answer'])
        self.assertEqual(self.api.post('/api/ivr/ask/', {'question': ' '}, format='json').status_code, 400)

    @override_settings(GEMINI_API_KEY='test-key')
    def test_ask_uses_the_phone_rules_and_the_call_so_far(self):
        reply = mock.Mock(status_code=200)
        reply.json.return_value = {'candidates': [{'content': {'parts': [{'text': 'PM Kisan mein saal ke chhe hazaar rupaye milte hain.\nUSED: none'}]}}]}
        with mock.patch('core.assistant._post', return_value=reply) as post:
            r = self.api.post('/api/ivr/ask/', {'question': 'iske liye kya chahiye', 'language': 'hi', 'history': [
                {'role': 'user', 'text': 'kisan yojana batao'}, {'role': 'assistant', 'text': 'PM Kisan hai.'}]},
                format='json')
        self.assertEqual(r.json()['answer'], 'PM Kisan mein saal ke chhe hazaar rupaye milte hain.')
        self.assertEqual(r.json()['mode'], 'ai')
        body = post.call_args.args[0]
        self.assertIn('read aloud on a phone call', body['systemInstruction']['parts'][0]['text'])
        self.assertEqual([c['role'] for c in body['contents']], ['user', 'model', 'user'])

    def test_for_speech_trims_long_answers_at_a_sentence(self):
        text = ivr._for_speech('• **One**: http://x.in/a\n' + 'Short sentence. ' * 80)
        self.assertLessEqual(len(text), 700)
        self.assertTrue(text.endswith('.'))
        self.assertNotIn('*', text)
        said = ivr._for_speech('आपले सरकार पोर्टल (aaplesarkar.mahaonline.gov.in) पर आवेदन करें। Rs. 6,000 milte hain.')
        self.assertNotIn('gov.in', said)
        self.assertIn('आपले सरकार पोर्टल', said)
        self.assertIn('Rs. 6,000', said)

    # ------------------------------------------------------------ telling the caller
    def test_phone_caller_gets_an_sms_when_resolved(self):
        ticket = self.file(place='Hinjewadi').json()['complaint_id']
        c = Complaint.objects.get(ticket_number=ticket)
        staff = APIClient()
        staff.force_authenticate(self.gp)
        with mock.patch('core.twilio_service.twilio_service.send_sms', return_value={'success': True}) as sms:
            r = staff.post(f'/api/complaints/{c.id}/resolve/', {'resolution_notes': 'Pipe fixed'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        sms.assert_called_once()
        number, body = sms.call_args.args
        self.assertEqual(number, '+919812345678')
        self.assertIn(ticket, body)
        self.assertNotIn('tell us how we did', body)
        self.assertFalse(Notification.objects.filter(recipient__username=ivr.SYSTEM_USERNAME).exists())

    def test_app_user_gets_a_notification_not_an_sms(self):
        ticket = self.file(phone='+919000000702').json()['complaint_id']
        c = Complaint.objects.get(ticket_number=ticket)
        with mock.patch('core.twilio_service.twilio_service.send_sms') as sms:
            ivr.tell_citizen(c, 'Complaint update', 'Your complaint is now: In Progress.')
        sms.assert_not_called()
        self.assertTrue(Notification.objects.filter(recipient=self.citizen, title='Complaint update').exists())

    # ------------------------------------------------------------ the app is unchanged
    def test_app_complaint_create_still_returns_ticket(self):
        app = APIClient()
        app.force_authenticate(self.citizen)
        r = app.post('/api/complaints/', {'title': 'Road broken', 'description': 'Big potholes near the school',
                                          'category': 'roads', 'location': str(self.village.id),
                                          'citizen_name': 'Sita', 'citizen_phone': '+919000000702',
                                          'is_urban': False}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(set(r.json()), {'complaint_id'})
