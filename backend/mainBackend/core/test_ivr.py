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

    def test_everyday_words_are_not_taken_for_a_village(self):
        for name in ('Paud', 'Daund', 'Loni Kalbhor', 'Pimpri-Chinchwad'):
            Location.objects.create(name=name, latitude=18.5, longitude=73.8, type='village')
        # पानी / पाणी / paani have the same consonants as Pune; दिन (day) is close to Daund
        for said in ('तीन दिन से पानी नहीं आ रहा', 'pani nahi aa raha', 'हमारे गांव में बिजली नहीं है', 'मेरा नाम पवन है'):
            self.assertIsNone(ivr.match_place(said), said)
        for said, name in (('पौड गाव में पाणी नाही', 'Paud'), ('हिंजवडी', 'Hinjewadi'), ('हिंजेवाडी गावात', 'Hinjewadi'),
                           ('पुणे', 'Pune'), ('दौंड', 'Daund'), ('लोणी काळभोर', 'Loni Kalbhor'), ('पिंपरी', 'Pimpri-Chinchwad'),
                           ('pirangut', 'Pirangut'), ('हिंजवडी में तीन दिन से पानी नहीं है', 'Hinjewadi')):
            self.assertEqual(getattr(ivr.match_place(said), 'name', None), name, said)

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
    def schemes(self):
        from . import assistant
        from .models import Scheme, SchemeDocument
        assistant._index.clear()
        kisan = Scheme.objects.create(name='Pradhan Mantri Kisan Samman Nidhi (PM-KISAN)', department='Agriculture',
                                      description='Income support of Rs 6000 a year for farmer families',
                                      benefits='Rs 6000 a year in three instalments.', eligibility='Farmer families')
        SchemeDocument.objects.create(scheme=kisan, document_name='Aadhaar card')
        SchemeDocument.objects.create(scheme=kisan, document_name='7/12 extract')
        Scheme.objects.create(name='Widow Pension Scheme', description='Monthly pension for widows', benefits='Rs 1500 a month',
                              eligibility='Widows', department='Social Justice')
        assistant.index_schemes()
        return kisan

    def ask(self, question, **extra):
        r = self.api.post('/api/ivr/ask/', {'question': question, 'language': 'hi', **extra}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_ask_reads_schemes_from_our_data_without_gemini(self):
        kisan = self.schemes()
        body = self.ask('kisan ke liye kaun si yojana hai', phone='9000000702')
        self.assertEqual(body['mode'], 'search')  # Gemini is off in tests
        self.assertIn('योजना', body['answer'])  # said in Hindi, not "Here are schemes"
        self.assertNotIn('\n', body['answer'])
        self.assertNotIn('•', body['answer'])
        self.assertNotIn('प्रोफ़ाइल भरें', body['answer'])  # no "fill your profile in the app" on the phone
        self.assertEqual(body['schemes'][0], {'id': str(kisan.id), 'name': kisan.name})
        self.assertNotIn('(PM-KISAN)', body['answer'])
        self.assertEqual(self.api.post('/api/ivr/ask/', {'question': ' '}, format='json').status_code, 400)

    def test_services_and_documents_questions_get_the_service_note(self):
        self.schemes()
        body = self.ask('राशन कार्ड कैसे बनवाएं', topic='services')
        self.assertEqual(body['mode'], 'help')
        self.assertIn('तहसील', body['answer'])
        body = self.ask('जन्म प्रमाणपत्र कहाँ मिलेगा', topic='documents')
        self.assertIn('ग्राम पंचायत', body['answer'])
        body = self.ask('सातबारा उतारा कसा मिळेल', topic='services', language='mr')
        self.assertIn('तलाठी', body['answer'])
        self.assertNotIn('7/12', body['answer'])  # said as सातबारा
        # a documents question is not mistaken for an emergency (दस्तावेज़ starts with दस्त, diarrhoea)
        body = self.ask('आय प्रमाणपत्र के लिए कौन से दस्तावेज़ चाहिए', topic='documents')
        self.assertFalse(body['danger'])
        self.assertNotIn('112', body['answer'])

    def test_nothing_found_says_so_in_the_callers_language(self):
        body = self.ask('xyzzy plugh', language='mr')
        self.assertEqual(body['mode'], 'none')
        self.assertIn('माहिती मिळाली नाही', body['answer'])
        self.assertIn('स्वागत', self.ask('धन्यवाद')['answer'])

    def test_follow_up_about_the_scheme_just_heard(self):
        kisan = self.schemes()
        body = self.ask('इसके लिए कौन से दस्तावेज़ चाहिए', last_scheme=str(kisan.id))
        self.assertEqual(body['mode'], 'facts')
        self.assertIn('Aadhaar card', body['answer'])  # no translator in tests: the document names stay as stored
        self.assertNotIn('http', body['answer'])
        # a question of its own is not a follow-up
        self.assertEqual(self.ask('राशन कार्ड कहाँ बनता है', topic='services', last_scheme=str(kisan.id))['mode'], 'help')

    @override_settings(GEMINI_API_KEY='test-key', GEMINI_PHONE_MODEL='fast-model', IVR_LLM_SECONDS=4)
    def test_ask_uses_the_phone_rules_and_the_call_so_far(self):
        kisan = self.schemes()
        reply = mock.Mock(status_code=200)
        reply.json.return_value = {'candidates': [{'content': {'parts': [
            {'text': 'प्रधानमंत्री किसान सम्मान निधि में साल के 6000 रुपये मिलते हैं।\nUSED: 1'}]}}]}
        with mock.patch('core.assistant._post', return_value=reply) as post:
            body = self.ask('kisan yojana mein kitna paisa milta hai', topic='schemes', history=[
                {'role': 'user', 'text': 'kisan yojana batao'}, {'role': 'assistant', 'text': 'PM Kisan hai.'}])
        self.assertEqual(body['answer'], 'प्रधानमंत्री किसान सम्मान निधि में साल के 6000 रुपये मिलते हैं।')
        self.assertEqual(body['mode'], 'ai')
        self.assertEqual(body['schemes'][0]['id'], str(kisan.id))
        sent, model, seconds = post.call_args.args
        self.assertEqual(model, 'fast-model')
        self.assertTrue(1.5 <= seconds <= 4, seconds)  # what is left of the 4 s after searching
        prompt = sent['systemInstruction']['parts'][0]['text']
        self.assertIn('phone line', prompt)
        self.assertIn('Devanagari', prompt)
        self.assertIn('government schemes', prompt)
        self.assertEqual([c['role'] for c in sent['contents']], ['user', 'model', 'user'])
        # the same question again comes from the answer kept for a day, without Gemini
        with mock.patch('core.assistant._post') as post:
            again = self.ask('kisan yojana mein kitna paisa milta hai', topic='schemes', history=[
                {'role': 'user', 'text': 'kisan yojana batao'}, {'role': 'assistant', 'text': 'PM Kisan hai.'}])
        post.assert_not_called()
        self.assertEqual(again['answer'], body['answer'])

    def test_asking_words_do_not_drown_the_scheme_name(self):
        self.assertEqual(ivr._subject('विधवा पेंशन के लिए कौन से कागज़ लगते हैं?'), 'विधवा पेंशन')
        self.assertEqual(ivr._subject('what documents are needed for widow pension'), 'widow pension')
        self.assertEqual(ivr._subject('कौन से कागज़ लगते हैं'), '')
        self.assertEqual(ivr._item('2. सात बारा उतारा।'), 'सात बारा उतारा')
        self.assertEqual(ivr._item('Aadhaar card, 2. 7/12, 3. 8-A.'), 'Aadhaar card, 7/12, 8-A')

    @override_settings(GEMINI_API_KEY='test-key', IVR_LLM_SECONDS=5)
    def test_phone_time_limit_is_mostly_the_wait_for_the_answer(self):
        from . import assistant
        reply = mock.Mock(status_code=200)
        reply.json.return_value = {'candidates': [{'content': {'parts': [{'text': 'ok\nUSED: none'}]}}]}
        with mock.patch('core.assistant.requests.post', return_value=reply) as post:
            assistant._gemini('hindi', [], 'q', 'ctx', phone=True, seconds=5)
            self.assertEqual(post.call_args.kwargs['timeout'], (1.5, 3.5))
            assistant._gemini('hindi', [], 'q', 'ctx')  # the app keeps its own limits
            self.assertEqual(post.call_args.kwargs['timeout'], (assistant.LLM_CONNECT_S,
                                                                assistant.LLM_TOTAL_S - assistant.LLM_CONNECT_S))

    @override_settings(GEMINI_API_KEY='test-key', IVR_LLM_SECONDS=2)
    def test_an_answer_trickling_in_is_not_waited_for(self):
        import time as clock
        self.schemes()

        def slow(*args, **kwargs):
            clock.sleep(4)  # each read in time, the whole answer far too late
            return mock.Mock(status_code=200, json=lambda: {})
        started = clock.monotonic()
        with mock.patch('core.assistant._post', side_effect=slow):
            body = self.ask('kisan ke liye kaun si yojana hai')
        self.assertLess(clock.monotonic() - started, 3.5)
        self.assertEqual(body['mode'], 'search')

    def test_document_lists_are_read_without_their_asides(self):
        self.assertEqual(ivr._items(['आयु प्रमाण (स्कूल द्वारा जारी', 'या मेडिकल बोर्ड से)', 'आधार कार्ड।', '2. राशन कार्ड']),
                         ['आयु प्रमाण', 'आधार कार्ड', 'राशन कार्ड'])
        self.assertEqual(ivr._short_name('NSAP - Indira Gandhi National Old Age Pension Scheme'),
                         'Indira Gandhi National Old Age Pension Scheme')
        self.assertEqual(ivr._short_name('एन. एस. ए. पी.-इंदिरा गांधी राष्ट्रीय वृद्धावस्था पेंशन योजना।'),
                         'इंदिरा गांधी राष्ट्रीय वृद्धावस्था पेंशन योजना')

    @override_settings(GEMINI_API_KEY='test-key')
    def test_slow_gemini_falls_back_to_our_data(self):
        import requests
        self.schemes()
        with mock.patch('core.assistant._post', side_effect=requests.Timeout('slow')):
            body = self.ask('kisan ke liye kaun si yojana hai')
        self.assertEqual(body['mode'], 'search')
        self.assertIn('योजना', body['answer'])

    def test_caller_and_complaint_check(self):
        from .models import CitizenProfile
        CitizenProfile.objects.create(user=self.citizen, language='marathi')
        self.citizen.first_name = 'Sita'
        self.citizen.save()
        self.assertEqual(self.api.get('/api/ivr/caller/', {'phone': '9000000702'}).json(),
                         {'registered': True, 'language': 'mr', 'name': 'Sita'})
        self.assertEqual(self.api.get('/api/ivr/caller/', {'phone': '9999999999'}).json(),
                         {'registered': False, 'language': '', 'name': ''})
        r = self.api.post('/api/ivr/complaint-check/', {'text': 'हिंजवडी में तीन दिन से पानी नहीं है'}, format='json').json()
        self.assertEqual((r['place'], r['heard'], r['danger']), ('Hinjewadi', 'हिंजवडी', ''))
        r = self.api.post('/api/ivr/complaint-check/', {'text': 'बिजली का तार सड़क पर गिरा है'}, format='json').json()
        self.assertEqual(r['place'], '')
        self.assertTrue(r['danger'])
        self.assertEqual(APIClient().get('/api/ivr/caller/', {'phone': '9000000702'}).status_code, 403)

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
