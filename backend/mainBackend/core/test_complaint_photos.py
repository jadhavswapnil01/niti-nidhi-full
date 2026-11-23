"""Complaint photos and addressing a complaint by its ticket number."""
import io
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from .models import Complaint, Location, User

MEDIA = tempfile.mkdtemp()


def photo(name='p.jpg', size=(2400, 1800), fmt='JPEG', exif=True):
    img = Image.new('RGB', size, (120, 160, 90))
    buf = io.BytesIO()
    kwargs = {}
    if exif:
        e = Image.Exif()
        e[0x010F] = 'PhoneMaker'  # camera make; GPS would live in the same block
        kwargs['exif'] = e.tobytes()
    img.save(buf, fmt, **kwargs)
    return SimpleUploadedFile(name, buf.getvalue(), content_type=f'image/{fmt.lower()}')


@override_settings(MEDIA_ROOT=MEDIA, PUSH_ENABLED=False)
class ComplaintPhotoTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(MEDIA, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.loc = Location.objects.create(name='Paud', latitude=18.5, longitude=73.6, type='village')
        self.asha = User.objects.create_user('asha_p', password='Pass@12345', role='citizen', phone_number='+919000000301')
        self.ravi = User.objects.create_user('ravi_p', password='Pass@12345', role='citizen', phone_number='+919000000302')
        self.api = APIClient()
        self.api.force_authenticate(self.asha)
        r = self.api.post('/api/complaints/', {'title': 'Broken road', 'description': 'Large potholes near the school gate',
                                               'category': 'roads', 'location': str(self.loc.id), 'citizen_name': 'Asha',
                                               'citizen_phone': '+919000000301'}, format='json')
        self.ticket = r.json()['complaint_id']

    def test_ticket_number_works_like_the_id(self):
        r = self.api.get(f'/api/complaints/{self.ticket}/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['ticket_number'], self.ticket)
        self.assertEqual(self.api.get('/api/complaints/GP-1999-999/').status_code, 404)

    def test_photo_is_resized_and_stripped(self):
        r = self.api.post(f'/api/complaints/{self.ticket}/photos/', {'file': photo()}, format='multipart')
        self.assertEqual(r.status_code, 201, r.content)
        att = Complaint.objects.get(ticket_number=self.ticket).attachments.get()
        with Image.open(att.file.path) as img:
            self.assertEqual(max(img.size), 1600)
            self.assertEqual(img.format, 'JPEG')
            self.assertEqual(len(img.getexif()), 0)

    def test_rejects_non_images_and_limits_count(self):
        fake = SimpleUploadedFile('x.jpg', b'not really a jpeg', content_type='image/jpeg')
        self.assertEqual(self.api.post(f'/api/complaints/{self.ticket}/photos/', {'file': fake}, format='multipart').status_code, 400)
        for _ in range(3):
            self.api.post(f'/api/complaints/{self.ticket}/photos/', {'file': photo(size=(200, 200), exif=False)}, format='multipart')
        r = self.api.post(f'/api/complaints/{self.ticket}/photos/', {'file': photo(size=(200, 200))}, format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertIn('at most 3', r.json()['error'])

    def test_png_with_transparency(self):
        r = self.api.post(f'/api/complaints/{self.ticket}/photos/', {'file': SimpleUploadedFile('s.png', self._png(), 'image/png')},
                          format='multipart')
        self.assertEqual(r.status_code, 201, r.content)

    def test_retried_photo_is_not_attached_twice(self):
        # the connection dropped after the server saved it: the phone sends the same photo again with the same key
        first = self.api.post(f'/api/complaints/{self.ticket}/photos/', {'file': photo()}, format='multipart',
                              HTTP_X_IDEMPOTENCY_KEY='GP-photo-1')
        again = self.api.post(f'/api/complaints/{self.ticket}/photos/', {'file': photo()}, format='multipart',
                              HTTP_X_IDEMPOTENCY_KEY='GP-photo-1')
        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(again.status_code, 201, again.content)
        self.assertEqual(again.json(), first.json())
        self.assertEqual(Complaint.objects.get(ticket_number=self.ticket).attachments.count(), 1)
        other = self.api.post(f'/api/complaints/{self.ticket}/photos/', {'file': photo()}, format='multipart',
                              HTTP_X_IDEMPOTENCY_KEY='GP-photo-2')
        self.assertEqual(other.status_code, 201)
        self.assertEqual(Complaint.objects.get(ticket_number=self.ticket).attachments.count(), 2)

    def test_other_citizens_cannot_attach(self):
        self.api.force_authenticate(self.ravi)
        r = self.api.post(f'/api/complaints/{self.ticket}/photos/', {'file': photo()}, format='multipart')
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.api.post('/api/complaint-attachments/', {}).status_code, 405)  # old endpoint is read-only

    @staticmethod
    def _png():
        buf = io.BytesIO()
        Image.new('RGBA', (300, 300), (0, 0, 0, 0)).save(buf, 'PNG')
        return buf.getvalue()


class WebUploadHeaderTests(TestCase):
    def test_browser_may_send_the_retry_key(self):
        # the app's web build sends X-Idempotency-Key with uploads; the browser asks first (CORS preflight)
        r = self.client.options('/api/complaints/', HTTP_ORIGIN='http://localhost:8082',
                                HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST',
                                HTTP_ACCESS_CONTROL_REQUEST_HEADERS='authorization, x-idempotency-key, x-app-language')
        allowed = r.get('Access-Control-Allow-Headers', '').lower()
        self.assertIn('x-idempotency-key', allowed)
