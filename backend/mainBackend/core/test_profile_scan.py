"""Profile filling from a certificate photo: suggestions only, Aadhaar refused, ID numbers scrubbed, nothing stored."""
import io
import json
import os
import tempfile
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from .models import CitizenProfile, Location, User

MEDIA = tempfile.mkdtemp()


def jpeg():
    buf = io.BytesIO()
    Image.new('RGB', (800, 600), 'white').save(buf, 'JPEG')
    return SimpleUploadedFile('doc.jpg', buf.getvalue(), content_type='image/jpeg')


def gemini_says(payload, status=200):
    reply = mock.Mock(status_code=status)
    reply.json.return_value = {'candidates': [{'content': {'parts': [{'text': json.dumps(payload)}]}}]}
    return mock.patch('core.profile_scan.requests.post', return_value=reply)


@override_settings(GEMINI_API_KEY='test-key', MEDIA_ROOT=MEDIA)
class ProfileScanTests(TestCase):
    def setUp(self):
        self.paud = Location.objects.create(name='Paud', latitude=18.5, longitude=73.6, type='village')
        self.user = User.objects.create_user('sita', password='Pass@12345', role='citizen', phone_number='+919000000501')
        CitizenProfile.objects.create(user=self.user, annual_income=50000)
        self.api = APIClient()
        self.api.force_authenticate(self.user)

    def scan(self, upload=None):
        return self.api.post('/api/profile/scan/', {'file': upload or jpeg()}, format='multipart')

    def test_income_certificate_gives_suggestions_but_changes_nothing(self):
        with gemini_says({'document_type': 'income_certificate', 'holder_name': 'Sita Pawar', 'annual_income_rupees': 145000,
                          'caste_category': 'VJ-NT', 'village': 'paud'}) as post:
            r = self.scan()
        self.assertEqual(r.status_code, 200, r.content)
        got = {s['field']: s['value'] for s in r.json()['suggestions']}
        self.assertEqual(got, {'annual_income': 145000, 'category': 'vjnt', 'village': str(self.paud.id)})
        self.assertEqual(CitizenProfile.objects.get(user=self.user).annual_income, 50000)  # the citizen decides
        body = post.call_args.kwargs['json']
        self.assertEqual(body['contents'][0]['parts'][0]['inline_data']['mime_type'], 'image/jpeg')
        self.assertEqual(os.listdir(MEDIA), [])  # the photo is never written anywhere

    def test_aadhaar_is_refused(self):
        with gemini_says({'document_type': 'aadhaar', 'holder_name': 'Sita Pawar'}):
            r = self.scan()
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['code'], 'aadhaar')
        self.assertNotIn('Sita', str(r.json()))

    def test_aadhaar_like_numbers_are_scrubbed(self):
        with gemini_says({'document_type': 'ration_card', 'holder_name': 'Sita 2345 6789 0123 Pawar', 'ration_card_type': 'Yellow (BPL)'}):
            r = self.scan()
        self.assertNotIn('2345', r.json()['holder_name'])
        self.assertIn({'field': 'bpl', 'value': True, 'display': 'Yellow (BPL)'}, r.json()['suggestions'])

    def test_land_record_suggests_farmer(self):
        with gemini_says({'document_type': 'land_record_7_12', 'land_area_hectares': 1.2, 'village': 'Paud'}):
            fields = [s['field'] for s in self.scan().json()['suggestions']]
        self.assertEqual(fields, ['occupation', 'residence', 'village'])

    def test_bad_files_and_outages(self):
        self.assertEqual(self.scan(SimpleUploadedFile('x.jpg', b'nope', content_type='image/jpeg')).json()['code'], 'not_image')
        with gemini_says({}, status=503):
            self.assertEqual(self.scan().status_code, 503)
        with override_settings(GEMINI_API_KEY=''):
            self.assertEqual(self.scan().json()['code'], 'unavailable')
