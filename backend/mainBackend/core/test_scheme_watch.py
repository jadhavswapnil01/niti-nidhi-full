"""Scheme Watch: RSS feeds from official sources / news become leads that officials review."""
from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from . import scheme_sync
from .jobs import job_scheme_sync
from .models import Notification, Scheme, SchemeFeed, SchemeLead, User

RSS = '''<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Test</title>
<item><title>Cabinet approves PM Vishwakarma scheme for artisans</title>
  <link>https://pib.gov.in/PressReleasePage.aspx?PRID=1</link>
  <description>&lt;p&gt;Financial assistance and skill training for traditional artisans.&lt;/p&gt;</description>
  <pubDate>Sun, 08 Nov 2026 10:00:00 +0530</pubDate></item>
<item><title>मुख्यमंत्री लाडकी बहीण योजना: नवीन लाभार्थ्यांसाठी अर्ज सुरू</title>
  <link>https://mahasamvad.in/2001/</link><description>महिलांसाठी आर्थिक मदत</description></item>
<item><title>Diwali greetings from the President</title>
  <link>https://pib.gov.in/PressReleasePage.aspx?PRID=2</link><description>Festival wishes</description></item>
<item><title>Cabinet approves PM Vishwakarma Scheme for artisans!</title>
  <link>https://other-news.example/vishwakarma</link><description>Same story elsewhere</description></item>
</channel></rss>'''

ATOM = '''<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>A</title>
<entry><title>State launches new scholarship for girls</title><link href="https://example.gov.in/a"/>
<summary>Scholarship of Rs 5000</summary><updated>2026-11-07T10:00:00Z</updated></entry>
</feed>'''


def make_user(username, role, phone):
    return User.objects.create_user(username=username, password='Pass@12345', role=role, phone_number=phone,
                                    email=f'{username}@x.in')


def fake_get(robots_text='User-agent: *\nAllow: /\n', feed_body=RSS, robots_status=200):
    def _get(url, headers=None, timeout=None):
        if url.endswith('/robots.txt'):
            return mock.Mock(status_code=robots_status, text=robots_text)
        resp = mock.Mock(status_code=200, content=feed_body.encode('utf-8'))
        resp.raise_for_status.return_value = None
        return resp
    return _get


class ParsingAndScoringTests(TestCase):
    def test_rss_and_atom_parsed_with_html_stripped(self):
        items = scheme_sync.parse_feed(RSS.encode('utf-8'))
        self.assertEqual(len(items), 4)
        self.assertEqual(items[0]['summary'], 'Financial assistance and skill training for traditional artisans.')
        self.assertIsNotNone(items[0]['published'])
        atom = scheme_sync.parse_feed(ATOM.encode('utf-8'))
        self.assertEqual((atom[0]['title'], atom[0]['link']), ('State launches new scholarship for girls', 'https://example.gov.in/a'))

    def test_scoring_in_three_languages_and_ignores_greetings(self):
        self.assertGreaterEqual(scheme_sync.score_item('Cabinet approves new scheme', '')[0], 3)
        self.assertGreaterEqual(scheme_sync.score_item('मुख्यमंत्री लाडकी बहीण योजना', '')[0], 3)
        self.assertGreaterEqual(scheme_sync.score_item('नई छात्रवृत्ति की घोषणा', '')[0], 3)
        self.assertLess(scheme_sync.score_item('Diwali greetings from the President', 'Festival wishes')[0], 3)
        # an administrative "special campaign" is not a scheme, but a launched mission is worth a look
        self.assertLess(scheme_sync.score_item('मंत्रालय ने विशेष अभियान सफलतापूर्वक संपन्न किया', '')[0], 3)
        self.assertGreaterEqual(scheme_sync.score_item('PM launches National Mission on Natural Farming', '')[0], 3)


class RssSyncTests(TestCase):
    def setUp(self):
        scheme_sync._robots_cache.clear()
        SchemeFeed.objects.all().delete()
        self.feed = SchemeFeed.objects.create(name='PIB', kind='rss', url='https://pib.gov.in/rss', source_type='official')

    def test_only_scheme_items_become_leads_and_duplicates_are_skipped(self):
        with mock.patch('core.scheme_sync.requests.get', side_effect=fake_get()):
            stats = scheme_sync.sync_rss_feed(self.feed)
        self.assertEqual((stats['checked'], stats['leads']), (4, 2))  # greeting skipped, same story from 2nd outlet skipped
        titles = list(SchemeLead.objects.values_list('title', flat=True))
        self.assertTrue(any('Vishwakarma' in t for t in titles))
        self.assertTrue(any('योजना' in t for t in titles))
        with mock.patch('core.scheme_sync.requests.get', side_effect=fake_get()):
            self.assertEqual(scheme_sync.sync_rss_feed(self.feed)['leads'], 0)  # nothing twice
        self.assertFalse(Scheme.objects.filter(source='feed').exists())  # leads never become schemes on their own

    def test_robots_disallow_is_respected(self):
        with mock.patch('core.scheme_sync.requests.get', side_effect=fake_get(robots_text='User-agent: *\nDisallow: /\n')):
            stats = scheme_sync.sync_rss_feed(self.feed)
        self.assertIn('robots.txt', stats['note'])
        self.assertFalse(SchemeLead.objects.exists())

    def test_missing_robots_file_means_allowed(self):
        with mock.patch('core.scheme_sync.requests.get', side_effect=fake_get(robots_status=404)):
            self.assertEqual(scheme_sync.sync_rss_feed(self.feed)['leads'], 2)

    def test_a_web_page_instead_of_the_feed_is_tried_once_more(self):
        # PIB sometimes answers the feed address with a web page (status 200) for a moment
        page = '<!DOCTYPE html>\n<html>\n<head><title>Error</title></head>\n<body>busy & <b>try later</body></html>'
        bodies = [page, RSS]

        def get(url, headers=None, timeout=None):
            if url.endswith('/robots.txt'):
                return mock.Mock(status_code=200, text='User-agent: *\nAllow: /\n')
            resp = mock.Mock(status_code=200, content=bodies.pop(0).encode('utf-8'))
            resp.raise_for_status.return_value = None
            return resp
        with mock.patch('core.scheme_sync.requests.get', side_effect=get), mock.patch('core.scheme_sync.time.sleep'):
            self.assertEqual(scheme_sync.sync_rss_feed(self.feed)['leads'], 2)

    def test_a_feed_that_stays_a_web_page_says_so(self):
        page = '<!DOCTYPE html>\n<html><body>busy & <b>try later</body></html>'
        with mock.patch('core.scheme_sync.requests.get', side_effect=fake_get(feed_body=page)), \
                mock.patch('core.scheme_sync.time.sleep'):
            with self.assertRaises(scheme_sync.FeedError) as caught:
                scheme_sync.sync_rss_feed(self.feed)
        self.assertIn('web page instead of the feed', str(caught.exception))

    @override_settings(PUSH_ENABLED=False)
    def test_scheduler_job_alerts_district_admins_about_new_leads(self):
        zp = make_user('zw', 'zilla_parishad_admin', '+919000000201')
        with mock.patch('core.scheme_sync.requests.get', side_effect=fake_get()):
            stats = job_scheme_sync()
        self.assertEqual(stats['leads'], 2)
        self.assertTrue(Notification.objects.filter(recipient=zp, title__contains='possible new scheme').exists())


@override_settings(PUSH_ENABLED=False)
class LeadReviewTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        feed = SchemeFeed.objects.create(name='PIB', kind='rss', url='https://pib.gov.in/rss2', source_type='official')
        self.lead = SchemeLead.objects.create(feed=feed, title='Cabinet approves PM Vishwakarma scheme',
                                              summary='Support for artisans', link='https://pib.gov.in/x')
        self.zp = make_user('zr', 'zilla_parishad_admin', '+919000000211')
        self.gp = make_user('gr', 'gram_panchayat_admin', '+919000000212')
        self.cit = make_user('cr', 'citizen', '+919000000213')

    def test_permissions(self):
        self.api.force_authenticate(self.cit)
        self.assertEqual(self.api.get('/api/scheme-leads/').status_code, 403)
        self.api.force_authenticate(self.gp)
        self.assertEqual(self.api.get('/api/scheme-leads/').json()['count'], 1)
        self.assertEqual(self.api.post(f'/api/scheme-leads/{self.lead.id}/convert/', {}, format='json').status_code, 403)

    def test_convert_creates_verified_scheme_waiting_for_announcement(self):
        self.api.force_authenticate(self.zp)
        r = self.api.post(f'/api/scheme-leads/{self.lead.id}/convert/', {
            'eligibility': 'Traditional artisans aged 18 years and above', 'benefits': 'Rs 15,000 toolkit support',
            'department': 'Business', 'document_names': ['Aadhaar', 'Bank passbook']}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        s = Scheme.objects.get(pk=r.json()['scheme']['id'])
        self.assertEqual((s.name, s.source, s.verified, s.source_url), (self.lead.title, 'feed', True, 'https://pib.gov.in/x'))
        self.assertIsNone(s.announced_at)  # the scheduler alerts matching citizens on its next run
        self.assertEqual(s.criteria.get('min_age'), 18)
        self.lead.refresh_from_db()
        self.assertEqual((self.lead.status, self.lead.scheme_id), ('converted', s.id))
        self.assertEqual(self.api.post(f'/api/scheme-leads/{self.lead.id}/convert/', {}, format='json').status_code, 400)

    def test_convert_requires_real_scheme_details(self):
        self.api.force_authenticate(self.zp)
        r = self.api.post(f'/api/scheme-leads/{self.lead.id}/convert/', {}, format='json')
        self.assertEqual(r.status_code, 400)  # eligibility and benefits must be written by the official

    def test_dismiss(self):
        self.api.force_authenticate(self.gp)
        r = self.api.post(f'/api/scheme-leads/{self.lead.id}/dismiss/')
        self.assertEqual(r.json()['status'], 'dismissed')
