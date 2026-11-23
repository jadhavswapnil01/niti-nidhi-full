"""Job vacancies, applications and news: privacy, notifications and village-level targeting."""
import shutil
import tempfile
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import JobApplication, JobVacancy, Location, NewsItem, Notification, User


def make_user(username, role, phone, panchayat=None):
    return User.objects.create_user(username=username, password='Pass@12345', role=role, phone_number=phone,
                                    email=f'{username}@x.in', first_name=username.title(), panchayat=panchayat)


@override_settings(PUSH_ENABLED=False)
class JobTests(TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        self._ov = override_settings(MEDIA_ROOT=self._tmp)
        self._ov.enable()
        self.loc = Location.objects.create(name='Paud', latitude=18.5, longitude=73.6, type='village', taluka='Mulshi')
        self.gp = make_user('gpj', 'gram_panchayat_admin', '+919000000081', self.loc)
        self.asha = make_user('asha', 'citizen', '+919000000082', self.loc)
        self.ravi = make_user('ravi', 'citizen', '+919000000083', self.loc)
        self.job = JobVacancy.objects.create(title='Anganwadi helper', department='WCD', location=self.loc, location_text='Paud',
                                             salary_range='Rs 8000', eligibility='10th pass', description='d',
                                             deadline=timezone.now() + timedelta(days=10), total_positions=1, posted_by=self.gp)
        self.api = APIClient()

    def tearDown(self):
        self._ov.disable()
        shutil.rmtree(self._tmp, ignore_errors=True)

    def apply(self, user, **extra):
        self.api.force_authenticate(user)
        return self.api.post(f'/api/job-vacancies/{self.job.id}/apply/', {'cover_letter': 'I can do this', **extra}, format='multipart')

    def test_apply_keeps_resume_and_tells_the_office(self):
        r = self.apply(self.asha, resume=SimpleUploadedFile('cv.pdf', b'%PDF-1.4 test', content_type='application/pdf'))
        self.assertEqual(r.status_code, 201, r.content)
        app = JobApplication.objects.get(applicant=self.asha)
        self.assertTrue(app.resume.name.endswith('.pdf'))
        self.assertEqual(app.applicant_name, 'Asha')  # filled from the account
        self.assertTrue(Notification.objects.filter(recipient=self.gp, title__startswith='New application').exists())
        self.assertEqual(self.apply(self.asha).status_code, 400)  # only once

    def test_retried_application_gets_the_same_answer(self):
        # the reply was lost on a weak connection: the app sends the same application again with the same key
        self.api.force_authenticate(self.asha)
        url = f'/api/job-vacancies/{self.job.id}/apply/'
        first = self.api.post(url, {'cover_letter': 'I can do this'}, format='multipart', HTTP_X_IDEMPOTENCY_KEY='app-k1')
        again = self.api.post(url, {'cover_letter': 'I can do this'}, format='multipart', HTTP_X_IDEMPOTENCY_KEY='app-k1')
        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(again.status_code, 201, again.content)
        self.assertEqual(again.json()['id'], first.json()['id'])
        self.assertEqual(JobApplication.objects.filter(applicant=self.asha).count(), 1)
        # a different key is a new attempt: still only one application per vacancy
        self.assertEqual(self.api.post(url, {'cover_letter': 'x'}, format='multipart', HTTP_X_IDEMPOTENCY_KEY='app-k2').status_code, 400)

    def test_another_citizen_cannot_reuse_a_key(self):
        self.api.force_authenticate(self.asha)
        url = f'/api/job-vacancies/{self.job.id}/apply/'
        self.api.post(url, {'cover_letter': 'mine'}, format='multipart', HTTP_X_IDEMPOTENCY_KEY='shared-key')
        self.api.force_authenticate(self.ravi)
        r = self.api.post(url, {'cover_letter': 'his'}, format='multipart', HTTP_X_IDEMPOTENCY_KEY='shared-key')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(JobApplication.objects.filter(applicant=self.ravi).count(), 1)

    def test_citizen_without_an_email_can_apply(self):
        no_mail = User.objects.create_user(username='kamla', password='Pass@12345', role='citizen',
                                           phone_number='+919000000089', panchayat=self.loc)
        r = self.apply(no_mail)
        self.assertEqual(r.status_code, 201, r.content)

    def test_resume_is_checked_by_its_content(self):
        r = self.apply(self.asha, resume=SimpleUploadedFile('cv.pdf', b'MZ\x90\x00 an exe renamed', content_type='application/pdf'))
        self.assertEqual(r.status_code, 400)
        r = self.apply(self.asha, resume=SimpleUploadedFile('cv.docx', b'PK\x03\x04 word file', content_type='application/vnd.openxmlformats'))
        self.assertEqual(r.status_code, 201, r.content)

    def test_resume_photo_is_made_smaller_and_stripped(self):
        from .test_complaint_photos import photo
        r = self.apply(self.asha, resume=photo('cv.jpg', size=(3000, 2000)))
        self.assertEqual(r.status_code, 201, r.content)
        app = JobApplication.objects.get(applicant=self.asha)
        self.assertTrue(app.resume.name.endswith('.jpg'))
        from PIL import Image
        with Image.open(app.resume.path) as img:
            self.assertEqual(max(img.size), 1600)
            self.assertEqual(len(img.getexif()), 0)

    def test_bad_resume_and_closed_vacancy_are_refused(self):
        r = self.apply(self.asha, resume=SimpleUploadedFile('cv.exe', b'MZ', content_type='application/octet-stream'))
        self.assertEqual(r.status_code, 400)
        self.job.deadline = timezone.now() - timedelta(days=1)
        self.job.save()
        self.assertEqual(self.apply(self.ravi).status_code, 400)

    def test_citizens_never_see_other_applicants(self):
        self.apply(self.asha)
        self.api.force_authenticate(self.ravi)
        row = self.api.get('/api/job-vacancies/').json()['results'][0]
        self.assertNotIn('applications', row)
        self.assertEqual(row['applied_count'], 1)
        self.assertIsNone(row['my_application'])
        self.assertNotIn('+919000000082', str(row))
        self.api.force_authenticate(self.asha)
        self.assertEqual(self.api.get('/api/job-vacancies/').json()['results'][0]['my_application']['status'], 'submitted')
        self.assertEqual(self.api.get('/api/job-applications/').json()['count'], 1)  # only her own

    def test_cannot_apply_in_someone_elses_name(self):
        self.api.force_authenticate(self.ravi)
        r = self.api.post('/api/job-applications/', {'vacancy': str(self.job.id), 'applicant': str(self.asha.id),
                                                     'applicant_name': 'x', 'applicant_phone': '1', 'applicant_email': 'a@b.in'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(JobApplication.objects.get().applicant, self.ravi)

    def test_decision_reaches_the_applicant_and_fills_the_post(self):
        self.apply(self.asha)
        app = JobApplication.objects.get()
        self.api.force_authenticate(self.gp)
        r = self.api.patch(f'/api/job-applications/{app.id}/', {'status': 'selected'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        app.refresh_from_db()
        self.job.refresh_from_db()
        self.assertEqual(app.reviewed_by, self.gp)
        self.assertEqual((self.job.filled_positions, self.job.status), (1, 'filled'))
        note = Notification.objects.get(recipient=self.asha)
        self.assertIn('selected', note.message)
        self.assertEqual(note.related_content_type.model, 'jobapplication')
        # the applicant still sees the (now filled) vacancy with her result
        self.api.force_authenticate(self.asha)
        self.assertEqual(self.api.get('/api/job-vacancies/').json()['results'][0]['my_application']['status'], 'selected')


@override_settings(PUSH_ENABLED=False)
class VillageNewsTests(TestCase):
    def setUp(self):
        self.paud = Location.objects.create(name='Paud', latitude=18.5, longitude=73.6, type='village')
        self.pirangut = Location.objects.create(name='Pirangut', latitude=18.5, longitude=73.7, type='village')
        self.gp = make_user('gpn', 'gram_panchayat_admin', '+919000000091', self.paud)
        self.zp = make_user('zpn', 'zilla_parishad_admin', '+919000000092')
        self.local = make_user('localc', 'citizen', '+919000000093', self.paud)
        self.other = make_user('otherc', 'citizen', '+919000000094', self.pirangut)
        self.api = APIClient()

    def test_gram_panchayat_notice_stays_in_its_village(self):
        self.api.force_authenticate(self.gp)
        r = self.api.post('/api/news/', {'title': 'Gram Sabha on Friday', 'content': '11 am at the panchayat office',
                                         'category': 'event', 'priority': 'important', 'target_audience': 'all'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        item = NewsItem.objects.get()
        self.assertEqual((item.location, item.publishing_authority), (self.paud, 'Paud Gram Panchayat'))
        self.assertTrue(Notification.objects.filter(recipient=self.local).exists())
        self.assertFalse(Notification.objects.filter(recipient=self.other).exists())
        self.api.force_authenticate(self.other)
        self.assertEqual(self.api.get('/api/news/').json()['count'], 0)
        self.api.force_authenticate(self.local)
        self.assertEqual(self.api.get('/api/news/').json()['count'], 1)
        self.api.force_authenticate(self.zp)
        self.assertEqual(self.api.get('/api/news/').json()['count'], 1)  # district office oversees all

    def test_district_notice_reaches_everyone_and_views_count_citizens_only(self):
        self.api.force_authenticate(self.zp)
        r = self.api.post('/api/news/', {'title': 'Heavy rain alert', 'content': 'Stay indoors', 'category': 'alert',
                                         'priority': 'urgent', 'target_audience': 'all'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Notification.objects.filter(recipient__in=[self.local, self.other]).count(), 2)
        item_id = r.json()['id']
        self.api.get(f'/api/news/{item_id}/')  # the officer looking does not count
        self.api.force_authenticate(self.local)
        self.assertEqual(self.api.get(f'/api/news/{item_id}/').json()['views_count'], 1)
