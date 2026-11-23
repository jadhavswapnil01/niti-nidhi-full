"""Photos and resumes citizens send are private: they are reached through signed links that expire, which work in
the dashboard's image tags, new tabs and the app, and show inline (images and PDFs) where they belong."""
import shutil
import tempfile
from datetime import timedelta
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from . import files
from .models import Complaint, JobApplication, JobVacancy, Location, User
from .test_complaint_photos import photo

MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=MEDIA, PUSH_ENABLED=False)
class SignedFileTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(MEDIA, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.loc = Location.objects.create(name='Paud', latitude=18.5, longitude=73.6, type='village')
        self.asha = User.objects.create_user('asha_f', password='Pass@12345', role='citizen', phone_number='+919000000701')
        self.gp = User.objects.create_user('gp_f', password='Pass@12345', role='gram_panchayat_admin',
                                           phone_number='+919000000702', panchayat=self.loc)
        self.api = APIClient()
        self.api.force_authenticate(self.asha)
        r = self.api.post('/api/complaints/', {'title': 'Broken road', 'description': 'Large potholes near the school gate',
                                               'category': 'roads', 'location': str(self.loc.id), 'citizen_name': 'Asha',
                                               'citizen_phone': '+919000000701'}, format='json')
        self.ticket = r.json()['complaint_id']
        self.api.post(f'/api/complaints/{self.ticket}/photos/', {'file': photo()}, format='multipart')

    def photo_link(self, who):
        self.api.force_authenticate(who)
        return self.api.get(f'/api/complaints/{self.ticket}/').json()['attachments'][0]['file']

    def test_office_sees_the_photo_through_a_signed_link_without_logging_in_again(self):
        link = self.photo_link(self.gp)
        self.assertIn('/api/files/', link)
        self.assertNotIn('/media/', link)
        reply = APIClient().get(link)  # an <img> tag sends no login header
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply['Content-Type'], 'image/jpeg')
        self.assertTrue(reply['Content-Disposition'].startswith('inline'))
        self.assertEqual(reply['X-Frame-Options'], 'SAMEORIGIN')  # a PDF can open in the dashboard's viewer
        self.assertTrue(b''.join(reply.streaming_content))  # read to the end, which also closes the file

    def test_tampered_or_expired_links_do_not_work(self):
        link = self.photo_link(self.gp)
        self.assertEqual(APIClient().get(link[:-4] + 'abc/').status_code, 404)
        with mock.patch.object(files, 'LINK_HOURS', -1):  # as if its hours had run out
            self.assertEqual(APIClient().get(link).status_code, 404)

    def test_a_link_cannot_be_made_to_reach_other_files(self):
        token = files.sign('../../manage.py')
        self.assertEqual(APIClient().get(f'/api/files/{token}/').status_code, 404)

    def test_resume_gets_a_random_name_and_a_signed_link(self):
        job = JobVacancy.objects.create(title='Clerk', department='GP', location=self.loc, location_text='Paud',
                                        salary_range='Rs 8000', eligibility='12th', description='d',
                                        deadline=timezone.now() + timedelta(days=5), total_positions=1, posted_by=self.gp)
        self.api.force_authenticate(self.asha)
        r = self.api.post(f'/api/job-vacancies/{job.id}/apply/', {
            'cover_letter': 'Please consider me',
            'resume': SimpleUploadedFile('Asha Patil resume.pdf', b'%PDF-1.4 resume', content_type='application/pdf')},
            format='multipart')
        self.assertEqual(r.status_code, 201, r.content)
        app = JobApplication.objects.get(applicant=self.asha)
        self.assertNotIn('Asha', app.resume.name)  # nobody can guess the address from a name
        self.assertTrue(app.resume.name.endswith('.pdf'))
        self.api.force_authenticate(self.gp)
        row = self.api.get('/api/job-applications/').json()['results'][0]
        link = row['resume']
        self.assertEqual(row['resume_type'], 'application/pdf')  # the link has no file ending; the dashboard needs this
        reply = APIClient().get(link)
        self.assertEqual((reply.status_code, reply['Content-Type']), (200, 'application/pdf'))
        self.assertEqual(b''.join(reply.streaming_content), b'%PDF-1.4 resume')
