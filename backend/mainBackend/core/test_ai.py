"""Complaint triage: suggestions, automatic raise for dangers, repeat reports, 'me too' and the training loop.

Tests run with ML_FAKE_EMBEDDINGS (hashed character n-grams), so nothing is downloaded; a small model is
trained on the seed set with those vectors in setUpClass.
"""
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .ml import triage
from .models import Complaint, ComplaintHistory, Location, Notification, User


def make_user(username, role, phone, panchayat=None):
    return User.objects.create_user(username=username, password='Pass@12345', role=role, phone_number=phone,
                                    email=f'{username}@x.in', panchayat=panchayat)


class SafetyRuleTests(TestCase):
    def test_dangers_in_any_language(self):
        for text in ['A live wire has fallen near the school', 'बस स्टैंड के पास बिजली का तार सड़क पर गिरा है',
                     'शेतातील उघडी कूपनलिका झाकलेली नाही', 'aag lagi hai gharo ke paas', 'Children have diarrhoea after drinking water']:
            self.assertTrue(triage.safety_reason(text), text)
        for text in ['Street light near the school is not working', 'Need a fire extinguisher at the school', 'pension nahi aayi']:
            self.assertEqual(triage.safety_reason(text), '', text)

    def test_safety_words_inside_other_devanagari_words_do_not_count(self):
        # दस्त (diarrhoea) is the start of दस्तावेज़ / दस्तऐवज (document); आग (fire) is the start of आगे (ahead)
        for text in ['आय प्रमाणपत्र के लिए कौन से दस्तावेज़ चाहिए', 'योजनेसाठी कोणते दस्तऐवज लागतात', 'दस्तखत कहाँ करना है',
                     'स्कूल के आगे की सड़क टूटी है', 'आगामी योजना']:
            self.assertEqual(triage.safety_reason(text), '', text)
        for text in ['बच्चों को दस्त हो रहे हैं', 'गाँव में आग लगी है', 'घर में आग।']:
            self.assertTrue(triage.safety_reason(text), text)

    def test_questions_about_certificates_and_insurance_are_not_emergencies(self):
        from core.assistant import question_danger
        for text in ['मृत्यु प्रमाणपत्र कैसे बनवाएं', 'मृत्यू दाखला कुठे मिळतो', 'accident insurance scheme',
                     'गर्भवती महिलाओं के लिए योजना', 'death certificate kaise milega', 'flood relief scheme for farmers']:
            self.assertEqual(question_danger(text), '', text)
        for text in ['my father had an accident, he is bleeding', 'गाँव में आग लगी है', 'बच्चों को दस्त और उल्टी हो रही है']:
            self.assertTrue(question_danger(text), text)

    def test_romanised_detection(self):
        self.assertTrue(triage.is_romanised_indic('nal me pani nahi aa raha'))
        self.assertFalse(triage.is_romanised_indic('The road has potholes'))
        self.assertFalse(triage.is_romanised_indic('नल में पानी नहीं'))


@override_settings(PUSH_ENABLED=False)
class TriageFlowTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._dir = tempfile.mkdtemp()
        cls._ov = override_settings(ML_TRIAGE_PATH=Path(cls._dir) / 'triage.joblib')
        cls._ov.enable()
        rows = triage.load_seed()
        triage.save(triage.train(rows), {'test': True})

    @classmethod
    def tearDownClass(cls):
        cls._ov.disable()
        triage._cache.clear()
        shutil.rmtree(cls._dir, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.loc = Location.objects.create(name='Paud', latitude=18.5, longitude=73.6, type='village')
        self.gp = make_user('gpa', 'gram_panchayat_admin', '+919000000101', self.loc)
        self.asha = make_user('ashaa', 'citizen', '+919000000102', self.loc)
        self.ravi = make_user('ravia', 'citizen', '+919000000103', self.loc)
        self.meena = make_user('meenaa', 'citizen', '+919000000104', self.loc)
        self.api = APIClient()

    def file(self, user, title, description, category='water_supply', priority='low'):
        self.api.force_authenticate(user)
        r = self.api.post('/api/complaints/', {'title': title, 'description': description, 'category': category,
                                               'priority': priority, 'location': str(self.loc.id), 'citizen_name': user.username,
                                               'citizen_phone': user.phone_number, 'is_urban': False}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(set(r.json()), {'complaint_id'})  # contract used by the app and the IVR is unchanged
        return Complaint.objects.get(ticket_number=r.json()['complaint_id'])

    def test_danger_raises_priority_with_a_reason(self):
        c = self.file(self.asha, 'Wire on road', 'A live electric wire has fallen on the road near the bus stand',
                      category='electricity', priority='low')
        self.assertEqual(c.priority, 'critical')
        self.assertIn('electrocution', c.ai_reason)
        h = ComplaintHistory.objects.get(complaint=c)
        self.assertIn('raised from low to critical', h.comments)
        self.assertLessEqual((c.due_at - c.created_at).total_seconds(), 24 * 3600 + 60)

    def test_suggestions_are_stored_and_offered_while_typing(self):
        c = self.file(self.asha, 'No water', 'Tap water has not come for four days in our lane', category='roads')
        self.assertEqual(c.ai_category, 'water_supply')  # kept as a suggestion, the citizen's choice is not overwritten
        self.assertEqual(c.category, 'roads')
        self.api.force_authenticate(self.ravi)
        r = self.api.post('/api/complaints/suggest/', {'title': 'No water', 'description': 'Tap water has not come for four days in our lane'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['suggestion']['category'], 'water_supply')
        self.assertEqual(r.json()['similar'][0]['ticket_number'], c.ticket_number)  # "already reported nearby"

    def test_repeat_reports_link_and_raise_priority(self):
        first = self.file(self.asha, 'Hand pump broken', 'The hand pump in ward 3 is broken and the whole ward has no drinking water')
        second = self.file(self.ravi, 'Hand pump broken', 'Hand pump in ward 3 is broken and whole ward has no drinking water')
        self.assertEqual(second.duplicate_of, first)
        third = self.file(self.meena, 'Ward 3 hand pump', 'the hand pump in ward 3 is broken, the ward has no drinking water')
        self.assertEqual(third.duplicate_of, first)
        first.refresh_from_db()
        self.assertEqual(first.priority, 'high')  # three citizens reported it
        self.api.force_authenticate(self.gp)
        row = self.api.get(f'/api/complaints/{first.id}/').json()
        self.assertEqual(row['reports_count'], 3)
        # resolving the original closes the repeats and tells those citizens
        self.api.post(f'/api/complaints/{first.id}/resolve/', {'resolution_notes': 'Pump repaired'}, format='json')
        second.refresh_from_db()
        self.assertEqual(second.status, 'resolved')
        self.assertIn(first.ticket_number, second.resolution_notes)
        self.assertTrue(Notification.objects.filter(recipient=self.ravi, title='Complaint resolved').exists())

    def test_me_too_support(self):
        c = self.file(self.asha, 'Garbage', 'Garbage has not been collected in our street for a week', category='sanitation')
        self.api.force_authenticate(self.ravi)
        r = self.api.post(f'/api/complaints/{c.id}/support/')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['reports'], 2)
        self.assertTrue(self.api.post(f'/api/complaints/{c.id}/support/').json()['already_supported'])
        self.api.force_authenticate(self.asha)
        self.assertEqual(self.api.post(f'/api/complaints/{c.id}/support/').status_code, 400)  # own complaint
        self.api.force_authenticate(self.gp)
        self.api.post(f'/api/complaints/{c.id}/resolve/', {'resolution_notes': 'Collected'}, format='json')
        self.assertTrue(Notification.objects.filter(recipient=self.ravi, title='Problem resolved').exists())

    def test_official_correction_becomes_training_data(self):
        c = self.file(self.asha, 'Wall', 'Someone built a wall on the panchayat road', category='roads')
        self.api.force_authenticate(self.gp)
        self.api.patch(f'/api/complaints/{c.id}/', {'category': 'land_disputes'}, format='json')
        c.refresh_from_db()
        self.assertTrue(c.category_confirmed)
        from .management.commands.train_triage import training_rows
        rows, seed_n = training_rows()
        self.assertEqual(len(rows), seed_n + 1)
        self.assertEqual(rows[-1]['category'], 'land_disputes')

    def test_weekly_learning_job_retrains_only_when_there_is_something_new(self):
        from .jobs import job_learning
        c = self.file(self.asha, 'Wall', 'Someone built a wall on the panchayat road', category='roads')
        ComplaintVectorModel = c.vector.__class__
        ComplaintVectorModel.objects.filter(complaint=c).delete()
        stats = job_learning()
        self.assertEqual(stats['vectors_added'], 1)  # missing vector filled in
        self.assertFalse(stats['retrained'])  # no official has confirmed a category yet
        Complaint.objects.filter(pk=c.pk).update(category_confirmed=True)
        self.assertTrue(job_learning()['retrained'])
        self.assertEqual(triage.model_info()['confirmed_complaints'], 1)
        self.assertFalse(job_learning()['retrained'])  # nothing new since

    def test_triage_failure_never_blocks_filing(self):
        with mock.patch('core.complaint_ai.triage.dense_features', side_effect=RuntimeError('model missing')):
            c = self.file(self.asha, 'Road', 'Big potholes on the road', category='roads', priority='medium')
        self.assertEqual((c.category, c.priority, c.ai_category), ('roads', 'medium', ''))
