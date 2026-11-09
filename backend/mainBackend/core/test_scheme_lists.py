"""Scheme lists in the app: short benefit text, ranking by the person's work, compact cards and area counts."""
from django.test import TestCase
from rest_framework.test import APIClient

from .models import CitizenProfile, Scheme
from .scheme_matching import benefit_summary, rank_schemes
from .tests import make_user


class BenefitSummaryTests(TestCase):
    def test_drops_boilerplate_and_fixes_glued_words(self):
        text = 'Benefits of the scheme: 1) Back ended subsidy for farmersTo supplement income2) Better prices'
        self.assertEqual(benefit_summary(text), 'Back ended subsidy for farmers To supplement income 2) Better prices')

    def test_short_text_untouched_and_long_text_cut(self):
        self.assertEqual(benefit_summary('Rs 6,000 a year.'), 'Rs 6,000 a year.')
        self.assertEqual(benefit_summary('Benefits: Rs 1,500 a month'), 'Rs 1,500 a month')
        self.assertEqual(benefit_summary('Benefits include free seeds'), 'Benefits include free seeds')  # a sentence, not a label
        cut = benefit_summary('word ' * 100, limit=40)
        self.assertTrue(cut.endswith('...'))
        self.assertLessEqual(len(cut), 43)
        self.assertEqual(benefit_summary(None), '')


class RankingTests(TestCase):
    def setUp(self):
        for name, dept in [('Women Scientist Fellowship', 'Science'), ('General Welfare', 'General'),
                           ('Crop Insurance', 'Agriculture')]:
            Scheme.objects.create(name=name, description='d', eligibility='e', benefits='b', department=dept, criteria={})

    def test_farmer_sees_farming_first_and_specialist_areas_last(self):
        _, rows = rank_schemes({'occupation': 'farmer'}, Scheme.objects.all())
        self.assertEqual([r['name'] for r in rows], ['Crop Insurance', 'General Welfare', 'Women Scientist Fellowship'])
        self.assertNotIn('_fit', rows[0])

    def test_without_occupation_order_is_by_name(self):
        _, rows = rank_schemes({}, Scheme.objects.all())
        self.assertEqual([r['name'] for r in rows], ['Crop Insurance', 'General Welfare', 'Women Scientist Fellowship'])
        _, rows = rank_schemes({'occupation': 'student'}, Scheme.objects.all())
        self.assertEqual(rows[0]['name'], 'Women Scientist Fellowship')  # science fits a student


class SchemeCardTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.citizen = make_user('card1', 'citizen', '+919000000071')
        Scheme.objects.create(name='Widow Pension', description='d', eligibility='e', benefits='Benefits: Rs 1,500 a month',
                              department='Women', criteria={'gender': 'female'})
        Scheme.objects.create(name='Kisan Help', description='d', eligibility='e', benefits='b', department='Agriculture',
                              criteria={})
        Scheme.objects.create(name='Goa Only', description='d', eligibility='e', benefits='b', department='Business',
                              criteria={}, state='Goa')

    def test_card_view_is_compact_and_shows_fit_for_profile(self):
        CitizenProfile.objects.create(user=self.citizen, gender='male', occupation='farmer')
        self.api.force_authenticate(self.citizen)
        rows = self.api.get('/api/schemes/?view=card&region=Maharashtra&ordering=name').json()['results']
        self.assertEqual([r['name'] for r in rows], ['Kisan Help', 'Widow Pension'])
        self.assertNotIn('required_documents', rows[0])
        self.assertNotIn('eligibility', rows[0])
        status = {r['name']: r['status'] for r in rows}
        self.assertEqual(status['Widow Pension'], 'not_eligible')
        self.assertEqual(rows[1]['benefits'], 'Rs 1,500 a month')

    def test_card_view_without_profile_has_no_status(self):
        self.api.force_authenticate(self.citizen)
        rows = self.api.get('/api/schemes/?view=card&region=Maharashtra').json()['results']
        self.assertTrue(rows)
        self.assertTrue(all(r['status'] is None for r in rows))

    def test_for_me_counts_outright_matches_separately(self):
        # no income in the profile, so an income rule can only be a "maybe"
        Scheme.objects.create(name='Low Income Aid', description='d', eligibility='e', benefits='b', department='General',
                              criteria={'max_income': 100000})
        CitizenProfile.objects.create(user=self.citizen, gender='female', occupation='farmer')
        self.api.force_authenticate(self.citizen)
        data = self.api.get('/api/schemes/for-me/?limit=1').json()
        self.assertEqual((data['count'], data['eligible_count'], len(data['results'])), (3, 2, 1))

    def test_department_counts_for_region(self):
        self.api.force_authenticate(self.citizen)
        counts = {r['department']: r['count'] for r in self.api.get('/api/schemes/departments/').json()}
        self.assertEqual(counts, {'Women': 1, 'Agriculture': 1})  # the Goa scheme is not counted for Maharashtra
