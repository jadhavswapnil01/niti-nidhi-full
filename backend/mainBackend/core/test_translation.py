"""Server-side translation: stored translations, the app's language, pages, the background catch-up and pushes."""
from unittest import mock

import requests
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from . import notifications, translation
from .models import CitizenProfile, DeviceToken, NewsItem, Notification, Scheme, SchemeDocument, Translation
from .tests import make_user

URL = 'http://translator.test'


class FakeService:
    """Stands in for translator/server.py: 'Hello' -> '[hindi] Hello'. Also answers Expo pushes."""

    def __init__(self, down=False):
        self.down = down
        self.calls = []
        self.pushes = []
        self.keep = set()  # texts the translator gives back unchanged (a figure it could not carry over safely)

    def post(self, url, json=None, **kw):
        if not url.startswith(URL):  # an Expo push
            self.pushes += json
            reply = mock.Mock(status_code=200)
            reply.json.return_value = {'data': [{'status': 'ok', 'id': f't{i}'} for i in range(len(json))]}
            return reply
        if self.down:
            raise requests.ConnectionError('refused')
        self.calls.append(json)
        reply = mock.Mock(status_code=200)
        reply.json.return_value = {'translations': [t if t in self.keep else f"[{json['target']}] {t}" for t in json['texts']]}
        return reply

    def get(self, url, **kw):
        reply = mock.Mock(status_code=200)
        reply.json.return_value = {'ready': not self.down}
        return reply

    def texts(self):
        return [t for c in self.calls for t in c['texts']]


@override_settings(TRANSLATOR_URL=URL, TRANSLATE_WAIT_SECONDS=5)
class TranslationTests(TestCase):
    def setUp(self):
        translation._down_until = 0.0
        self.fake = FakeService()
        patches = [mock.patch('core.translation.requests.post', side_effect=self.fake.post),
                   mock.patch('core.translation.requests.get', side_effect=self.fake.get)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.api = APIClient()
        self.citizen = make_user('tr_cit', 'citizen', '+919000000801')
        self.official = make_user('tr_zp', 'zilla_parishad_admin', '+919000000802')
        self.scheme = Scheme.objects.create(name='Widow Pension', description='Monthly help for widows.',
                                            eligibility='Widows aged 18 to 60.', benefits='Rs 1,500 a month.',
                                            department='Women', criteria={})
        SchemeDocument.objects.create(scheme=self.scheme, document_name='Aadhaar card')

    def test_only_english_words_are_sent(self):
        self.assertTrue(translation.needs('Aadhaar card'))
        for text in ('12,500', 'A-1', 'आधार कार्ड', '', None, '₹ 6000'):
            self.assertFalse(translation.needs(text), text)

    def test_translated_once_then_read_from_the_database(self):
        first = translation.translate(['Widow Pension', ' Widow Pension ', 'Aadhaar card'], 'hindi')
        self.assertEqual(first['Widow Pension'], '[hindi] Widow Pension')
        self.assertEqual(self.fake.texts(), ['Widow Pension', 'Aadhaar card'])  # duplicates and spaces folded
        self.assertEqual(Translation.objects.filter(lang='hindi').count(), 2)
        self.fake.calls.clear()
        again = translation.translate(['Widow Pension'], 'hindi')
        self.assertEqual(again['Widow Pension'], '[hindi] Widow Pension')
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(translation.translate(['Widow Pension'], 'english'), {})

    def test_service_down_keeps_english_and_does_not_fail(self):
        self.fake.down = True
        data = {'name': 'Widow Pension'}
        translation.localize(data, 'marathi', ('name',))
        self.assertEqual(data['name'], 'Widow Pension')

    def test_citizen_app_gets_its_language_and_dashboard_gets_english(self):
        self.api.force_authenticate(self.citizen)
        detail = self.api.get(f'/api/schemes/{self.scheme.id}/', HTTP_X_APP_LANGUAGE='marathi').json()
        self.assertEqual(detail['name'], '[marathi] Widow Pension')
        self.assertEqual(detail['eligibility'], '[marathi] Widows aged 18 to 60.')
        self.assertEqual(detail['required_documents'][0]['document_name'], '[marathi] Aadhaar card')
        self.assertEqual(detail['department'], 'Women')  # a category key the app translates itself
        cards = self.api.get('/api/schemes/?view=card', HTTP_X_APP_LANGUAGE='marathi').json()['results']
        self.assertEqual(cards[0]['name'], '[marathi] Widow Pension')
        english = self.api.get(f'/api/schemes/{self.scheme.id}/', HTTP_X_APP_LANGUAGE='english').json()
        self.assertEqual(english['name'], 'Widow Pension')
        self.api.force_authenticate(self.official)
        self.assertEqual(self.api.get(f'/api/schemes/{self.scheme.id}/').json()['name'], 'Widow Pension')

    def test_older_app_without_the_header_uses_the_saved_language(self):
        CitizenProfile.objects.create(user=self.citizen, language='hindi')
        self.api.force_authenticate(self.citizen)
        rows = self.api.get('/api/schemes/for-me/').json()['results']
        self.assertEqual(rows[0]['name'], '[hindi] Widow Pension')
        self.assertEqual(rows[0]['required_documents'], ['[hindi] Aadhaar card'])

    def test_news_and_notifications_are_translated(self):
        NewsItem.objects.create(title='Water cut on Monday', content='No water from 9 to 5.', category='general',
                                publishing_authority='Zilla Parishad, Pune', published_by=self.official)
        Notification.objects.create(recipient=self.citizen, title='Complaint update', message='Work has started')
        self.api.force_authenticate(self.citizen)
        news = self.api.get('/api/news/', HTTP_X_APP_LANGUAGE='hindi').json()['results'][0]
        self.assertEqual((news['title'], news['content']), ('[hindi] Water cut on Monday', '[hindi] No water from 9 to 5.'))
        note = self.api.get('/api/notifications/', HTTP_X_APP_LANGUAGE='hindi').json()['results'][0]
        self.assertEqual(note['message'], '[hindi] Work has started')

    def test_background_catch_up_translates_everything_and_then_has_nothing_left(self):
        stats = translation.run_backlog(seconds=60, langs=('hindi',))
        self.assertEqual(stats['waiting'], 0)
        sent = self.fake.texts()
        self.assertLess(sent.index('Widow Pension'), sent.index('Widows aged 18 to 60.'))  # names before details
        self.assertIn('Aadhaar card', sent)
        self.fake.calls.clear()
        self.assertEqual(translation.run_backlog(seconds=60, langs=('hindi',))['translated'], 0)
        self.assertEqual(self.fake.calls, [])
        Scheme.objects.filter(pk=self.scheme.pk).update(eligibility='Widows aged 18 to 65.')  # edited: done again
        translation.run_backlog(seconds=60, langs=('hindi',))
        self.assertEqual(self.fake.texts(), ['Widows aged 18 to 65.'])

    def test_text_kept_in_english_is_not_sent_again(self):
        self.fake.keep = {'Aadhaar card'}
        translation.run_backlog(seconds=60, langs=('hindi',))
        self.fake.calls.clear()
        stats = translation.run_backlog(seconds=60, langs=('hindi',))
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(stats['waiting'], 0)
        data = {'name': 'Aadhaar card'}
        translation.localize(data, 'hindi', ('name',))
        self.assertEqual(data['name'], 'Aadhaar card')  # shown in English, as the translator left it

    def test_a_new_translator_gets_another_go_at_kept_text(self):
        self.fake.keep = {'Aadhaar card'}
        translation.run_backlog(seconds=60, langs=('hindi',))
        self.fake.keep = set()
        self.fake.calls.clear()
        with override_settings(TRANSLATOR_ENGINE='a-better-model'):
            translation.run_backlog(seconds=60, langs=('hindi',))
            self.assertEqual(self.fake.texts(), ['Aadhaar card'])  # only the kept one: real translations stay
            self.assertEqual(translation.translate(['Aadhaar card'], 'hindi')['Aadhaar card'], '[hindi] Aadhaar card')

    def test_long_details_go_with_fewer_beams_and_pages_with_the_best(self):
        translation.run_backlog(seconds=60, langs=('hindi',))
        beams = {t: c.get('beams') for c in self.fake.calls for t in c['texts']}
        self.assertEqual(beams['Widows aged 18 to 60.'], 2)
        self.assertIsNone(beams['Widow Pension'])  # names and summaries: the service's best setting
        self.fake.calls.clear()
        translation.translate(['Monthly help for old people.'], 'marathi')
        self.assertNotIn('beams', self.fake.calls[0])

    def test_worker_window_is_logged_and_pauses_the_scheduled_job(self):
        from .jobs import due_jobs
        from .management.commands.translate_worker import work_once
        run = work_once(seconds=30, langs=('hindi',))
        self.assertEqual((run.job, run.trigger, run.status), ('translate', 'worker', 'ok'))
        self.assertGreater(run.stats['translated'], 0)
        self.assertNotIn('translate', due_jobs())

    def test_catch_up_waits_when_the_service_is_off(self):
        self.fake.down = True
        self.assertIn('not running', translation.run_backlog(seconds=5)['note'])

    @override_settings(PUSH_ENABLED=True, EXPO_ACCESS_TOKEN='')
    def test_push_goes_out_in_the_recipients_language(self):
        CitizenProfile.objects.create(user=self.citizen, language='marathi')
        DeviceToken.objects.create(user=self.citizen, token='ExponentPushToken[tr]', platform='android')
        with mock.patch('core.notifications.quiet_until', return_value=None):
            notifications.notify(self.citizen, 'Complaint update', 'Work has started', 'complaint_update')
        self.assertEqual([(p['title'], p['body']) for p in self.fake.pushes],
                         [('[marathi] Complaint update', '[marathi] Work has started')])
        note = Notification.objects.get(recipient=self.citizen)
        self.assertEqual(note.title, 'Complaint update')  # stored in English; the app asks for it translated
