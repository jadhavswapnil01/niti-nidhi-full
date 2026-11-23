import os
import uuid
from datetime import timedelta
from django.db import models, transaction
from django.contrib.auth.models import AbstractUser
from django.core.serializers.json import DjangoJSONEncoder
from django.core.validators import MaxValueValidator, RegexValidator
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone


# ====================== USER MANAGEMENT ======================

class User(AbstractUser):
    ROLE_CHOICES = [
        ('gram_panchayat_admin', 'Gram Panchayat Admin'),
        ('zilla_parishad_admin', 'Zilla Parishad Admin'),
        ('citizen', 'Citizen'),
        ('department_official', 'Department Official'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    phone_regex = RegexValidator(regex=r'^\+?1?\d{9,15}$', message="Phone number must be entered in the format: '+999999999'.")
    # unique per side, not overall: see Meta.constraints
    phone_number = models.CharField(validators=[phone_regex], max_length=17)
    role = models.CharField(max_length=30, choices=ROLE_CHOICES, default='citizen')
    panchayat = models.ForeignKey('Location', on_delete=models.SET_NULL, null=True, blank=True, related_name='users')
    # set when the person typed the code we emailed them (app sign-up); used for "Forgot password" by email
    email_verified = models.BooleanField(default=False)
    # a password someone else set (a new Gram Panchayat login, a reset by the Zilla Parishad): the dashboard asks
    # for a new one at the next sign-in
    must_change_password = models.BooleanField(default=False, db_default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'users'
        indexes = [
            models.Index(fields=['role']),
            models.Index(fields=['phone_number']),
        ]
        # The citizen app and the officers' dashboard are separate: one mobile number can have one citizen
        # account and one official account, so an officer's number never blocks their own app sign-up.
        constraints = [
            models.UniqueConstraint(fields=['phone_number'], condition=models.Q(role='citizen'),
                                    name='unique_citizen_phone'),
            # a new Gram Panchayat login has no number until the officer adds theirs
            models.UniqueConstraint(fields=['phone_number'], condition=~models.Q(role='citizen') & ~models.Q(phone_number=''),
                                    name='unique_official_phone'),
        ]

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"


class Location(models.Model):
    TYPE_CHOICES = [
        ('village', 'Village'),
        ('town', 'Town'),
        ('city', 'City'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    panchayat_name = models.CharField(max_length=200, null=True, blank=True)
    parent_location = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='sub_locations')
    district = models.CharField(max_length=100, default='Pune')
    taluka = models.CharField(max_length=100, null=True, blank=True)
    is_urban = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'locations'
        indexes = [
            models.Index(fields=['type']),
            models.Index(fields=['district', 'taluka']),
        ]

    def __str__(self):
        return f"{self.name} ({self.get_type_display()})"


# ====================== COMPLAINT MANAGEMENT ======================

class Complaint(models.Model):
    CATEGORY_CHOICES = [
        ('water_supply', 'Water Supply'),
        ('sanitation', 'Sanitation'),
        ('electricity', 'Electricity'),
        ('roads', 'Roads & Infrastructure'),
        ('healthcare', 'Healthcare'),
        ('education', 'Education'),
        ('agriculture', 'Agriculture'),
        ('public_safety', 'Public Safety'),
        ('welfare_schemes', 'Welfare Schemes'),
        ('land_disputes', 'Land Disputes'),
    ]

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('in_progress', 'In Progress'),
        ('resolved', 'Resolved'),
        ('escalated', 'Escalated'),
    ]

    PRIORITY_CHOICES = [
        ('low', 'Low'),
        ('medium', 'Medium'),
        ('high', 'High'),
        ('critical', 'Critical'),
    ]

    ESCALATION_CHOICES = [
        ('zilla_parishad', 'Zilla Parishad'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket_number = models.CharField(max_length=50, unique=True, editable=False)
    title = models.CharField(max_length=300)
    description = models.TextField()
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    priority = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='medium')
    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name='complaints')
    citizen = models.ForeignKey(User, on_delete=models.CASCADE, related_name='complaints')
    citizen_name = models.CharField(max_length=200)
    citizen_phone = models.CharField(max_length=17)
    assigned_to = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_complaints')
    assigned_department = models.CharField(max_length=200, null=True, blank=True)
    escalated_to = models.CharField(max_length=30, choices=ESCALATION_CHOICES, null=True, blank=True)
    escalation_reason = models.TextField(null=True, blank=True)
    resolution_notes = models.TextField(null=True, blank=True)
    is_urban = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    # --- service level, feedback and re-opening ---
    due_at = models.DateTimeField(null=True, blank=True, help_text='Deadline by which this complaint should be resolved')
    auto_escalated = models.BooleanField(default=False)
    reopened_count = models.PositiveSmallIntegerField(default=0)
    feedback_rating = models.PositiveSmallIntegerField(null=True, blank=True)
    feedback_text = models.TextField(blank=True, default='')

    # --- AI triage (suggestions only; officials decide) ---
    ai_category = models.CharField(max_length=30, blank=True, default='')
    ai_category_confidence = models.FloatField(null=True, blank=True)
    ai_priority = models.CharField(max_length=20, blank=True, default='')
    ai_reason = models.CharField(max_length=300, blank=True, default='')
    # an earlier open complaint about the same problem in the same place
    duplicate_of = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='duplicates')
    supporters_count = models.PositiveIntegerField(default=0)  # citizens who pressed "me too"
    # True once an official set or confirmed the category: such complaints teach the triage model
    category_confirmed = models.BooleanField(default=False)

    # hours allowed before a complaint is escalated automatically
    SLA_HOURS = {'critical': 24, 'high': 72, 'medium': 168, 'low': 336}

    def compute_due_at(self, start=None):
        return (start or timezone.now()) + timedelta(hours=self.SLA_HOURS.get(self.priority, 168))

    class Meta:
        db_table = 'complaints'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['ticket_number']),
            models.Index(fields=['status']),
            models.Index(fields=['category']),
            models.Index(fields=['priority']),
            models.Index(fields=['-created_at']),
        ]

    def save(self, *args, **kwargs):
        if not self.ticket_number:
            prefix = 'ZP' if self.is_urban else 'GP'
            year = timezone.now().year

            with transaction.atomic():
                existing = Complaint.objects.select_for_update().filter(
                    ticket_number__startswith=f"{prefix}-{year}-"
                ).values_list('ticket_number', flat=True)
                next_num = max((int(t.split('-')[-1]) for t in existing), default=0) + 1

                self.ticket_number = f"{prefix}-{year}-{next_num:03d}"

        if self.status == 'resolved' and not self.resolved_at:
            self.resolved_at = timezone.now()
        if not self.due_at:
            self.due_at = self.compute_due_at()

        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.ticket_number} - {self.title}"


class ComplaintAttachment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name='attachments')
    file = models.FileField(upload_to='complaints/attachments/%Y/%m/')
    file_type = models.CharField(max_length=50)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'complaint_attachments'

    def __str__(self):
        return f"Attachment for {self.complaint.ticket_number}"


class ComplaintHistory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name='history')
    changed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    old_status = models.CharField(max_length=20)
    new_status = models.CharField(max_length=20)
    comments = models.TextField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'complaint_history'
        ordering = ['-timestamp']

    def __str__(self):
        return f"{self.complaint.ticket_number} - {self.old_status} → {self.new_status}"


# ====================== DOCUMENT MANAGEMENT ======================

class IssuedDocument(models.Model):
    DOCUMENT_TYPE_CHOICES = [
        ('birth_certificate', 'Birth Certificate'),
        ('death_certificate', 'Death Certificate'),
        ('caste_certificate', 'Caste Certificate'),
        ('income_certificate', 'Income Certificate'),
        ('domicile_certificate', 'Domicile Certificate'),
        ('land_record', 'Land Record (7/12)'),
        ('ration_card', 'Ration Card'),
        ('property_tax_receipt', 'Property Tax Receipt'),
    ]

    STATUS_CHOICES = [
        ('active', 'Active'),
        ('expired', 'Expired'),
        ('revoked', 'Revoked'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document_type = models.CharField(max_length=30, choices=DOCUMENT_TYPE_CHOICES)
    citizen = models.ForeignKey(User, on_delete=models.CASCADE, related_name='documents')
    citizen_name = models.CharField(max_length=200)
    citizen_aadhaar = models.CharField(max_length=100)  # Should be encrypted in production
    blockchain_hash = models.CharField(max_length=200, unique=True)
    issued_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')
    issued_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='issued_documents')
    issuing_authority = models.ForeignKey(Location, on_delete=models.CASCADE, related_name='issued_documents')
    verification_count = models.IntegerField(default=0)
    document_file = models.FileField(upload_to='documents/issued/%Y/%m/')
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'issued_documents'
        ordering = ['-issued_at']
        indexes = [
            models.Index(fields=['blockchain_hash']),
            models.Index(fields=['document_type']),
            models.Index(fields=['status']),
        ]

    def __str__(self):
        return f"{self.get_document_type_display()} - {self.citizen_name}"


class DocumentVerification(models.Model):
    VERIFICATION_METHOD_CHOICES = [
        ('blockchain', 'Blockchain'),
        ('manual', 'Manual'),
        ('api', 'API'),
    ]

    RESULT_CHOICES = [
        ('valid', 'Valid'),
        ('invalid', 'Invalid'),
        ('expired', 'Expired'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document = models.ForeignKey(IssuedDocument, on_delete=models.CASCADE, related_name='verifications')
    verified_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    verified_at = models.DateTimeField(auto_now_add=True)
    verification_method = models.CharField(max_length=20, choices=VERIFICATION_METHOD_CHOICES)
    ip_address = models.GenericIPAddressField()
    result = models.CharField(max_length=20, choices=RESULT_CHOICES)

    class Meta:
        db_table = 'document_verifications'
        ordering = ['-verified_at']

    def __str__(self):
        return f"Verification of {self.document.id} - {self.result}"


# ====================== EMPLOYMENT & WOMEN EMPOWERMENT ======================

class JobVacancy(models.Model):
    STATUS_CHOICES = [
        ('open', 'Open'),
        ('closed', 'Closed'),
        ('filled', 'Filled'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=300)
    department = models.CharField(max_length=200)
    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name='job_vacancies')
    location_text = models.CharField(max_length=200)
    salary_range = models.CharField(max_length=100)
    eligibility = models.TextField()
    description = models.TextField()
    deadline = models.DateTimeField()
    posted_at = models.DateTimeField(auto_now_add=True)
    total_positions = models.IntegerField(default=1)
    filled_positions = models.IntegerField(default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='open')
    posted_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='posted_vacancies')
    requirements = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'job_vacancies'
        ordering = ['-posted_at']
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['deadline']),
        ]

    def __str__(self):
        return f"{self.title} - {self.department}"

    @property
    def applied_count(self):
        return self.applications.count()


def resume_path(instance, filename):
    """A random file name (the citizen's own file name often holds their name), keeping the extension."""
    ext = os.path.splitext(filename)[1].lower()[:6]
    return f"jobs/resumes/{timezone.now():%Y/%m}/{uuid.uuid4().hex}{ext}"


class JobApplication(models.Model):
    STATUS_CHOICES = [
        ('submitted', 'Submitted'),
        ('under_review', 'Under Review'),
        ('shortlisted', 'Shortlisted'),
        ('rejected', 'Rejected'),
        ('selected', 'Selected'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vacancy = models.ForeignKey(JobVacancy, on_delete=models.CASCADE, related_name='applications')
    applicant = models.ForeignKey(User, on_delete=models.CASCADE, related_name='job_applications')
    applicant_name = models.CharField(max_length=200)
    applicant_phone = models.CharField(max_length=17)
    applicant_email = models.EmailField(blank=True, default='')  # not every citizen has one (e.g. phone-line callers)
    # stored under a random name (core/files.py serves it through signed links)
    resume = models.FileField(upload_to=resume_path, null=True, blank=True)
    cover_letter = models.TextField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='submitted')
    applied_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviewed_applications')
    notes = models.TextField(null=True, blank=True)

    class Meta:
        db_table = 'job_applications'
        ordering = ['-applied_at']
        unique_together = ['vacancy', 'applicant']

    def __str__(self):
        return f"{self.applicant_name} - {self.vacancy.title}"


# ====================== NEWS & ANNOUNCEMENTS ======================

class NewsItem(models.Model):
    CATEGORY_CHOICES = [
        ('announcement', 'Announcement'),
        ('scheme', 'Scheme'),
        ('event', 'Event'),
        ('alert', 'Alert'),
        ('development', 'Development'),
    ]

    TARGET_AUDIENCE_CHOICES = [
        ('all', 'All'),
        ('gram_panchayat', 'Gram Panchayat'),
        ('urban', 'Urban'),
    ]

    PRIORITY_CHOICES = [
        ('normal', 'Normal'),
        ('important', 'Important'),
        ('urgent', 'Urgent'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=300)
    content = models.TextField()
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES)
    published_at = models.DateTimeField(auto_now_add=True)
    published_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='published_news')
    publishing_authority = models.CharField(max_length=200)
    # set for a Gram Panchayat's own notices: only that village's citizens see and get alerted
    location = models.ForeignKey(Location, on_delete=models.SET_NULL, null=True, blank=True, related_name='news_items')
    target_audience = models.CharField(max_length=30, choices=TARGET_AUDIENCE_CHOICES, default='all')
    priority = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='normal')
    is_active = models.BooleanField(default=True)
    views_count = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'news_items'
        ordering = ['-published_at']
        indexes = [
            models.Index(fields=['category']),
            models.Index(fields=['target_audience']),
            models.Index(fields=['priority']),
        ]

    def __str__(self):
        return self.title


class NewsAttachment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    news_item = models.ForeignKey(NewsItem, on_delete=models.CASCADE, related_name='attachments')
    file = models.FileField(upload_to='news/attachments/%Y/%m/')
    file_type = models.CharField(max_length=50)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'news_attachments'

    def __str__(self):
        return f"Attachment for {self.news_item.title}"


# ====================== GOVERNMENT SCHEMES ======================

class Scheme(models.Model):
    STATUS_CHOICES = [
        ('active', 'Active'),
        ('upcoming', 'Upcoming'),
        ('closed', 'Closed'),
    ]

    SCHEME_TYPE_CHOICES = [
        ('central', 'Central'),
        ('state', 'State'),
        ('district', 'District'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=300)
    description = models.TextField()
    eligibility = models.TextField()
    benefits = models.TextField()
    department = models.CharField(max_length=200)
    application_deadline = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')
    beneficiary_count = models.IntegerField(default=0)
    total_budget = models.CharField(max_length=100, blank=True, default='')
    scheme_type = models.CharField(max_length=20, choices=SCHEME_TYPE_CHOICES, default='state')

    # --- richer scheme data (imported from myScheme dump or entered by admins) ---
    SOURCE_CHOICES = [
        ('manual', 'Added by admin'),
        ('myscheme_community', 'Community myScheme dump'),
        ('feed', 'External feed'),
    ]
    source = models.CharField(max_length=30, choices=SOURCE_CHOICES, default='manual')
    source_key = models.CharField(max_length=200, null=True, blank=True, unique=True,
                                  help_text='Stable id of the imported record (used so re-imports update instead of duplicating)')
    source_url = models.URLField(max_length=500, blank=True, default='')
    verified = models.BooleanField(default=True, help_text='False for imported records until an official has checked them')
    ministry = models.CharField(max_length=300, blank=True, default='')
    state = models.CharField(max_length=100, blank=True, default='',
                             help_text='Empty = applies across India (central scheme)')
    tags = models.JSONField(default=list, blank=True)
    exclusions = models.TextField(blank=True, default='')
    application_process = models.TextField(blank=True, default='')
    faqs = models.JSONField(default=list, blank=True)
    criteria = models.JSONField(default=dict, blank=True,
                                help_text='Machine-readable eligibility rules used by the eligibility engine')
    content_hash = models.CharField(max_length=64, blank=True, default='')
    announced_at = models.DateTimeField(null=True, blank=True, help_text='When matching citizens were alerted about it')
    bulk_imported = models.BooleanField(default=False, help_text='Part of the initial seed import - never shown as "new"')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'schemes'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['scheme_type']),
            models.Index(fields=['department']),
            models.Index(fields=['state']),
        ]

    def __str__(self):
        return self.name


class SchemeDocument(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scheme = models.ForeignKey(Scheme, on_delete=models.CASCADE, related_name='required_documents')
    document_name = models.CharField(max_length=200)
    is_mandatory = models.BooleanField(default=True)
    order = models.IntegerField(default=0)

    class Meta:
        db_table = 'scheme_documents'
        ordering = ['order']

    def __str__(self):
        return f"{self.scheme.name} - {self.document_name}"


class SchemeBeneficiary(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('on_hold', 'On Hold'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scheme = models.ForeignKey(Scheme, on_delete=models.CASCADE, related_name='beneficiaries')
    beneficiary = models.ForeignKey(User, on_delete=models.CASCADE, related_name='scheme_benefits')
    beneficiary_name = models.CharField(max_length=200)
    beneficiary_aadhaar = models.CharField(max_length=100)  # Should be encrypted
    application_date = models.DateTimeField(auto_now_add=True)
    approval_date = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    amount_received = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_beneficiaries')
    remarks = models.TextField(null=True, blank=True)

    class Meta:
        db_table = 'scheme_beneficiaries'
        ordering = ['-application_date']
        unique_together = ['scheme', 'beneficiary']

    def __str__(self):
        return f"{self.beneficiary_name} - {self.scheme.name}"


# ====================== BULK COMMUNICATION ======================

class BulkCallingCampaign(models.Model):
    STATUS_CHOICES = [
        ('scheduled', 'Scheduled'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=300)
    message = models.TextField()
    audio_file = models.FileField(upload_to='campaigns/audio/', null=True, blank=True)
    scheduled_at = models.DateTimeField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='scheduled')
    completed_calls = models.IntegerField(default=0)
    failed_calls = models.IntegerField(default=0)
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='campaigns')
    target_location = models.ForeignKey(Location, on_delete=models.SET_NULL, null=True, blank=True, related_name='campaigns')
    # True = the scheduler starts it by itself at scheduled_at; False = an official presses Start
    auto_start = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'bulk_calling_campaigns'
        ordering = ['-created_at']

    def __str__(self):
        return self.name


class CampaignRecipient(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('success', 'Success'),
        ('failed', 'Failed'),
        ('busy', 'Busy'),
        ('no_answer', 'No Answer'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(BulkCallingCampaign, on_delete=models.CASCADE, related_name='recipients')
    phone_number = models.CharField(max_length=17)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    attempted_at = models.DateTimeField(null=True, blank=True)
    duration = models.IntegerField(null=True, blank=True)  # in seconds
    error_message = models.TextField(null=True, blank=True)

    class Meta:
        db_table = 'campaign_recipients'
        unique_together = ['campaign', 'phone_number']

    def __str__(self):
        return f"{self.campaign.name} - {self.phone_number}"


# ====================== ANALYTICS & AUDIT ======================

class DashboardMetrics(models.Model):
    LOCATION_TYPE_CHOICES = [
        ('gram_panchayat', 'Gram Panchayat'),
        ('zilla_parishad', 'Zilla Parishad'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    date = models.DateField()
    location = models.ForeignKey(Location, on_delete=models.CASCADE, null=True, blank=True, related_name='metrics')
    location_type = models.CharField(max_length=30, choices=LOCATION_TYPE_CHOICES)
    total_complaints = models.IntegerField(default=0)
    pending_complaints = models.IntegerField(default=0)
    resolved_complaints = models.IntegerField(default=0)
    escalated_complaints = models.IntegerField(default=0)
    total_documents = models.IntegerField(default=0)
    total_vacancies = models.IntegerField(default=0)
    total_beneficiaries = models.IntegerField(default=0)
    avg_resolution_time = models.DecimalField(max_digits=5, decimal_places=2, default=0)  # in days
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'dashboard_metrics'
        ordering = ['-date']
        unique_together = ['date', 'location', 'location_type']

    def __str__(self):
        return f"Metrics for {self.location_type} on {self.date}"


class UserActivity(models.Model):
    MODULE_CHOICES = [
        ('complaints', 'Complaints'),
        ('documents', 'Documents'),
        ('vacancies', 'Vacancies'),
        ('schemes', 'Schemes'),
        ('news', 'News'),
        ('campaigns', 'Campaigns'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='activities')
    action = models.CharField(max_length=100)
    description = models.TextField()
    module = models.CharField(max_length=30, choices=MODULE_CHOICES)
    related_content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE, null=True, blank=True)
    related_object_id = models.UUIDField(null=True, blank=True)
    related_object = GenericForeignKey('related_content_type', 'related_object_id')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'user_activities'
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['module']),
            models.Index(fields=['-timestamp']),
        ]

    def __str__(self):
        return f"{self.user.username} - {self.action}"


# ====================== NOTIFICATIONS ======================

class Notification(models.Model):
    NOTIFICATION_TYPE_CHOICES = [
        ('complaint_update', 'Complaint Update'),
        ('document_ready', 'Document Ready'),
        ('job_alert', 'Job Alert'),
        ('scheme_announcement', 'Scheme Announcement'),
        ('news', 'News'),
        ('general', 'General'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    title = models.CharField(max_length=300)
    message = models.TextField()
    notification_type = models.CharField(max_length=30, choices=NOTIFICATION_TYPE_CHOICES, default='general')
    is_read = models.BooleanField(default=False)
    related_content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE, null=True, blank=True)
    related_object_id = models.UUIDField(null=True, blank=True)
    related_object = GenericForeignKey('related_content_type', 'related_object_id')
    PUSH_STATES = [('', 'No push'), ('queued', 'Waiting for the morning'), ('sent', 'Pushed'),
                   ('skipped', 'Read in the app before the morning')]
    push_state = models.CharField(max_length=10, choices=PUSH_STATES, blank=True, default='')
    push_after = models.DateTimeField(null=True, blank=True, help_text='Queued pushes go out after this time')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'notifications'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['is_read']),
            models.Index(fields=['-created_at']),
            models.Index(fields=['push_state', 'push_after']),
        ]

    def __str__(self):
        return f"Notification for {self.recipient.username} - {self.title}"


# ====================== DEVICES & CALL LOGS ======================

class DeviceToken(models.Model):
    """Expo/FCM push token of a citizen's phone."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='device_tokens')
    token = models.CharField(max_length=300, unique=True)
    platform = models.CharField(max_length=20, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'device_tokens'


class PushTicket(models.Model):
    """Expo accepted a push for this phone; its delivery receipt is checked about 15 minutes later."""
    ticket_id = models.CharField(max_length=100, primary_key=True)
    token = models.CharField(max_length=300)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'push_tickets'
        indexes = [models.Index(fields=['created_at'])]

    def __str__(self):
        return f"{self.user.username} - {self.platform}"


class CallLog(models.Model):
    """Every outbound call/SMS attempt (complaint updates, campaigns)."""
    KIND_CHOICES = [('voice', 'Voice call'), ('sms', 'SMS')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default='voice')
    provider = models.CharField(max_length=20, default='twilio')  # twilio | simulated
    provider_sid = models.CharField(max_length=64, blank=True, default='', db_index=True)
    to_number = models.CharField(max_length=20)
    status = models.CharField(max_length=30, default='queued')
    duration = models.IntegerField(null=True, blank=True)
    error = models.TextField(blank=True, default='')
    complaint = models.ForeignKey(Complaint, on_delete=models.SET_NULL, null=True, blank=True, related_name='call_logs')
    campaign = models.ForeignKey('BulkCallingCampaign', on_delete=models.SET_NULL, null=True, blank=True, related_name='call_logs')
    recipient = models.ForeignKey('CampaignRecipient', on_delete=models.SET_NULL, null=True, blank=True, related_name='call_logs')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'call_logs'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.kind} to {self.to_number} - {self.status}"



# ====================== CITIZEN PROFILE & SAVED SCHEMES ======================

class CitizenProfile(models.Model):
    """What a citizen told us about themselves - used for scheme matching and targeted alerts."""
    GENDER_CHOICES = [('female', 'Female'), ('male', 'Male'), ('transgender', 'Transgender')]
    CATEGORY_CHOICES = [('general', 'General'), ('sc', 'SC'), ('st', 'ST'), ('obc', 'OBC'),
                        ('minority', 'Minority'), ('ews', 'EWS'), ('vjnt', 'VJ/NT')]
    OCCUPATION_CHOICES = [('farmer', 'Farmer'), ('student', 'Student'), ('worker', 'Worker / Labourer'),
                          ('entrepreneur', 'Business / Self-employed'), ('artisan', 'Artisan / Weaver'),
                          ('fisher', 'Fisher'), ('unemployed', 'Unemployed'), ('homemaker', 'Homemaker'),
                          ('retired', 'Retired'), ('other', 'Other')]
    RESIDENCE_CHOICES = [('rural', 'Village'), ('urban', 'Town / City')]
    LANGUAGE_CHOICES = [('english', 'English'), ('hindi', 'Hindi'), ('marathi', 'Marathi')]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile', primary_key=True)
    gender = models.CharField(max_length=20, choices=GENDER_CHOICES, blank=True, default='')
    date_of_birth = models.DateField(null=True, blank=True)
    annual_income = models.PositiveIntegerField(null=True, blank=True, help_text='Household income per year in rupees')
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, blank=True, default='')
    occupation = models.CharField(max_length=20, choices=OCCUPATION_CHOICES, blank=True, default='')
    residence = models.CharField(max_length=10, choices=RESIDENCE_CHOICES, blank=True, default='')
    disability = models.BooleanField(null=True, blank=True)
    bpl = models.BooleanField(null=True, blank=True, help_text='Below poverty line / ration-card holder')
    state = models.CharField(max_length=100, default='Maharashtra')
    district = models.CharField(max_length=100, default='Pune')
    language = models.CharField(max_length=10, choices=LANGUAGE_CHOICES, default='english')
    notify_new_schemes = models.BooleanField(default=True)
    notify_news = models.BooleanField(default=True)
    notify_jobs = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'citizen_profiles'

    @property
    def age(self):
        if not self.date_of_birth:
            return None
        today = timezone.now().date()
        dob = self.date_of_birth
        return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))

    def as_matching_profile(self):
        """Shape expected by scheme_rules.check_scheme."""
        return {
            'gender': self.gender or None, 'age': self.age, 'income': self.annual_income,
            'category': '' if self.category in ('', 'general') else self.category,
            'occupation': self.occupation or None, 'disability': self.disability, 'bpl': self.bpl,
            'residence': self.residence or None, 'state': self.state or None,
        }

    def __str__(self):
        return f"Profile of {self.user.username}"


class SavedScheme(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='saved_schemes')
    scheme = models.ForeignKey('Scheme', on_delete=models.CASCADE, related_name='saved_by')
    created_at = models.DateTimeField(auto_now_add=True)
    reminded_7d = models.BooleanField(default=False)
    reminded_1d = models.BooleanField(default=False)

    class Meta:
        db_table = 'saved_schemes'
        unique_together = ['user', 'scheme']
        ordering = ['-created_at']


# ====================== SCHEDULER ======================

class SchedulerSetting(models.Model):
    """Single row (pk=1) that authorities edit from the dashboard."""
    scheme_sync_enabled = models.BooleanField(default=True)
    scheme_sync_interval_minutes = models.PositiveIntegerField(default=30)
    notify_new_schemes = models.BooleanField(default=True, help_text='Alert matching citizens when new schemes arrive')
    sla_interval_minutes = models.PositiveIntegerField(default=15)
    reminders_enabled = models.BooleanField(default=True)
    # no non-urgent phone pushes between these hours (local time); in-app notifications are not affected
    quiet_hours_start = models.PositiveSmallIntegerField(default=21, validators=[MaxValueValidator(23)])
    quiet_hours_end = models.PositiveSmallIntegerField(default=7, validators=[MaxValueValidator(23)])
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        db_table = 'scheduler_settings'

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class SchemeFeed(models.Model):
    """Where new schemes come from. `hf_dataset` = community myScheme dump on Hugging Face;
    `json` = any JSON list of schemes (an official department feed, or a data.gov.in resource
    with your own API key in the URL/headers)."""
    KIND_CHOICES = [('hf_dataset', 'Community myScheme dataset (Hugging Face)'), ('json', 'JSON feed URL'),
                    ('rss', 'RSS/Atom feed (official press releases or news)')]
    SOURCE_TYPE_CHOICES = [('official', 'Authorised government source'), ('news', 'Reputable news outlet'),
                           ('dataset', 'Scheme dataset')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=20, choices=KIND_CHOICES)
    url = models.CharField(max_length=500, help_text='owner/name for hf_dataset, full URL for json')
    headers = models.JSONField(default=dict, blank=True, help_text='Extra HTTP headers, e.g. an API key')
    enabled = models.BooleanField(default=True)
    trusted = models.BooleanField(default=False, help_text='Mark imported schemes as verified (official sources only)')
    source_type = models.CharField(max_length=20, choices=SOURCE_TYPE_CHOICES, default='dataset')
    keywords = models.JSONField(default=list, blank=True,
                                help_text='Extra words that mark an RSS item as a possible scheme announcement')
    state = models.JSONField(default=dict, blank=True)  # bookkeeping between runs
    last_synced_at = models.DateTimeField(null=True, blank=True)
    last_status = models.CharField(max_length=300, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'scheme_feeds'
        ordering = ['created_at']

    def __str__(self):
        return self.name


class JobRun(models.Model):
    JOB_CHOICES = [('scheme_sync', 'Scheme sync'), ('sla', 'Complaint deadlines'), ('reminders', 'Deadline reminders'),
                   ('learning', 'Model upkeep'), ('push_check', 'Push delivery check'), ('translate', 'Translation')]
    STATUS_CHOICES = [('running', 'Running'), ('ok', 'OK'), ('error', 'Error'), ('skipped', 'Skipped')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.CharField(max_length=30, choices=JOB_CHOICES)
    trigger = models.CharField(max_length=20, default='schedule')  # schedule | manual
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='running')
    stats = models.JSONField(default=dict, blank=True)
    message = models.TextField(blank=True, default='')
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'job_runs'
        ordering = ['-started_at']
        indexes = [models.Index(fields=['job', '-started_at'])]



class SchemeLead(models.Model):
    """A possible new scheme spotted in an official press release or a news report.

    Headlines are not structured scheme data, so leads never reach citizens directly: an official reviews
    each one and either converts it into a proper Scheme (which the scheduler then announces to matching
    citizens) or dismisses it."""
    STATUS_CHOICES = [('new', 'Waiting for review'), ('converted', 'Added as scheme'), ('dismissed', 'Dismissed')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    feed = models.ForeignKey(SchemeFeed, on_delete=models.CASCADE, related_name='leads')
    title = models.CharField(max_length=500)
    summary = models.TextField(blank=True, default='')
    link = models.URLField(max_length=800, unique=True)
    published_at = models.DateTimeField(null=True, blank=True)
    matched_keywords = models.JSONField(default=list, blank=True)
    score = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='new')
    scheme = models.ForeignKey('Scheme', on_delete=models.SET_NULL, null=True, blank=True, related_name='leads')
    reviewed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'scheme_leads'
        ordering = ['-published_at', '-created_at']
        indexes = [models.Index(fields=['status', '-created_at'])]

    def __str__(self):
        return self.title[:80]


# ====================== AI SUPPORT TABLES ======================

class ComplaintVector(models.Model):
    """Sentence embedding of a complaint's text, used to find repeat reports of the same problem."""
    complaint = models.OneToOneField(Complaint, on_delete=models.CASCADE, primary_key=True, related_name='vector')
    vector = models.BinaryField()
    model_name = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'complaint_vectors'


class ComplaintSupport(models.Model):
    """A citizen saying "this affects me too" instead of filing a duplicate complaint."""
    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name='supports')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='complaint_supports')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'complaint_supports'
        unique_together = ['complaint', 'user']


class PasswordResetCode(models.Model):
    """A 6-digit code sent to the account's mobile number for "Forgot password" (see core/accounts.py).
    Only a hash is stored; a code works for a few minutes and a few tries, and only the newest one works."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='password_reset_codes')
    code_hash = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'password_reset_codes'
        indexes = [models.Index(fields=['user', 'created_at'])]


class EmailCode(models.Model):
    """A 6-digit code emailed during app sign-up, to check the address before the account is made
    (core/accounts.py). Same rules as PasswordResetCode: hashed, short-lived, few tries, newest only."""
    PURPOSES = [('signup', 'Sign-up')]
    email = models.EmailField()
    purpose = models.CharField(max_length=20, choices=PURPOSES, default='signup')
    code_hash = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'email_codes'
        indexes = [models.Index(fields=['email', 'purpose', 'created_at'])]


class SchemeVector(models.Model):
    """Embedding of a scheme's name and summary, for the assistant's search."""
    scheme = models.OneToOneField(Scheme, on_delete=models.CASCADE, primary_key=True, related_name='vector')
    vector = models.BinaryField()
    model_name = models.CharField(max_length=150)
    content_hash = models.CharField(max_length=64)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'scheme_vectors'


class AssistantCache(models.Model):
    """A Sahayak answer written by the LLM, reused for the same (or nearly the same) question in the same language,
    for people whose profiles match the same way, while the schemes have not changed. Kept for a day. The question
    itself is not stored: only a hash of it and its vector (for near-duplicates)."""
    key = models.CharField(max_length=64, unique=True)
    lang = models.CharField(max_length=10)
    profile_sig = models.CharField(max_length=64)
    data_version = models.CharField(max_length=80)
    vector = models.BinaryField()
    reply = models.JSONField(encoder=DjangoJSONEncoder)
    hits = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'assistant_cache'
        indexes = [models.Index(fields=['lang', 'profile_sig', 'data_version', '-created_at'])]


class SchemeEmbedding(models.Model):
    """A scheme's vector from the local GPU service's multilingual model (bge-m3), for search (core/local_ai.py).
    Kept beside SchemeVector (the small CPU model), which search falls back to when the service is off."""
    scheme = models.ForeignKey(Scheme, on_delete=models.CASCADE, related_name='embeddings')
    model_name = models.CharField(max_length=100)
    content_hash = models.CharField(max_length=64)
    vector = models.BinaryField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'scheme_embeddings'
        constraints = [models.UniqueConstraint(fields=['scheme', 'model_name'], name='scheme_embedding_unique')]


class Translation(models.Model):
    """A text from the server in Hindi or Marathi (core/translation.py). Keyed by the English text itself (its
    SHA-1), so the same sentence is translated once wherever it appears, and edited text is translated again."""
    source_hash = models.CharField(max_length=40)
    lang = models.CharField(max_length=10)
    text = models.TextField()
    # True: the translator gave the English back (it could not keep a figure safely); `text` is that English. Not
    # sent again while settings.TRANSLATOR_ENGINE is the `engine` that tried.
    # (database defaults too, so a scheduler still running older code can keep saving rows)
    kept = models.BooleanField(default=False, db_default=False)
    engine = models.CharField(max_length=60, blank=True, default='', db_default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'translations'
        constraints = [models.UniqueConstraint(fields=['source_hash', 'lang'], name='translation_unique_text_lang')]


class UploadReceipt(models.Model):
    """The answer given to a file upload, kept under the app's X-Idempotency-Key (core/idempotency.py). On a weak
    connection the phone may never see the answer and send the same upload again: it then gets this answer back
    instead of a second application or a second photo. Kept for a week."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='upload_receipts')
    key = models.CharField(max_length=64)
    endpoint = models.CharField(max_length=200)
    status = models.PositiveSmallIntegerField()
    body = models.JSONField(encoder=DjangoJSONEncoder)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'upload_receipts'
        constraints = [models.UniqueConstraint(fields=['user', 'key', 'endpoint'], name='upload_receipt_unique')]
        indexes = [models.Index(fields=['user', 'created_at'])]


class ChainDeployment(models.Model):
    """The NitiNidhiRegistry contract this server records certificates in (core/chain.py, `manage.py chain_setup`).
    The newest active row is used; deploying again (a new local chain, or the Amoy testnet) adds a row, and the
    anchoring job then records every certificate again in the new contract."""
    chain_id = models.PositiveBigIntegerField()
    address = models.CharField(max_length=42)
    tx_hash = models.CharField(max_length=66, blank=True, default='')
    rpc_url = models.CharField(max_length=300, blank=True, default='')
    active = models.BooleanField(default=True)
    deployed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'chain_deployments'
        ordering = ['-deployed_at']


class ChainBatch(models.Model):
    """One blockchain transaction: the Merkle root of a batch of certificates. Each certificate keeps its leaf and
    proof in IssuedDocument.metadata['chain']."""
    deployment = models.ForeignKey(ChainDeployment, on_delete=models.CASCADE, related_name='batches')
    root = models.CharField(max_length=66)
    count = models.PositiveIntegerField()
    tx_hash = models.CharField(max_length=66)
    block_number = models.PositiveBigIntegerField()
    anchored_at = models.DateTimeField()  # the block's time
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'chain_batches'
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['deployment', 'root'], name='chain_batch_unique_root')]
