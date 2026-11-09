"""Fill the two demo accounts with realistic activity so every app/dashboard screen has something to show.

    python manage.py seed_locations --demo-users   # creates gp_demo / citizen_demo first
    python manage.py seed_demo
    python manage.py seed_demo --remove            # delete everything this command created

Only touches the demo accounts (citizen_demo, gp_demo, and a demo neighbour with no login) - never real users
or imported schemes.
"""
from datetime import date, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core import complaint_ai
from core.documents import issue_document
from core.models import (CitizenProfile, Complaint, ComplaintHistory, IssuedDocument, JobApplication, JobVacancy, Location,
                         NewsItem, Notification, SavedScheme, Scheme, User)
from core.notifications import notify

TAG = '[demo]'
NEIGHBOUR = 'neighbour_demo'


class Command(BaseCommand):
    help = 'Create demo complaints, notifications, saved schemes and a certificate for citizen_demo'

    def add_arguments(self, parser):
        parser.add_argument('--remove', action='store_true')

    def handle(self, *args, **opts):
        citizen = User.objects.filter(username='citizen_demo').first()
        gp = User.objects.filter(username='gp_demo').first()
        if not citizen or not gp:
            raise CommandError('Run "python manage.py seed_locations --demo-users" first.')

        if opts['remove']:
            Complaint.objects.filter(citizen=citizen, description__startswith=TAG).delete()
            User.objects.filter(username=NEIGHBOUR).delete()  # their complaints go with them
            IssuedDocument.objects.filter(citizen=citizen).delete()
            Notification.objects.filter(recipient__in=[citizen, gp]).delete()
            SavedScheme.objects.filter(user=citizen).delete()
            JobVacancy.objects.filter(posted_by=gp, description__startswith=TAG).delete()  # applications go with them
            NewsItem.objects.filter(published_by=gp, content__startswith=TAG).delete()
            self.stdout.write(self.style.SUCCESS('Demo data removed.'))
            return

        village = gp.panchayat or Location.objects.get(name='Hinjewadi')
        if not gp.first_name:
            gp.first_name, gp.last_name = 'Ramesh', 'Kulkarni'
            gp.save(update_fields=['first_name', 'last_name'])
        citizen.first_name, citizen.last_name, citizen.panchayat = 'Sunita', 'Pawar', village
        citizen.save()
        CitizenProfile.objects.update_or_create(user=citizen, defaults=dict(
            gender='female', date_of_birth=date(1988, 6, 14), annual_income=120000, category='obc',
            occupation='farmer', residence='rural', state='Maharashtra', district='Pune'))

        def complaint(title, category, priority, status, days_ago, notes=None):
            c = Complaint(title=title, description=f'{TAG} {title}. Reported by a villager near the panchayat office.',
                          category=category, priority=priority, location=village, citizen=citizen,
                          citizen_name='Sunita Pawar', citizen_phone=citizen.phone_number, is_urban=False)
            c.save()
            Complaint.objects.filter(pk=c.pk).update(created_at=timezone.now() - timedelta(days=days_ago))
            c.refresh_from_db()
            c.due_at = c.compute_due_at(c.created_at)
            if status != 'pending':
                ComplaintHistory.objects.create(complaint=c, changed_by=gp, old_status='pending', new_status='in_progress',
                                                comments='Field staff assigned and site visited.')
            if status == 'resolved':
                ComplaintHistory.objects.create(complaint=c, changed_by=gp, old_status='in_progress', new_status='resolved',
                                                comments=notes)
                c.resolution_notes = notes
                c.resolved_at = timezone.now() - timedelta(days=1)
            c.status = status
            c.save()
            return c

        if not Complaint.objects.filter(citizen=citizen, description__startswith=TAG).exists():
            done = complaint('Hand pump not working in Ward 3', 'water_supply', 'high', 'resolved', 4,
                             'Replaced the worn-out washer and cylinder; water flow restored.')
            complaint('Street light broken near the school', 'electricity', 'medium', 'in_progress', 2)
            complaint('Garbage not collected for a week', 'sanitation', 'low', 'pending', 0)
            notify(citizen, 'Complaint resolved', f'Your complaint {done.ticket_number} has been resolved. Please tell us how we did.',
                   'complaint_update', done, push=False)

        # complaints from a neighbour as well, so the dashboard shows what triage does: a danger raised to
        # critical, a repeat report linked to the first one, and a category the citizen picked wrongly
        neighbour = User.objects.filter(username=NEIGHBOUR).first()
        if not neighbour:
            # not a real mobile number (Indian mobiles start with 6-9) and no password: nobody can log in or be called
            neighbour = User(username=NEIGHBOUR, role='citizen', first_name='Ganesh', last_name='More',
                             phone_number='+910000000201', panchayat=village)
            neighbour.set_unusable_password()
            neighbour.save()

            def filed(user, name, title, description, category, priority, hours_ago):
                c = Complaint.objects.create(title=title, description=f'{TAG} {description}', category=category, priority=priority,
                                             location=village, citizen=user, citizen_name=name,
                                             citizen_phone=user.phone_number, is_urban=False)
                Complaint.objects.filter(pk=c.pk).update(created_at=timezone.now() - timedelta(hours=hours_ago))
                c.refresh_from_db()
                c.due_at = c.compute_due_at(c.created_at)
                c.save(update_fields=['due_at'])
                complaint_ai.triage_new_complaint(c)
                return c

            filed(neighbour, 'Ganesh More', 'Drain overflowing near the Ward 2 temple',
                  'The gutter next to the Ward 2 Hanuman temple is blocked and dirty water flows onto the road. Mosquitoes everywhere.',
                  'sanitation', 'medium', 30)
            filed(neighbour, 'Ganesh More', 'No ration given this month',
                  'The ration shop owner says the stock is over and did not give our wheat and rice this month.', 'agriculture', 'medium', 20)
            filed(citizen, 'Sunita Pawar', 'Dirty water on the road by the temple',
                  'Blocked drain next to the Ward 2 temple, the dirty water is overflowing onto the road.', 'sanitation', 'low', 5)
            wire = filed(neighbour, 'Ganesh More', 'Wire hanging low over the road',
                         'An electric wire is hanging very low over the road near the dairy. Children walk under it to school.',
                         'electricity', 'medium', 2)
            complaint_ai.add_support(wire, citizen)

        farmer_schemes = Scheme.objects.filter(status='active', state__in=['', 'Maharashtra'],
                                               criteria__occupations__contains=['farmer'])[:3]
        for sch in farmer_schemes:
            SavedScheme.objects.get_or_create(user=citizen, scheme=sch)
        if farmer_schemes:
            notify(citizen, 'A new scheme for you', f'“{farmer_schemes[0].name}” may suit you. Open it to check eligibility and documents.',
                   'scheme_announcement', farmer_schemes[0], push=False)

        if not IssuedDocument.objects.filter(citizen=citizen).exists():
            doc = issue_document(doc_type='income_certificate', citizen=citizen, issued_by=gp, authority=village,
                                 holder_name='Sunita Pawar', aadhaar='432156781234',
                                 details={'annual_income': 'Rs 1,20,000', 'financial_year': '2026-27'},
                                 expires_at=timezone.now() + timedelta(days=365))
            notify(citizen, 'Your document is ready', 'Your Income Certificate has been issued.', 'document_ready', doc, push=False)

        if not JobVacancy.objects.filter(posted_by=gp, description__startswith=TAG).exists():
            job = JobVacancy.objects.create(
                title='Anganwadi helper', department='Women & Child Development', location=village, location_text=village.name,
                salary_range='Rs 8,000 a month', eligibility='Women aged 18 to 35, 10th pass, living in the village',
                description=f'{TAG} Help the Anganwadi worker with meals, attendance and child health days. 5 hours a day.',
                deadline=timezone.now() + timedelta(days=12), total_positions=1, posted_by=gp)
            JobVacancy.objects.create(
                title='Village water operator', department='Gram Panchayat', location=village, location_text=village.name,
                salary_range='Rs 6,500 a month', eligibility='Men or women aged 18 to 45, basic pump knowledge',
                description=f'{TAG} Run and look after the village water pumps; keep the daily supply register.',
                deadline=timezone.now() + timedelta(days=20), total_positions=2, posted_by=gp)
            app = JobApplication.objects.create(vacancy=job, applicant=citizen, applicant_name='Sunita Pawar',
                                                applicant_phone=citizen.phone_number, applicant_email=citizen.email or 'sunita@example.com',
                                                cover_letter='I have helped at the Anganwadi during health camps and live nearby.',
                                                status='shortlisted', reviewed_by=gp, reviewed_at=timezone.now())
            notify(citizen, 'Job application: Shortlisted',
                   'Good news: you are shortlisted for Anganwadi helper. The office will contact you with the next steps.',
                   'job_alert', app, push=False)

        if not NewsItem.objects.filter(published_by=gp, content__startswith=TAG).exists():
            NewsItem.objects.create(title='Gram Sabha on Friday at 11 am',
                                    content=f'{TAG} The Gram Sabha will be held at the panchayat office. Budget and water supply works are on the agenda. All villagers are welcome.',
                                    category='event', priority='important', target_audience='gram_panchayat', location=village,
                                    publishing_authority=f'{village.name} Gram Panchayat', published_by=gp)
            NewsItem.objects.create(title='Free health check-up camp on Sunday',
                                    content=f'{TAG} Blood pressure, sugar and eye check-up at the primary health centre, 9 am to 2 pm.',
                                    category='announcement', priority='normal', target_audience='gram_panchayat', location=village,
                                    publishing_authority=f'{village.name} Gram Panchayat', published_by=gp)

        self.stdout.write(self.style.SUCCESS('Demo data ready for citizen_demo / Citizen@123 and gp_demo / GpDemo@123.'))
