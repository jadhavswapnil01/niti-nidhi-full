from rest_framework import serializers
from django.contrib.auth.password_validation import validate_password
from . import files
from .models import (
    User, Location, Complaint, ComplaintAttachment, ComplaintHistory,
    IssuedDocument, DocumentVerification, JobVacancy, JobApplication,
    NewsItem, NewsAttachment, Scheme, SchemeDocument, SchemeBeneficiary,
    BulkCallingCampaign, CampaignRecipient, DashboardMetrics,
    UserActivity, Notification
)
# app/serializers.py

from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer

def mask_aadhaar(value):
    """Show only the last 4 characters of an Aadhaar-like identifier."""
    value = str(value or '')
    return ('X' * max(len(value) - 4, 0)) + value[-4:] if value else value


class AadhaarMaskMixin:
    """Aadhaar numbers are never returned in full by the API, to anyone."""
    mask_fields = ()

    def to_representation(self, instance):
        data = super().to_representation(instance)
        for f in self.mask_fields:
            if f in data:
                data[f] = mask_aadhaar(data[f])
        return data


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        # The app sends platform "app", the dashboard "dashboard": a mobile number then means the account on that
        # side, and an account from the other side is refused (see core/accounts.py).
        from rest_framework.exceptions import AuthenticationFailed
        from .accounts import platform_of, side_error, username_for_login
        platform = platform_of(getattr(self, 'initial_data', None))
        attrs[self.username_field] = username_for_login(attrs.get(self.username_field), platform)
        data = super().validate(attrs)
        problem = side_error(self.user, platform)
        if problem:
            raise AuthenticationFailed({'detail': problem, 'code': 'wrong_platform'})
        return data

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)

        # Add custom fields
        token["username"] = user.username

        return token


class SafeTokenRefreshSerializer(TokenRefreshSerializer):
    """SimpleJWT 5.5 crashes (500) when the token's account no longer exists. Answer 401 instead, so the app
    and the dashboard treat it as a finished session and show the sign-in screen."""

    def validate(self, attrs):
        from rest_framework.exceptions import AuthenticationFailed
        try:
            return super().validate(attrs)
        except User.DoesNotExist:
            raise AuthenticationFailed(self.error_messages['no_active_account'], 'no_active_account')


# ====================== USER MANAGEMENT ======================

class UserSerializer(serializers.ModelSerializer):
    panchayat_name = serializers.CharField(source='panchayat.name', read_only=True)

    class Meta:
        model = User
        fields = [
            'id', 'username', 'email', 'phone_number', 'first_name', 'last_name',
            'role', 'panchayat', 'panchayat_name', 'is_active', 'must_change_password', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'must_change_password', 'created_at', 'updated_at']


class UserRegistrationSerializer(serializers.ModelSerializer):
    """App sign-up. The email is required and checked with a code first (core/accounts.py, the register view)."""
    password = serializers.CharField(write_only=True, required=True, validators=[validate_password])
    password2 = serializers.CharField(write_only=True, required=True)
    email = serializers.EmailField(required=True, allow_blank=False)

    class Meta:
        model = User
        fields = ['username', 'email', 'phone_number', 'password', 'password2', 'first_name', 'last_name']
        # mobile numbers are unique per side; only the citizen side matters here (validate_phone_number)
        validators = []
        extra_kwargs = {'phone_number': {'validators': [User.phone_regex]}}

    def validate_email(self, value):
        from .accounts import can_receive_mail
        value = value.strip().lower()
        if not can_receive_mail(value):
            raise serializers.ValidationError('Enter a valid email address.')
        return value

    def validate_phone_number(self, value):
        from .accounts import citizen_mobile_taken
        from .calling import normalize_phone
        phone = normalize_phone(value)
        if not phone:
            raise serializers.ValidationError('Enter a valid mobile number.')
        if citizen_mobile_taken(phone):  # an official account with this number does not count
            raise serializers.ValidationError('This mobile number is already registered.')
        return phone

    def validate(self, attrs):
        if attrs['password'] != attrs['password2']:
            raise serializers.ValidationError({"password": "Password fields didn't match."})
        return attrs

    def create(self, validated_data):
        validated_data.pop('password2')
        # Public signup can only ever create citizens; staff accounts are made by admins.
        validated_data['role'] = 'citizen'
        user = User.objects.create_user(**validated_data)
        return user


class LocationSerializer(serializers.ModelSerializer):
    parent_location_name = serializers.CharField(source='parent_location.name', read_only=True)
    sub_locations = serializers.SerializerMethodField()

    class Meta:
        model = Location
        fields = [
            'id', 'name', 'latitude', 'longitude', 'type', 'panchayat_name',
            'parent_location', 'parent_location_name', 'district', 'taluka',
            'is_urban', 'sub_locations', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_sub_locations(self, obj):
        if obj.sub_locations.exists():
            return LocationSerializer(obj.sub_locations.all(), many=True).data
        return []


# ====================== COMPLAINT MANAGEMENT ======================

class ComplaintAttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ComplaintAttachment
        fields = ['id', 'file', 'file_type', 'uploaded_at']
        read_only_fields = ['id', 'uploaded_at']

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # a signed link that expires, not the public /media/ address (core/files.py)
        data['file'] = files.url_for(self.context.get('request'), instance.file)
        return data


class ComplaintHistorySerializer(serializers.ModelSerializer):
    changed_by_name = serializers.CharField(source='changed_by.get_full_name', read_only=True)

    class Meta:
        model = ComplaintHistory
        fields = ['id', 'old_status', 'new_status', 'comments', 'changed_by', 'changed_by_name', 'timestamp']
        read_only_fields = ['id', 'timestamp']


class ComplaintSerializer(serializers.ModelSerializer):
    location_name = serializers.CharField(source='location.name', read_only=True)
    citizen_username = serializers.CharField(source='citizen.username', read_only=True)
    assigned_to_name = serializers.CharField(source='assigned_to.get_full_name', read_only=True)
    attachments = ComplaintAttachmentSerializer(many=True, read_only=True)
    history = ComplaintHistorySerializer(many=True, read_only=True)

    class Meta:
        model = Complaint
        fields = [
            'id', 'ticket_number', 'title', 'description', 'category', 'status',
            'priority', 'location', 'location_name', 'citizen', 'citizen_username',
            'citizen_name', 'citizen_phone', 'assigned_to', 'assigned_to_name',
            'assigned_department', 'escalated_to', 'escalation_reason',
            'resolution_notes', 'is_urban', 'attachments', 'history',
            'due_at', 'auto_escalated', 'reopened_count', 'feedback_rating', 'feedback_text',
            'ai_category', 'ai_category_confidence', 'ai_priority', 'ai_reason',
            'duplicate_of', 'duplicate_of_ticket', 'supporters_count', 'reports_count', 'repeat_reports',
            'category_confirmed', 'created_at', 'updated_at', 'resolved_at'
        ]
        read_only_fields = ['id', 'ticket_number', 'created_at', 'updated_at', 'resolved_at',
                            'due_at', 'auto_escalated', 'reopened_count', 'feedback_rating', 'feedback_text',
                            'ai_category', 'ai_category_confidence', 'ai_priority', 'ai_reason',
                            'duplicate_of', 'supporters_count', 'category_confirmed']

    duplicate_of_ticket = serializers.CharField(source='duplicate_of.ticket_number', read_only=True, default=None)
    reports_count = serializers.SerializerMethodField()
    repeat_reports = serializers.SerializerMethodField()

    def get_reports_count(self, obj):
        return 1 + obj.duplicates.count() + obj.supporters_count

    def get_repeat_reports(self, obj):
        return [{'id': str(d.id), 'ticket_number': d.ticket_number, 'citizen_name': d.citizen_name, 'created_at': d.created_at}
                for d in obj.duplicates.all()[:20]]


class ComplaintCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Complaint
        fields = [
            'title', 'description', 'category', 'priority', 'location',
            'citizen_name', 'citizen_phone', 'is_urban'
        ]

    def create(self, validated_data):
        validated_data['citizen'] = self.context['request'].user
        return super().create(validated_data)


class ComplaintUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Complaint
        fields = [
            'status', 'category', 'priority', 'assigned_to', 'assigned_department', 'escalated_to',
            'escalation_reason', 'resolution_notes'
        ]


# ====================== DOCUMENT MANAGEMENT ======================

class DocumentVerificationSerializer(serializers.ModelSerializer):
    verified_by_name = serializers.CharField(source='verified_by.get_full_name', read_only=True)

    class Meta:
        model = DocumentVerification
        fields = [
            'id', 'verification_method', 'ip_address', 'result',
            'verified_by', 'verified_by_name', 'verified_at'
        ]
        read_only_fields = ['id', 'verified_at']


class IssuedDocumentSerializer(AadhaarMaskMixin, serializers.ModelSerializer):
    mask_fields = ('citizen_aadhaar',)
    citizen_username = serializers.CharField(source='citizen.username', read_only=True)
    issued_by_name = serializers.CharField(source='issued_by.get_full_name', read_only=True)
    issuing_authority_name = serializers.CharField(source='issuing_authority.name', read_only=True)
    verifications = DocumentVerificationSerializer(many=True, read_only=True)

    class Meta:
        model = IssuedDocument
        fields = [
            'id', 'document_type', 'citizen', 'citizen_username', 'citizen_name',
            'citizen_aadhaar', 'blockchain_hash', 'issued_at', 'expires_at',
            'status', 'issued_by', 'issued_by_name', 'issuing_authority',
            'issuing_authority_name', 'verification_count', 'document_file',
            'metadata', 'verifications', 'verify_url', 'document_type_label', 'blockchain', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'issued_at', 'verification_count', 'created_at', 'updated_at']

    verify_url = serializers.SerializerMethodField()
    document_type_label = serializers.CharField(source='get_document_type_display', read_only=True)
    blockchain = serializers.SerializerMethodField()

    def get_verify_url(self, obj):
        return (obj.metadata or {}).get('verify_url')

    def get_blockchain(self, obj):
        """Whether this certificate is recorded on the blockchain yet (core/chain.py), for a badge in the app and
        the dashboard. From the database only: the public verify page asks the chain itself."""
        from .models import ChainBatch
        info = (obj.metadata or {}).get('chain') or {}
        batch = ChainBatch.objects.filter(pk=info.get('batch')).first() if info.get('batch') else None
        return {
            'recorded': bool(batch), 'chain_id': info.get('chain_id'), 'root': info.get('root'),
            'block': batch.block_number if batch else None, 'tx': batch.tx_hash if batch else None,
            'recorded_at': batch.anchored_at if batch else None,
            'revoked_on_chain': bool(info.get('revoke_tx')),
        }


# ====================== EMPLOYMENT ======================

RESUME_TYPES = ('.pdf', '.doc', '.docx', '.jpg', '.jpeg', '.png')
RESUME_MAX_BYTES = 5 * 1024 * 1024
# how each document type starts (DOCX is a zip file; DOC is the old Office container)
RESUME_MAGIC = {'pdf': b'%PDF', 'docx': b'PK\x03\x04', 'doc': b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'}


class JobApplicationSerializer(serializers.ModelSerializer):
    applicant_username = serializers.CharField(source='applicant.username', read_only=True)
    vacancy_title = serializers.CharField(source='vacancy.title', read_only=True)
    vacancy_department = serializers.CharField(source='vacancy.department', read_only=True)
    reviewed_by_name = serializers.CharField(source='reviewed_by.get_full_name', read_only=True)

    class Meta:
        model = JobApplication
        fields = [
            'id', 'vacancy', 'vacancy_title', 'vacancy_department', 'applicant', 'applicant_username',
            'applicant_name', 'applicant_phone', 'applicant_email', 'resume',
            'cover_letter', 'status', 'applied_at', 'reviewed_at',
            'reviewed_by', 'reviewed_by_name', 'notes'
        ]
        # the applicant is always the logged-in user; review fields are set by the server
        read_only_fields = ['id', 'applicant', 'applied_at', 'reviewed_at', 'reviewed_by']

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['resume'] = files.url_for(self.context.get('request'), instance.resume)  # signed, expiring link
        # the link has no file ending: say what it is, so the dashboard can show a photo or a PDF in place
        data['resume_type'] = files.content_type(instance.resume.name) if instance.resume else None
        return data

    def validate_resume(self, f):
        if f is None:
            return f
        name = f.name.lower()
        if not name.endswith(RESUME_TYPES):
            raise serializers.ValidationError('Resume must be a PDF, Word file or photo.')
        if f.size > RESUME_MAX_BYTES:
            raise serializers.ValidationError('Resume must be smaller than 5 MB.')
        if name.endswith(('.jpg', '.jpeg', '.png')):
            # a photo of the resume: re-saved smaller, without the GPS position and phone details EXIF can hold
            from .photos import PhotoError, clean_photo
            try:
                return clean_photo(f)
            except PhotoError as e:
                raise serializers.ValidationError(str(e))
        # the file must really be what its name says (a renamed program is refused)
        head = f.read(8)
        f.seek(0)
        if not head.startswith(RESUME_MAGIC[name.rsplit('.', 1)[-1]]):
            raise serializers.ValidationError('This file is not a real PDF or Word document. Please attach it again.')
        return f


class JobVacancySerializer(serializers.ModelSerializer):
    location_name = serializers.CharField(source='location.name', read_only=True)
    posted_by_name = serializers.CharField(source='posted_by.get_full_name', read_only=True)
    applied_count = serializers.SerializerMethodField()
    my_application = serializers.SerializerMethodField()

    class Meta:
        model = JobVacancy
        fields = [
            'id', 'title', 'department', 'location', 'location_name',
            'location_text', 'salary_range', 'eligibility', 'description',
            'deadline', 'posted_at', 'total_positions', 'filled_positions',
            'status', 'posted_by', 'posted_by_name', 'requirements',
            'applied_count', 'my_application', 'created_at', 'updated_at'
        ]
        # applicants' details are never part of a vacancy: staff read them from /job-applications/
        read_only_fields = ['id', 'posted_at', 'posted_by', 'applied_count', 'created_at', 'updated_at']

    def get_applied_count(self, obj):
        n = getattr(obj, 'n_applications', None)  # annotated in list views; counted otherwise
        return n if n is not None else obj.applied_count

    def get_my_application(self, obj):
        mine = self.context.get('my_applications')
        if mine is None:
            return None
        a = mine.get(obj.id)
        return {'id': str(a.id), 'status': a.status, 'applied_at': a.applied_at} if a else None


# ====================== NEWS & ANNOUNCEMENTS ======================

class NewsAttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = NewsAttachment
        fields = ['id', 'file', 'file_type', 'uploaded_at']
        read_only_fields = ['id', 'uploaded_at']


class NewsItemSerializer(serializers.ModelSerializer):
    published_by_name = serializers.CharField(source='published_by.get_full_name', read_only=True)
    location_name = serializers.CharField(source='location.name', read_only=True, default=None)
    attachments = NewsAttachmentSerializer(many=True, read_only=True)
    publishing_authority = serializers.CharField(max_length=200, required=False, allow_blank=True)

    class Meta:
        model = NewsItem
        fields = [
            'id', 'title', 'content', 'category', 'published_at',
            'published_by', 'published_by_name', 'publishing_authority', 'location', 'location_name',
            'target_audience', 'priority', 'is_active', 'views_count',
            'attachments', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'published_at', 'published_by', 'views_count', 'created_at', 'updated_at']


# ====================== GOVERNMENT SCHEMES ======================

class SchemeDocumentSerializer(serializers.ModelSerializer):
    class Meta:
        model = SchemeDocument
        fields = ['id', 'document_name', 'is_mandatory', 'order']
        read_only_fields = ['id']


class SchemeBeneficiarySerializer(AadhaarMaskMixin, serializers.ModelSerializer):
    mask_fields = ('beneficiary_aadhaar',)
    beneficiary_username = serializers.CharField(source='beneficiary.username', read_only=True)
    scheme_name = serializers.CharField(source='scheme.name', read_only=True)
    approved_by_name = serializers.CharField(source='approved_by.get_full_name', read_only=True)

    class Meta:
        model = SchemeBeneficiary
        fields = [
            'id', 'scheme', 'scheme_name', 'beneficiary', 'beneficiary_username',
            'beneficiary_name', 'beneficiary_aadhaar', 'application_date',
            'approval_date', 'status', 'amount_received', 'approved_by',
            'approved_by_name', 'remarks'
        ]
        read_only_fields = ['id', 'application_date', 'approval_date']


class SchemeSerializer(serializers.ModelSerializer):
    required_documents = SchemeDocumentSerializer(many=True, read_only=True)
    is_saved = serializers.SerializerMethodField()
    is_new = serializers.SerializerMethodField()
    document_names = serializers.ListField(
        child=serializers.CharField(max_length=200), write_only=True, required=False,
        help_text='Names of required documents; replaces the current list when sent')

    class Meta:
        model = Scheme
        fields = [
            'id', 'name', 'description', 'eligibility', 'benefits', 'exclusions', 'application_process',
            'department', 'ministry', 'state', 'tags', 'criteria',
            'application_deadline', 'status', 'beneficiary_count', 'total_budget', 'scheme_type',
            'source', 'source_url', 'verified', 'is_saved', 'is_new',
            'required_documents', 'document_names', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'beneficiary_count', 'source', 'created_at', 'updated_at']

    def get_is_saved(self, obj):
        saved = self.context.get('saved_ids')
        if saved is None:
            request = self.context.get('request')
            if not (request and request.user.is_authenticated):
                return False
            return obj.saved_by.filter(user=request.user).exists()
        return obj.id in saved

    def get_is_new(self, obj):
        from .scheme_matching import NEW_FOR_DAYS
        from django.utils import timezone as tz
        return bool(not obj.bulk_imported and obj.created_at and obj.created_at >= tz.now() - tz.timedelta(days=NEW_FOR_DAYS))

    def _save_documents(self, scheme, names):
        if names is None:
            return
        scheme.required_documents.all().delete()
        SchemeDocument.objects.bulk_create([
            SchemeDocument(scheme=scheme, document_name=n, order=i) for i, n in enumerate(names)
        ])

    def create(self, validated_data):
        names = validated_data.pop('document_names', None)
        validated_data.setdefault('source', 'manual')
        if not validated_data.get('criteria'):
            from .scheme_rules import extract_criteria
            validated_data['criteria'] = extract_criteria(
                validated_data.get('tags'), validated_data.get('eligibility', ''), validated_data.get('name', ''))
        scheme = super().create(validated_data)
        self._save_documents(scheme, names)
        return scheme

    def update(self, instance, validated_data):
        names = validated_data.pop('document_names', None)
        text_changed = any(k in validated_data and validated_data[k] != getattr(instance, k) for k in ('eligibility', 'tags', 'name'))
        if text_changed and 'criteria' not in validated_data:
            # keep the alert-matching rules in step with what officials write
            from .scheme_rules import extract_criteria
            validated_data['criteria'] = extract_criteria(
                validated_data.get('tags', instance.tags), validated_data.get('eligibility', instance.eligibility),
                validated_data.get('name', instance.name))
        scheme = super().update(instance, validated_data)
        self._save_documents(scheme, names)
        return scheme


class SchemeCardSerializer(SchemeSerializer):
    """What a scheme list in the app needs: name, short benefit, flags and, for citizens with a profile,
    whether they qualify. Used with GET /schemes/?view=card."""
    required_documents = None
    document_names = None
    benefits = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()

    class Meta(SchemeSerializer.Meta):
        fields = ['id', 'name', 'benefits', 'department', 'ministry', 'state', 'application_deadline', 'verified',
                  'is_saved', 'is_new', 'status']

    def get_benefits(self, obj):
        from .scheme_matching import benefit_summary
        return benefit_summary(obj.benefits or obj.description)

    def get_status(self, obj):
        profile = self.context.get('profile')
        if not profile:
            return None
        from .scheme_matching import evaluate
        return evaluate(obj, profile)[0]


# ====================== BULK COMMUNICATION ======================


class CampaignRecipientSerializer(serializers.ModelSerializer):
    class Meta:
        model = CampaignRecipient
        fields = [
            'id', 'phone_number', 'status', 'attempted_at', 'duration', 'error_message'
        ]
        read_only_fields = ['id', 'attempted_at']


class BulkCallingCampaignSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(source='created_by.get_full_name', read_only=True)
    target_location_name = serializers.CharField(source='target_location.name', read_only=True)
    recipients = CampaignRecipientSerializer(many=True, read_only=True)
    counts = serializers.SerializerMethodField()

    class Meta:
        model = BulkCallingCampaign
        fields = [
            'id', 'name', 'message', 'audio_file', 'scheduled_at', 'status', 'auto_start',
            'completed_calls', 'failed_calls', 'created_by', 'created_by_name',
            'target_location', 'target_location_name', 'recipients', 'counts',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'completed_calls', 'failed_calls', 'created_by', 'created_at', 'updated_at']

    def get_counts(self, obj):
        from django.db.models import Count
        rows = dict(obj.recipients.values_list('status').annotate(n=Count('id')))
        return {'total': sum(rows.values()), 'pending': rows.get('pending', 0), 'success': rows.get('success', 0),
                'failed': rows.get('failed', 0), 'busy': rows.get('busy', 0), 'no_answer': rows.get('no_answer', 0)}


# ====================== ANALYTICS & AUDIT ======================

class DashboardMetricsSerializer(serializers.ModelSerializer):
    location_name = serializers.CharField(source='location.name', read_only=True)

    class Meta:
        model = DashboardMetrics
        fields = [
            'id', 'date', 'location', 'location_name', 'location_type',
            'total_complaints', 'pending_complaints', 'resolved_complaints',
            'escalated_complaints', 'total_documents', 'total_vacancies',
            'total_beneficiaries', 'avg_resolution_time', 'created_at'
        ]
        read_only_fields = ['id', 'created_at']


class UserActivitySerializer(serializers.ModelSerializer):
    user_username = serializers.CharField(source='user.username', read_only=True)

    class Meta:
        model = UserActivity
        fields = [
            'id', 'user', 'user_username', 'action', 'description', 'module',
            'related_content_type', 'related_object_id', 'ip_address',
            'user_agent', 'timestamp'
        ]
        read_only_fields = ['id', 'timestamp']


# ====================== NOTIFICATIONS ======================

class NotificationSerializer(serializers.ModelSerializer):
    recipient_username = serializers.CharField(source='recipient.username', read_only=True)
    # model name of the linked object ('complaint', 'scheme', ...) so clients can open it
    related_type = serializers.CharField(source='related_content_type.model', read_only=True, default=None)

    class Meta:
        model = Notification
        fields = [
            'id', 'recipient', 'recipient_username', 'title', 'message',
            'notification_type', 'is_read', 'related_content_type', 'related_type',
            'related_object_id', 'created_at'
        ]
        read_only_fields = ['id', 'created_at']


# ====================== STATISTICS SERIALIZERS ======================

class ComplaintStatisticsSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    pending = serializers.IntegerField()
    in_progress = serializers.IntegerField()
    resolved = serializers.IntegerField()
    escalated = serializers.IntegerField()
    by_category = serializers.DictField()
    by_priority = serializers.DictField()
    avg_resolution_time = serializers.DecimalField(max_digits=5, decimal_places=2)


class DashboardStatsSerializer(serializers.Serializer):
    total_complaints = serializers.IntegerField()
    pending_complaints = serializers.IntegerField()
    resolved_complaints = serializers.IntegerField()
    escalated_complaints = serializers.IntegerField()
    total_documents = serializers.IntegerField()
    total_vacancies = serializers.IntegerField()
    total_beneficiaries = serializers.IntegerField()
    avg_resolution_time = serializers.CharField()


# ====================== CITIZEN PROFILE / SCHEDULER ======================

from .models import CitizenProfile, SchedulerSetting, SchemeFeed, JobRun, SchemeLead  # noqa: E402


class CitizenProfileSerializer(serializers.ModelSerializer):
    first_name = serializers.CharField(source='user.first_name', required=False, allow_blank=True, max_length=150)
    last_name = serializers.CharField(source='user.last_name', required=False, allow_blank=True, max_length=150)
    # checked with a code at sign-up, so not changed from the profile form
    email = serializers.EmailField(source='user.email', read_only=True)
    email_verified = serializers.BooleanField(source='user.email_verified', read_only=True)
    phone_number = serializers.CharField(source='user.phone_number', read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)
    village = serializers.PrimaryKeyRelatedField(source='user.panchayat', queryset=Location.objects.all(),
                                                 required=False, allow_null=True)
    village_name = serializers.CharField(source='user.panchayat.name', read_only=True, default=None)
    age = serializers.IntegerField(read_only=True)
    completeness = serializers.SerializerMethodField()

    class Meta:
        model = CitizenProfile
        fields = ['username', 'phone_number', 'first_name', 'last_name', 'email', 'email_verified', 'village', 'village_name',
                  'gender', 'date_of_birth', 'age', 'annual_income', 'category', 'occupation', 'residence',
                  'disability', 'bpl', 'state', 'district', 'language',
                  'notify_new_schemes', 'notify_news', 'notify_jobs', 'completeness', 'updated_at']
        read_only_fields = ['updated_at']

    def get_completeness(self, obj):
        keys = ['gender', 'date_of_birth', 'annual_income', 'category', 'occupation', 'residence']
        filled = sum(1 for k in keys if getattr(obj, k) not in (None, ''))
        return round(100 * filled / len(keys))

    def update(self, instance, validated_data):
        user_data = validated_data.pop('user', {})
        for k, v in user_data.items():
            setattr(instance.user, k, v)
        if user_data:
            instance.user.save()
        return super().update(instance, validated_data)


class SchedulerSettingSerializer(serializers.ModelSerializer):
    updated_by_name = serializers.CharField(source='updated_by.get_full_name', read_only=True, default=None)

    class Meta:
        model = SchedulerSetting
        fields = ['scheme_sync_enabled', 'scheme_sync_interval_minutes', 'notify_new_schemes',
                  'sla_interval_minutes', 'reminders_enabled', 'quiet_hours_start', 'quiet_hours_end',
                  'updated_at', 'updated_by_name']
        read_only_fields = ['updated_at', 'updated_by_name']

    def validate_scheme_sync_interval_minutes(self, v):
        if not 5 <= v <= 1440:
            raise serializers.ValidationError('Choose between 5 minutes and 24 hours (1440).')
        return v

    def validate_sla_interval_minutes(self, v):
        if not 5 <= v <= 240:
            raise serializers.ValidationError('Choose between 5 and 240 minutes.')
        return v


class SchemeFeedSerializer(serializers.ModelSerializer):
    class Meta:
        model = SchemeFeed
        fields = ['id', 'name', 'kind', 'source_type', 'url', 'headers', 'keywords', 'enabled', 'trusted',
                  'last_synced_at', 'last_status', 'created_at']
        read_only_fields = ['id', 'last_synced_at', 'last_status', 'created_at']
        extra_kwargs = {'headers': {'write_only': True}}  # may hold API keys

    def validate(self, attrs):
        kind = attrs.get('kind', getattr(self.instance, 'kind', None))
        url = attrs.get('url', getattr(self.instance, 'url', ''))
        if kind in ('json', 'rss') and not str(url).startswith(('https://', 'http://')):
            raise serializers.ValidationError({'url': 'This feed needs a full http(s) URL.'})
        if kind == 'hf_dataset' and '/' not in str(url):
            raise serializers.ValidationError({'url': 'Use the dataset id, e.g. shrijayan/gov_myscheme.'})
        return attrs


class JobRunSerializer(serializers.ModelSerializer):
    job_label = serializers.CharField(source='get_job_display', read_only=True)

    class Meta:
        model = JobRun
        fields = ['id', 'job', 'job_label', 'trigger', 'status', 'stats', 'message', 'started_at', 'finished_at']



class SchemeLeadSerializer(serializers.ModelSerializer):
    feed_name = serializers.CharField(source='feed.name', read_only=True)
    source_type = serializers.CharField(source='feed.source_type', read_only=True)
    reviewed_by_name = serializers.CharField(source='reviewed_by.get_full_name', read_only=True, default=None)
    scheme_name = serializers.CharField(source='scheme.name', read_only=True, default=None)

    class Meta:
        model = SchemeLead
        fields = ['id', 'feed', 'feed_name', 'source_type', 'title', 'summary', 'link', 'published_at',
                  'matched_keywords', 'score', 'status', 'scheme', 'scheme_name', 'reviewed_by_name', 'reviewed_at',
                  'created_at']
        read_only_fields = fields
