from rest_framework import viewsets, status, filters
from rest_framework.permissions import SAFE_METHODS
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.decorators import (
    action, api_view, authentication_classes, parser_classes, permission_classes, renderer_classes, throttle_classes,
)
from rest_framework.renderers import JSONRenderer
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import MultiPartParser, FormParser
from django_filters.rest_framework import DjangoFilterBackend
from django.db import models
from django.shortcuts import get_object_or_404
from django.db.models import Count, Avg, Q, F
from django.utils import timezone
import uuid
from datetime import timedelta
from .models import (
    User, Location, Complaint, ComplaintAttachment, ComplaintHistory,
    IssuedDocument, DocumentVerification, JobVacancy, JobApplication,
    NewsItem, NewsAttachment, Scheme, SchemeDocument, SchemeBeneficiary,
    BulkCallingCampaign, CampaignRecipient, DashboardMetrics,
    UserActivity, Notification
)
from .serializers import (
    UserSerializer, UserRegistrationSerializer, LocationSerializer,
    ComplaintSerializer, ComplaintCreateSerializer, ComplaintUpdateSerializer,
    ComplaintAttachmentSerializer, ComplaintHistorySerializer,
    IssuedDocumentSerializer, DocumentVerificationSerializer,
    JobVacancySerializer, JobApplicationSerializer,
    NewsItemSerializer, NewsAttachmentSerializer,
    SchemeSerializer, SchemeCardSerializer, SchemeDocumentSerializer, SchemeBeneficiarySerializer,
    BulkCallingCampaignSerializer, CampaignRecipientSerializer,
    DashboardMetricsSerializer, UserActivitySerializer,
    NotificationSerializer, ComplaintStatisticsSerializer,
    DashboardStatsSerializer
)
from rest_framework_simplejwt.views import TokenObtainPairView
from .serializers import CustomTokenObtainPairSerializer
from .twilio_service import twilio_service
from .scheme_rules import check_scheme
from .notifications import notify
from . import complaint_ai, ivr
from .documents import issue_document
from .idempotency import replay_or_run
from .calling import extract_phone_numbers, start_campaign, provider_mode, normalize_phone, place_call
import re
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from .models import DeviceToken, CallLog
from .permissions import IsStaffRole, IsStaffOrReadOnly, IsStaffOrOwnerCreate, is_admin, IsZPAdmin, IsZPAdminOrStaffReadOnly
from .scheme_matching import rank_schemes, schemes_for_state
from . import translation
from .translation import Localized
from .notifications import alert_zilla_parishad, notify_bulk
from .models import CitizenProfile, SavedScheme, SchedulerSetting, SchemeFeed, JobRun, SchemeLead
from .serializers import CitizenProfileSerializer, SchedulerSettingSerializer, SchemeFeedSerializer, JobRunSerializer, SchemeLeadSerializer
from rest_framework import mixins
import logging

class AuthThrottle(AnonRateThrottle):
    """Slows down password guessing / mass sign-ups from one address."""
    scope = 'auth'


class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer
    throttle_classes = [AuthThrottle]

# ====================== PAGINATION ======================

class StandardResultsSetPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 500  # dashboards load whole lists (e.g. all complaints of a district)


# ====================== USER MANAGEMENT ======================

class UserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.all()
    serializer_class = UserSerializer
    permission_classes = [IsStaffRole]

    def get_permissions(self):
        if self.action == 'register':
            return [AllowAny()]
        if self.action in ('me', 'retrieve', 'update', 'partial_update'):
            # queryset is scoped to the caller's own record for non-staff
            return [IsAuthenticated()]
        return super().get_permissions()

    def perform_update(self, serializer):
        if is_admin(self.request.user):
            serializer.save()
        else:
            # citizens may edit their profile but never their role/status/panchayat
            serializer.save(role=self.request.user.role, is_active=True, panchayat=self.request.user.panchayat)

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        # citizens (and anyone reaching here via /me/<id>) can only see themselves
        if not is_admin(user):
            qs = qs.filter(pk=user.pk)
        return qs
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['role', 'is_active', 'panchayat']
    search_fields = ['username', 'email', 'first_name', 'last_name', 'phone_number']
    ordering_fields = ['created_at', 'username']

    @action(detail=False, methods=['get'])
    def me(self, request):
        serializer = self.get_serializer(request.user)
        return Response(serializer.data)

    @action(detail=False, methods=['post'], permission_classes=[AllowAny],
            throttle_classes=[AuthThrottle])
    def register(self, request):
        """App sign-up. Needs `email_code`, the code POST /api/auth/signup/code/ emailed to `email`."""
        from django.db import IntegrityError, transaction
        from .accounts import signup_code_problem, use_up_signup_codes
        serializer = UserRegistrationSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        email = serializer.validated_data['email']
        problem = signup_code_problem(email, request.data.get('email_code'))
        if problem:
            return problem
        try:
            with transaction.atomic():
                serializer.save(email_verified=True)
        except IntegrityError:  # the same number signed up a moment ago
            return Response({'phone_number': ['This mobile number is already registered.']}, status=status.HTTP_400_BAD_REQUEST)
        use_up_signup_codes(email)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class LocationViewSet(viewsets.ModelViewSet):
    queryset = Location.objects.all()
    serializer_class = LocationSerializer
    permission_classes = [IsStaffOrReadOnly]
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['type', 'district', 'taluka', 'is_urban']
    search_fields = ['name', 'panchayat_name']

    @action(detail=False, methods=['get'])
    def hierarchy(self, request):
        """Get location hierarchy (districts -> talukas -> villages)"""
        root_locations = Location.objects.filter(parent_location__isnull=True)
        serializer = self.get_serializer(root_locations, many=True)
        return Response(serializer.data)


# ====================== COMPLAINT MANAGEMENT ======================
logger = logging.getLogger(__name__)

class SuggestThrottle(UserRateThrottle):
    scope = 'suggest'


def _complaint_lookup(value):
    """A complaint is addressed by its id or its ticket number (filing one only returns the ticket)."""
    try:
        return {'pk': uuid.UUID(str(value))}
    except ValueError:
        return {'ticket_number': str(value)}


def complaint_created(instance, actor):
    """Everything that follows a new complaint, from the app or the phone line: AI triage, the activity log and an
    alert to the office that handles it."""
    from django.contrib.contenttypes.models import ContentType
    complaint_ai.triage_new_complaint(instance)
    UserActivity.objects.create(
        user=actor, action='Created Complaint', description=f"Created complaint {instance.ticket_number}",
        module='complaints', related_content_type=ContentType.objects.get_for_model(Complaint),
        related_object_id=instance.id)
    staff = User.objects.filter(role='gram_panchayat_admin', panchayat=instance.location, is_active=True) \
        if not instance.is_urban else User.objects.filter(role='zilla_parishad_admin', is_active=True)
    if not instance.is_urban and not staff.exists():
        # nobody at the village's Gram Panchayat can see it yet: the Zilla Parishad takes it from the start
        instance.escalated_to = 'zilla_parishad'
        instance.escalation_reason = f'No Gram Panchayat login for {instance.location.name} yet.'
        instance.save(update_fields=['escalated_to', 'escalation_reason', 'updated_at'])
        alert_zilla_parishad(instance, f"New complaint {instance.ticket_number} (no panchayat login)",
                             f"{instance.location.name} has no Gram Panchayat login, so this complaint comes to you: "
                             f"{instance.get_category_display()} - {instance.title[:120]}")
        return
    notify_bulk([{'user': u, 'title': f"New complaint {instance.ticket_number}",
                  'message': f"{instance.get_category_display()} - {instance.title[:120]}",
                  'type': 'complaint_update', 'obj': instance} for u in staff], push=False)


class ComplaintViewSet(Localized, viewsets.ModelViewSet):
    queryset = Complaint.objects.all()
    localized_fields = translation.COMPLAINT_FIELDS  # officials' replies; the citizen's own words stay as written
    permission_classes = [IsStaffOrOwnerCreate]
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['status', 'category', 'priority', 'location', 'is_urban', 'escalated_to']
    search_fields = ['ticket_number', 'title', 'description', 'citizen_name']
    ordering_fields = ['created_at', 'updated_at', 'priority']

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        instance = serializer.instance
        complaint_created(instance, request.user)
        headers = self.get_success_headers(serializer.data)
        return Response(
            {'complaint_id': instance.ticket_number},
            status=status.HTTP_201_CREATED,
            headers=headers
        )

    def get_serializer_class(self):
        if self.action == 'create':
            return ComplaintCreateSerializer
        elif self.action in ['update', 'partial_update']:
            return ComplaintUpdateSerializer
        return ComplaintSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user

        # Filter based on user role
        if user.role == 'citizen':
            queryset = queryset.filter(citizen=user)
        elif user.role == 'gram_panchayat_admin':
            # Filter by the panchayat location directly
            if user.panchayat:
                # its village's complaints, including those now with the Zilla Parishad (to follow, not to change:
                # see get_object)
                queryset = queryset.filter(location=user.panchayat, is_urban=False)
            else:
                # If user has no panchayat assigned, return empty queryset
                queryset = queryset.none()
        elif user.role == 'zilla_parishad_admin':
            # ?scope=district: read-only oversight of every Gram Panchayat's complaints (dashboard, map)
            if not (self.request.query_params.get('scope') == 'district' and self.request.method in SAFE_METHODS):
                # what the ZP itself handles: urban complaints and those escalated by Gram Panchayats
                queryset = queryset.filter(
                    models.Q(is_urban=True) | models.Q(escalated_to='zilla_parishad')
                )

        return queryset.select_related('location', 'citizen', 'assigned_to', 'duplicate_of') \
            .prefetch_related('attachments', 'history__changed_by', 'duplicates')

    def get_object(self):
        lookup = _complaint_lookup(self.kwargs.get('pk', ''))
        obj = get_object_or_404(self.filter_queryset(self.get_queryset()), **lookup)
        self.check_object_permissions(self.request, obj)
        user = self.request.user
        if (self.request.method not in SAFE_METHODS and user.role == 'gram_panchayat_admin'
                and obj.escalated_to == 'zilla_parishad'):
            raise PermissionDenied('This complaint is with the Zilla Parishad now. You can follow it here.')
        return obj

    def perform_update(self, serializer):
        old_instance = self.get_object()
        instance = serializer.save()
        changed, notes = [], []
        if old_instance.category != instance.category:
            instance.category_confirmed = True  # an official corrected it: the model learns from this
            changed.append('category_confirmed')
            notes.append(f'Category changed from {old_instance.get_category_display()} to {instance.get_category_display()}')
        if old_instance.priority != instance.priority:
            instance.due_at = instance.compute_due_at(instance.created_at)
            changed.append('due_at')
            notes.append(f'Priority changed from {old_instance.priority} to {instance.priority}; '
                         f'new deadline {timezone.localtime(instance.due_at):%d %b %H:%M}')
        if changed:
            instance.save(update_fields=changed + ['updated_at'])
        if notes:
            ComplaintHistory.objects.create(complaint=instance, changed_by=self.request.user, old_status=old_instance.status,
                                            new_status=old_instance.status, comments='. '.join(notes) + '.')

        # Create history entry if status changed
        if old_instance.status != instance.status:
            ComplaintHistory.objects.create(
                complaint=instance,
                changed_by=self.request.user,
                old_status=old_instance.status,
                new_status=instance.status,
                comments=self.request.data.get('comments', '')
            )
            ivr.tell_citizen(instance, 'Complaint update',
                             f"Your complaint {instance.ticket_number} is now: {instance.get_status_display()}.")

        # Log activity
        UserActivity.objects.create(
            user=self.request.user,
            action='Updated Complaint',
            description=f"Updated complaint {instance.ticket_number}",
            module='complaints',
            related_content_type=self.get_content_type(),
            related_object_id=instance.id
        )

    @action(detail=True, methods=['post'], permission_classes=[IsStaffRole])
    def escalate(self, request, pk=None):
        complaint = self.get_object()
        old_status = complaint.status

        complaint.status = 'escalated'
        complaint.escalated_to = 'zilla_parishad'
        complaint.escalation_reason = request.data.get('reason', '')
        complaint.save()

        # Create history
        ComplaintHistory.objects.create(
            complaint=complaint,
            changed_by=request.user,
            old_status=old_status,
            new_status='escalated',
            comments=f"Escalated to Zilla Parishad: {complaint.escalation_reason}"
        )
        ivr.tell_citizen(complaint, 'Complaint escalated',
                         f"Your complaint {complaint.ticket_number} has been escalated to the Zilla Parishad.")
        office = (request.user.panchayat.panchayat_name or request.user.panchayat.name) if request.user.panchayat else request.user.username
        alert_zilla_parishad(complaint, f"Escalated: {complaint.ticket_number}",
                             f"{office} escalated {complaint.title[:120]}"
                             + (f". Reason: {complaint.escalation_reason[:200]}" if complaint.escalation_reason else '.'))

        # Log activity
        UserActivity.objects.create(
            user=request.user,
            action='Escalated Complaint',
            description=f"Escalated complaint {complaint.ticket_number} to Zilla Parishad",
            module='complaints',
            related_content_type=self.get_content_type(),
            related_object_id=complaint.id
        )

        serializer = self.get_serializer(complaint)
        return Response(serializer.data)

    @action(detail=False, methods=['post'], permission_classes=[IsAuthenticated], throttle_classes=[SuggestThrottle])
    def suggest(self, request):
        """While a citizen types: likely category and urgency, and open complaints about the same problem nearby."""
        location = request.data.get('location') or getattr(request.user, 'panchayat_id', None)
        text = f"{request.data.get('title', '')}. {request.data.get('description', '')}".strip('. ')
        return Response(complaint_ai.suggest(text, location, request.user))

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated])
    def support(self, request, pk=None):
        """'This affects me too' - adds weight to an existing complaint instead of filing a duplicate."""
        complaint = get_object_or_404(Complaint, **_complaint_lookup(pk))  # not limited to the caller's own complaints
        try:
            created, root = complaint_ai.add_support(complaint, request.user)
        except ValueError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'ticket_number': root.ticket_number, 'status': root.status, 'priority': root.priority,
                         'reports': complaint_ai.reports_count(root), 'already_supported': not created})

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated], parser_classes=[MultiPartParser, FormParser])
    def photos(self, request, pk=None):
        """Attach a photo of the problem (the citizen who filed it, or the office handling it). A retry of the same
        upload (same X-Idempotency-Key) gets the first answer back instead of a second copy."""
        complaint = self.get_object()  # citizens can only reach their own complaints
        return replay_or_run(request, f'complaint-photo:{complaint.pk}', lambda: self._add_photo(request, complaint))

    def _add_photo(self, request, complaint):
        from .photos import PHOTOS_PER_COMPLAINT, PhotoError, clean_photo
        if complaint.status == 'resolved':
            return Response({'error': 'This complaint is already resolved.'}, status=status.HTTP_400_BAD_REQUEST)
        if complaint.attachments.count() >= PHOTOS_PER_COMPLAINT:
            return Response({'error': f'A complaint can have at most {PHOTOS_PER_COMPLAINT} photos.'},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            content = clean_photo(request.FILES.get('file'))
        except PhotoError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        att = ComplaintAttachment(complaint=complaint, file_type='image/jpeg')
        att.file.save(content.name, content, save=True)
        return Response(ComplaintAttachmentSerializer(att, context={'request': request}).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], permission_classes=[IsStaffRole])
    def resolve(self, request, pk=None):
        complaint = self.get_object()
        old_status = complaint.status

        resolution_notes = request.data.get('resolution_notes', '')
        if not resolution_notes:
            return Response(
                {'error': 'Resolution notes are required'},
                status=status.HTTP_400_BAD_REQUEST
            )

        complaint.status = 'resolved'
        complaint.resolution_notes = resolution_notes
        complaint.resolved_at = timezone.now()
        complaint.category_confirmed = True  # resolved under this category: a trustworthy training label
        complaint.save()
        complaint_ai.share_resolution(complaint, resolution_notes, request.user)

        # Create history
        ComplaintHistory.objects.create(
            complaint=complaint,
            changed_by=request.user,
            old_status=old_status,
            new_status='resolved',
            comments=complaint.resolution_notes
        )

        # Notify the citizen (in-app + push)
        try:
            ivr.tell_citizen(complaint, 'Complaint resolved',
                             f"Your complaint {complaint.ticket_number} has been resolved. Please tell us how we did.")
        except Exception as e:
            logger.error(f"Failed to create notification: {str(e)}")

        # Log activity
        UserActivity.objects.create(
            user=request.user,
            action='Resolved Complaint',
            description=f"Resolved complaint {complaint.ticket_number}",
            module='complaints',
            related_content_type=self.get_content_type(),
            related_object_id=complaint.id
        )

        # Voice call to the citizen (real via Twilio when configured, otherwise logged as simulated)
        english = (f"Hello! This is an update from the District Administration. Your complaint number "
                   f"{complaint.ticket_number} regarding {complaint.title} has been resolved. Thank you for your patience.")
        log = place_call(complaint.citizen_phone, english, complaint=complaint)
        call_status = {
            'initiated': log.status != 'failed' and log.provider == 'twilio',
            'call_sid': log.provider_sid or None,
            'provider': log.provider,
            'message': ('Voice call initiated to citizen' if log.provider == 'twilio' and log.status != 'failed'
                        else (log.error or 'Voice call not placed')),
        }

        response_data = self.get_serializer(complaint).data
        response_data['call_status'] = call_status
        return Response(response_data)

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated])
    def feedback(self, request, pk=None):
        """Citizen rates a resolved complaint (1-5)."""
        complaint = self.get_object()
        if complaint.citizen_id != request.user.id:
            return Response({'error': 'Only the citizen who filed this complaint can rate it'}, status=status.HTTP_403_FORBIDDEN)
        if complaint.status != 'resolved':
            return Response({'error': 'You can rate a complaint once it is resolved'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            rating = int(request.data.get('rating'))
        except (TypeError, ValueError):
            rating = 0
        if not 1 <= rating <= 5:
            return Response({'error': 'rating must be between 1 and 5'}, status=status.HTTP_400_BAD_REQUEST)
        complaint.feedback_rating = rating
        complaint.feedback_text = str(request.data.get('comment', ''))[:1000]
        complaint.save(update_fields=['feedback_rating', 'feedback_text', 'updated_at'])
        return Response(self.get_serializer(complaint).data)

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated])
    def reopen(self, request, pk=None):
        """Citizen says the problem is not fixed. Allowed for 14 days after resolution."""
        complaint = self.get_object()
        if complaint.citizen_id != request.user.id:
            return Response({'error': 'Only the citizen who filed this complaint can reopen it'}, status=status.HTTP_403_FORBIDDEN)
        if complaint.status != 'resolved':
            return Response({'error': 'Only resolved complaints can be reopened'}, status=status.HTTP_400_BAD_REQUEST)
        if complaint.resolved_at and timezone.now() - complaint.resolved_at > timedelta(days=14):
            return Response({'error': 'This complaint was resolved more than 14 days ago. Please file a new complaint.'},
                            status=status.HTTP_400_BAD_REQUEST)
        reason = str(request.data.get('reason', '')).strip()[:1000]
        if not reason:
            return Response({'error': 'Please tell us what is still wrong'}, status=status.HTTP_400_BAD_REQUEST)
        complaint.status = 'pending'
        complaint.resolved_at = None
        complaint.reopened_count += 1
        complaint.auto_escalated = False
        complaint.due_at = complaint.compute_due_at()
        complaint.save()
        ComplaintHistory.objects.create(complaint=complaint, changed_by=request.user, old_status='resolved',
                                        new_status='pending', comments=f"Reopened by citizen: {reason}")
        return Response(self.get_serializer(complaint).data)

    @action(detail=False, methods=['get'])
    def statistics(self, request):
        """Get complaint statistics"""
        queryset = self.get_queryset()

        stats = {
            'total': queryset.count(),
            'pending': queryset.filter(status='pending').count(),
            'in_progress': queryset.filter(status='in_progress').count(),
            'resolved': queryset.filter(status='resolved').count(),
            'escalated': queryset.filter(status='escalated').count(),
            'by_category': dict(queryset.values('category').annotate(count=Count('id')).values_list('category', 'count')),
            'by_priority': dict(queryset.values('priority').annotate(count=Count('id')).values_list('priority', 'count')),
        }

        # Calculate average resolution time
        resolved = queryset.filter(status='resolved', resolved_at__isnull=False)
        if resolved.exists():
            avg_time = resolved.annotate(
                resolution_time=F('resolved_at') - F('created_at')
            ).aggregate(avg=Avg('resolution_time'))['avg']
            stats['avg_resolution_time'] = avg_time.days if avg_time else 0
        else:
            stats['avg_resolution_time'] = 0

        serializer = ComplaintStatisticsSerializer(stats)
        return Response(serializer.data)

    def get_content_type(self):
        from django.contrib.contenttypes.models import ContentType
        return ContentType.objects.get_for_model(Complaint)


class ComplaintAttachmentViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only list; photos are added with POST /complaints/{id or ticket}/photos/."""
    queryset = ComplaintAttachment.objects.all()
    serializer_class = ComplaintAttachmentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if not is_admin(user):
            qs = qs.filter(complaint__citizen=user)
        return qs


# ====================== DOCUMENT MANAGEMENT ======================

class IssuedDocumentViewSet(viewsets.ModelViewSet):
    queryset = IssuedDocument.objects.all()
    serializer_class = IssuedDocumentSerializer
    permission_classes = [IsStaffOrReadOnly]
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['document_type', 'status', 'issuing_authority']
    search_fields = ['citizen_name', 'blockchain_hash']
    ordering_fields = ['issued_at']

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user

        if user.role == 'citizen':
            queryset = queryset.filter(citizen=user)

        return queryset.select_related('citizen', 'issued_by', 'issuing_authority')

    @action(detail=False, methods=['post'], permission_classes=[IsStaffRole])
    def issue(self, request):
        """Issue a signed certificate PDF to a registered citizen.

        Body: document_type, citizen (user id) OR citizen_phone, citizen_aadhaar, [citizen_name],
              [details: {..}], [expires_at: ISO date], [location: id of issuing panchayat]
        """
        data = request.data
        doc_type = data.get('document_type')
        if doc_type not in dict(IssuedDocument.DOCUMENT_TYPE_CHOICES):
            return Response({'error': 'document_type must be one of: ' + ', '.join(dict(IssuedDocument.DOCUMENT_TYPE_CHOICES))},
                            status=status.HTTP_400_BAD_REQUEST)
        citizen = None
        if data.get('citizen'):
            citizen = User.objects.filter(pk=data['citizen']).first()
        elif data.get('citizen_phone'):
            number = normalize_phone(data['citizen_phone'])
            # an officer may have an account with the same number; certificates go to the citizen account
            citizen = User.objects.filter(phone_number=number, role='citizen').first() if number else None
        if not citizen:
            return Response({'error': 'The citizen must have a registered account (give citizen id or citizen_phone)'},
                            status=status.HTTP_400_BAD_REQUEST)
        aadhaar = str(data.get('citizen_aadhaar', '')).replace(' ', '')
        if not aadhaar.isdigit() or len(aadhaar) != 12:
            return Response({'error': 'citizen_aadhaar must be 12 digits'}, status=status.HTTP_400_BAD_REQUEST)
        authority = (Location.objects.filter(pk=data.get('location')).first() if data.get('location') else None) \
            or request.user.panchayat or Location.objects.first()
        if not authority:
            return Response({'error': 'No issuing location available'}, status=status.HTTP_400_BAD_REQUEST)
        expires_at = None
        if data.get('expires_at'):
            from django.utils.dateparse import parse_datetime, parse_date
            expires_at = parse_datetime(str(data['expires_at']))
            if expires_at is None and parse_date(str(data['expires_at'])):
                expires_at = timezone.make_aware(timezone.datetime.combine(parse_date(str(data['expires_at'])), timezone.datetime.min.time()))
            if expires_at is None:
                return Response({'error': 'expires_at is not a valid date'}, status=status.HTTP_400_BAD_REQUEST)
        details = data.get('details') if isinstance(data.get('details'), dict) else {}
        doc = issue_document(
            doc_type=doc_type, citizen=citizen, issued_by=request.user, authority=authority,
            holder_name=data.get('citizen_name') or citizen.get_full_name() or citizen.username,
            aadhaar=aadhaar, details=details, expires_at=expires_at)
        notify(citizen, 'Your document is ready', f"Your {doc.get_document_type_display()} has been issued.", 'document_ready', doc)
        out = IssuedDocumentSerializer(doc, context={'request': request}).data
        out['verify_url'] = doc.metadata.get('verify_url')
        return Response(out, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], permission_classes=[IsStaffRole])
    def revoke(self, request, pk=None):
        """Cancel a certificate. The next `anchor` job run also records the revocation on the blockchain."""
        doc = self.get_object()
        doc.status = 'revoked'
        doc.metadata = {**doc.metadata, 'revoked_reason': str(request.data.get('reason', ''))[:300]}
        doc.save()
        return Response(IssuedDocumentSerializer(doc, context={'request': request}).data)

    @action(detail=True, methods=['get'])
    def credential(self, request, pk=None):
        """The signed credential (W3C VC JSON) for the holder or an official to keep or share; anyone can check it
        with the issuer's public key at /api/verify/issuer/. Older certificates get theirs on first request."""
        from .documents import ensure_credential
        doc = self.get_object()
        if ensure_credential(doc) is None:
            return Response({'error': 'This certificate record was changed and cannot be signed.'}, status=status.HTTP_409_CONFLICT)
        return Response(doc.metadata['credential'])

    @action(detail=True, methods=['post'])
    def verify(self, request, pk=None):
        document = self.get_object()

        # Create verification record
        verification = DocumentVerification.objects.create(
            document=document,
            verified_by=request.user,
            verification_method=request.data.get('method', 'manual'),
            ip_address=self.get_client_ip(request),
            result='valid' if document.status == 'active' else 'invalid'
        )

        # Update verification count
        document.verification_count += 1
        document.save()

        serializer = DocumentVerificationSerializer(verification)
        return Response(serializer.data)

    @action(detail=False, methods=['post'], permission_classes=[IsAuthenticated])
    def verify_by_hash(self, request):
        """Verify document by blockchain hash"""
        blockchain_hash = request.data.get('hash')

        try:
            document = IssuedDocument.objects.get(blockchain_hash=blockchain_hash)

            # Create verification record
            verification = DocumentVerification.objects.create(
                document=document,
                verification_method='blockchain',
                ip_address=self.get_client_ip(request),
                result='valid' if document.status == 'active' else 'expired'
            )

            document.verification_count += 1
            document.save()

            return Response({
                'valid': document.status == 'active',
                'document': IssuedDocumentSerializer(document).data,
                'verification': DocumentVerificationSerializer(verification).data
            })
        except IssuedDocument.DoesNotExist:
            return Response({
                'valid': False,
                'message': 'Document not found'
            }, status=status.HTTP_404_NOT_FOUND)

    def get_client_ip(self, request):
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0]
        else:
            ip = request.META.get('REMOTE_ADDR')
        return ip


# ====================== EMPLOYMENT ======================

class JobVacancyViewSet(Localized, viewsets.ModelViewSet):
    queryset = JobVacancy.objects.all()
    localized_fields = translation.JOB_FIELDS
    serializer_class = JobVacancySerializer
    permission_classes = [IsStaffOrReadOnly]
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['status', 'department', 'location']
    search_fields = ['title', 'description']
    ordering_fields = ['posted_at', 'deadline']

    def get_queryset(self):
        queryset = super().get_queryset()

        # citizens see open vacancies, plus any they already applied to (so they can follow the result)
        if self.request.user.role == 'citizen':
            queryset = queryset.filter(models.Q(status='open', deadline__gte=timezone.now())
                                       | models.Q(applications__applicant=self.request.user)).distinct()

        return queryset.select_related('location', 'posted_by').annotate(n_applications=Count('applications', distinct=True))

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        user = self.request.user
        if user.is_authenticated and not is_admin(user):
            ctx['my_applications'] = {a.vacancy_id: a for a in JobApplication.objects.filter(applicant=user)}
        return ctx

    def perform_create(self, serializer):
        job = serializer.save(posted_by=self.request.user)
        if job.status != 'open':
            return
        seekers = User.objects.filter(role='citizen', is_active=True, profile__notify_jobs=True,
                                      profile__occupation__in=['unemployed', 'student', 'worker', 'other'])
        if job.location and job.location.taluka:
            seekers = seekers.filter(panchayat__taluka=job.location.taluka)
        notify_bulk([{'user': u, 'title': f"New job near you: {job.title[:70]}",
                      'message': f"{job.department} - {job.location_text}. Last date {timezone.localtime(job.deadline):%d %b %Y}.",
                      'type': 'job_alert', 'obj': job} for u in seekers])

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated])
    def apply(self, request, pk=None):
        # looked up directly (not via the citizen's open-only list) so an expired post gets a clear message
        vacancy = get_object_or_404(JobVacancy, pk=pk)
        # a retry of the same application (same X-Idempotency-Key) gets the first answer back
        return replay_or_run(request, f'job-apply:{vacancy.pk}', lambda: self._apply(request, vacancy))

    def _apply(self, request, vacancy):
        user = request.user
        if vacancy.status != 'open' or vacancy.deadline < timezone.now():
            return Response({'error': 'This vacancy is no longer accepting applications'}, status=status.HTTP_400_BAD_REQUEST)
        if JobApplication.objects.filter(vacancy=vacancy, applicant=user).exists():
            return Response({'error': 'You have already applied for this vacancy'}, status=status.HTTP_400_BAD_REQUEST)

        data = {
            'vacancy': vacancy.id,
            'applicant_name': (request.data.get('applicant_name') or user.get_full_name() or user.username)[:200],
            'applicant_phone': request.data.get('applicant_phone') or user.phone_number or '',
            'applicant_email': request.data.get('applicant_email') or user.email or '',
            'cover_letter': request.data.get('cover_letter', ''),
        }
        if request.FILES.get('resume'):
            data['resume'] = request.FILES['resume']
        serializer = JobApplicationSerializer(data=data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        application = serializer.save(applicant=user)
        if vacancy.posted_by_id:
            notify(vacancy.posted_by, f"New application: {vacancy.title[:60]}",
                   f"{application.applicant_name} applied.", 'job_alert', application, push=False)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class JobApplicationViewSet(Localized, viewsets.ModelViewSet):
    queryset = JobApplication.objects.all()
    localized_fields = ('vacancy_title', 'vacancy_department')
    serializer_class = JobApplicationSerializer
    permission_classes = [IsStaffOrOwnerCreate]
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['status', 'vacancy']
    ordering_fields = ['applied_at']

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user

        if user.role == 'citizen':
            queryset = queryset.filter(applicant=user)

        return queryset.select_related('vacancy', 'applicant', 'reviewed_by')

    APPLICANT_MESSAGES = {
        'under_review': 'The office is reviewing your application for {title}.',
        'shortlisted': 'Good news: you are shortlisted for {title}. The office will contact you with the next steps.',
        'selected': 'Congratulations! You have been selected for {title}. The office will contact you.',
        'rejected': 'Your application for {title} was not selected this time. Keep an eye on new vacancies in the app.',
    }

    def perform_create(self, serializer):
        vacancy = serializer.validated_data['vacancy']
        if JobApplication.objects.filter(vacancy=vacancy, applicant=self.request.user).exists():
            raise ValidationError({'error': 'You have already applied for this vacancy'})
        serializer.save(applicant=self.request.user)

    def perform_update(self, serializer):
        before = serializer.instance.status
        application = serializer.save()
        if application.status == before:
            return
        application.reviewed_by, application.reviewed_at = self.request.user, timezone.now()
        application.save(update_fields=['reviewed_by', 'reviewed_at'])
        vacancy = application.vacancy
        vacancy.filled_positions = vacancy.applications.filter(status='selected').count()
        if vacancy.filled_positions >= vacancy.total_positions and vacancy.status == 'open':
            vacancy.status = 'filled'
        vacancy.save(update_fields=['filled_positions', 'status', 'updated_at'])
        text = self.APPLICANT_MESSAGES.get(application.status)
        if text:
            notify(application.applicant, f"Job application: {application.get_status_display()}",
                   text.format(title=vacancy.title[:80]), 'job_alert', application)


# ====================== NEWS & ANNOUNCEMENTS ======================

class NewsItemViewSet(Localized, viewsets.ModelViewSet):
    queryset = NewsItem.objects.all()
    localized_fields = translation.NEWS_FIELDS
    serializer_class = NewsItemSerializer
    permission_classes = [IsStaffOrReadOnly]
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['category', 'target_audience', 'priority', 'is_active']
    search_fields = ['title', 'content']
    ordering_fields = ['published_at', 'priority']

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if not is_admin(user):
            queryset = queryset.filter(is_active=True)  # hidden notices stay visible to officials so they can bring them back

        if user.role == 'gram_panchayat_admin':
            # district-wide rural notices plus this village's own; never other villages' local notices
            queryset = queryset.filter(Q(target_audience__in=['all', 'gram_panchayat'])) \
                .filter(Q(location__isnull=True) | Q(location=user.panchayat))
        elif user.role == 'zilla_parishad_admin':
            pass  # the district office sees everything it and the panchayats publish
        elif user.role == 'citizen':
            queryset = queryset.filter(Q(location__isnull=True) | Q(location=user.panchayat))

        return queryset.select_related('published_by', 'location')

    def perform_create(self, serializer):
        user = self.request.user
        extra = {'published_by': user}
        if user.role == 'gram_panchayat_admin' and user.panchayat:
            # a Gram Panchayat publishes for its own village
            extra.update(location=user.panchayat, target_audience='gram_panchayat')
        if not serializer.validated_data.get('publishing_authority'):
            extra['publishing_authority'] = (f"{user.panchayat.name} Gram Panchayat" if user.role == 'gram_panchayat_admin' and user.panchayat
                                             else 'Zilla Parishad, Pune')
        item = serializer.save(**extra)
        if item.priority in ('important', 'urgent') and item.is_active:
            citizens = User.objects.filter(role='citizen', is_active=True).exclude(profile__notify_news=False)
            if item.location_id:
                citizens = citizens.filter(panchayat_id=item.location_id)
            elif item.target_audience == 'gram_panchayat':
                citizens = citizens.exclude(profile__residence='urban')
            elif item.target_audience == 'urban':
                citizens = citizens.filter(profile__residence='urban')
            label = 'Urgent alert' if item.priority == 'urgent' else 'Important update'
            notify_bulk([{'user': u, 'title': f"{label}: {item.title[:80]}", 'message': item.content[:180],
                          'type': 'news', 'obj': item, 'urgent': item.priority == 'urgent'} for u in citizens])

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        if request.user.role == 'citizen':  # count citizens reading it, not officials checking it
            NewsItem.objects.filter(pk=instance.pk).update(views_count=F('views_count') + 1)
            instance.refresh_from_db(fields=['views_count'])
        return Response(self.get_serializer(instance).data)


# ====================== GOVERNMENT SCHEMES ======================

class SchemeViewSet(Localized, viewsets.ModelViewSet):
    queryset = Scheme.objects.all().prefetch_related('required_documents')
    localized_fields = translation.SCHEME_FIELDS
    localized_actions = ('check_eligibility',)
    serializer_class = SchemeSerializer
    permission_classes = [IsStaffOrReadOnly]
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['status', 'scheme_type', 'department', 'state', 'verified', 'source']
    search_fields = ['name', 'description', 'ministry', 'tags']
    ordering_fields = ['created_at', 'updated_at', 'name', 'application_deadline']

    def get_queryset(self):
        qs = super().get_queryset()
        region = self.request.query_params.get('region')
        if region:  # ?region=Maharashtra -> central schemes + that state's, like citizens see them
            qs = schemes_for_state(qs, region)
        return qs

    def get_serializer_class(self):
        if self.action == 'list' and self.request.query_params.get('view') == 'card':
            return SchemeCardSerializer
        return super().get_serializer_class()

    @action(detail=False, methods=['get'], url_path='search', permission_classes=[IsAuthenticated])
    def smart_search(self, request):
        """Search by meaning in any of the app's languages (?q=pension, ?q=पेंशन, ?q=ghar ke liye paisa)."""
        from .assistant import search_cards
        q = (request.query_params.get('q') or '').strip()
        if len(q) < 2:
            return Response({'count': 0, 'results': []})
        return Response(search_cards(q, request.user))

    @action(detail=False, methods=['get'], permission_classes=[IsAuthenticated])
    def departments(self, request):
        """How many active schemes each department has, for the citizen's region (one small request for the app)."""
        region = request.query_params.get('region') or 'Maharashtra'
        rows = schemes_for_state(Scheme.objects.filter(status='active'), region) \
            .values('department').annotate(count=Count('id')).order_by('-count')
        return Response([r for r in rows if r['department']])

    def perform_create(self, serializer):
        # only officials can create schemes, so what they enter is verified by definition
        serializer.save(verified=True)

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        user = self.request.user
        if user.is_authenticated:
            ctx['saved_ids'] = set(SavedScheme.objects.filter(user=user).values_list('scheme_id', flat=True))
            if self.action == 'list' and self.request.query_params.get('view') == 'card':
                cp = CitizenProfile.objects.filter(user=user).first()
                ctx['profile'] = cp.as_matching_profile() if cp else None
        return ctx

    @staticmethod
    def _profile_from(data):
        profile = {k: data.get(k) for k in
                   ('gender', 'age', 'income', 'category', 'occupation', 'disability', 'bpl', 'residence', 'state')}
        for k in ('age', 'income'):
            try:
                profile[k] = None if profile[k] in (None, '') else int(float(profile[k]))
            except (TypeError, ValueError):
                profile[k] = None
        if profile.get('category') == 'general':
            profile['category'] = ''
        return profile

    def _ranked_response(self, request, profile, data):
        qs = schemes_for_state(Scheme.objects.filter(status='active').prefetch_related('required_documents'),
                               profile.get('state'))
        dept = data.get('department')
        if dept:
            qs = qs.filter(department__iexact=dept)
        if str(data.get('new', '')).lower() in ('1', 'true'):
            from .scheme_matching import NEW_FOR_DAYS
            qs = qs.filter(created_at__gte=timezone.now() - timedelta(days=NEW_FOR_DAYS), bulk_imported=False)
        try:
            limit = min(int(data.get('limit', 50) or 50), 200)
        except (TypeError, ValueError):
            limit = 50
        saved = set(SavedScheme.objects.filter(user=request.user).values_list('scheme_id', flat=True))
        count, ranked = rank_schemes(profile, qs, None, saved)
        # eligible_count: schemes the person qualifies for outright (count also includes "maybe")
        return Response({'count': count, 'eligible_count': sum(1 for r in ranked if r['status'] == 'eligible'),
                         'results': ranked[:limit]})

    @action(detail=False, methods=['post'], url_path='check-eligibility', permission_classes=[IsAuthenticated])
    def check_eligibility(self, request):
        """Rank schemes for the profile sent in the body (all fields optional).

        Pass "save_profile": true to also store these answers on the citizen's profile (used for alerts)."""
        profile = self._profile_from(request.data)
        if request.user.role == 'citizen' and request.data.get('save_profile'):
            cp, _ = CitizenProfile.objects.get_or_create(user=request.user)
            cp.gender = profile['gender'] or ''
            cp.annual_income = profile['income']
            cp.category = request.data.get('category') or ''
            cp.occupation = profile['occupation'] or ''
            cp.residence = profile['residence'] or ''
            cp.disability = profile['disability']
            if profile['state']:
                cp.state = profile['state']
            if profile['age'] and not cp.date_of_birth:
                today = timezone.now().date()
                # approximate birthday that gives exactly this age today (day capped at 28: safe on 29 Feb)
                cp.date_of_birth = today.replace(year=today.year - profile['age'], day=min(today.day, 28))
            cp.save()
        return self._ranked_response(request, profile, request.data)

    @action(detail=False, methods=['get'], url_path='for-me', permission_classes=[IsAuthenticated])
    def for_me(self, request):
        """Schemes ranked for the citizen's saved profile. ?new=1 for recently added only, ?department=Health."""
        cp = CitizenProfile.objects.filter(user=request.user).first()
        profile = cp.as_matching_profile() if cp else {'state': 'Maharashtra'}
        resp = self._ranked_response(request, profile, request.query_params)
        resp.data['profile_completeness'] = CitizenProfileSerializer(cp).data['completeness'] if cp else 0
        return resp

    @action(detail=True, methods=['post', 'delete'], url_path='save', permission_classes=[IsAuthenticated])
    def save_scheme(self, request, pk=None):
        scheme = self.get_object()
        if request.method == 'DELETE':
            SavedScheme.objects.filter(user=request.user, scheme=scheme).delete()
            return Response({'saved': False})
        SavedScheme.objects.get_or_create(user=request.user, scheme=scheme)
        return Response({'saved': True})

    @action(detail=False, methods=['get'], permission_classes=[IsAuthenticated])
    def saved(self, request):
        qs = Scheme.objects.filter(saved_by__user=request.user).prefetch_related('required_documents') \
            .order_by('application_deadline', 'name')
        return Response(SchemeSerializer(qs, many=True, context=self.get_serializer_context()).data)

    @action(detail=False, methods=['post'], url_path='preview-criteria', permission_classes=[IsStaffRole])
    def preview_criteria(self, request):
        """What the matcher will read from an eligibility text, so officials can check it while typing."""
        from .scheme_rules import extract_criteria
        tags = request.data.get('tags') or []
        return Response(extract_criteria(tags if isinstance(tags, list) else [], str(request.data.get('eligibility', ''))[:5000],
                                         str(request.data.get('name', ''))[:300]))

    @action(detail=True, methods=['post'], permission_classes=[IsStaffRole])
    def verify(self, request, pk=None):
        """An official confirms an imported scheme is correct (or un-confirms it with {"verified": false})."""
        scheme = self.get_object()
        scheme.verified = str(request.data.get('verified', 'true')).lower() not in ('false', '0')
        scheme.save(update_fields=['verified', 'updated_at'])
        return Response(self.get_serializer(scheme).data)

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated])
    def apply(self, request, pk=None):
        scheme = self.get_object()

        # Check if already applied
        if SchemeBeneficiary.objects.filter(scheme=scheme, beneficiary=request.user).exists():
            return Response({
                'error': 'You have already applied for this scheme'
            }, status=status.HTTP_400_BAD_REQUEST)

        # Create beneficiary application
        beneficiary = SchemeBeneficiary.objects.create(
            scheme=scheme,
            beneficiary=request.user,
            beneficiary_name=request.data.get('beneficiary_name'),
            beneficiary_aadhaar=request.data.get('beneficiary_aadhaar'),
            status='pending'
        )

        serializer = SchemeBeneficiarySerializer(beneficiary)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class SchemeBeneficiaryViewSet(viewsets.ModelViewSet):
    queryset = SchemeBeneficiary.objects.all()
    serializer_class = SchemeBeneficiarySerializer
    permission_classes = [IsStaffOrOwnerCreate]
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['status', 'scheme']
    ordering_fields = ['application_date']

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user

        if user.role == 'citizen':
            queryset = queryset.filter(beneficiary=user)

        return queryset.select_related('scheme', 'beneficiary', 'approved_by')

    @action(detail=True, methods=['post'], permission_classes=[IsStaffRole])
    def approve(self, request, pk=None):
        beneficiary = self.get_object()
        beneficiary.status = 'approved'
        beneficiary.approval_date = timezone.now()
        beneficiary.approved_by = request.user
        beneficiary.amount_received = request.data.get('amount', 0)
        beneficiary.save()

        # Update scheme beneficiary count
        scheme = beneficiary.scheme
        scheme.beneficiary_count = scheme.beneficiaries.filter(status='approved').count()
        scheme.save()

        serializer = self.get_serializer(beneficiary)
        return Response(serializer.data)


# ====================== BULK COMMUNICATION ======================

class BulkCallingCampaignViewSet(viewsets.ModelViewSet):
    queryset = BulkCallingCampaign.objects.all()
    serializer_class = BulkCallingCampaignSerializer
    permission_classes = [IsStaffRole]
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['status']
    ordering_fields = ['scheduled_at', 'created_at']

    def perform_create(self, serializer):
        campaign = serializer.save(created_by=self.request.user)

        # Create recipients from phone numbers in request
        raw = self.request.data.get('phone_numbers', [])
        phone_numbers, _ = extract_phone_numbers('\n'.join(raw) if isinstance(raw, (list, tuple)) else str(raw))
        seen = set()
        for number in phone_numbers:
            if number not in seen:
                seen.add(number)
                CampaignRecipient.objects.create(campaign=campaign, phone_number=number)

    @action(detail=True, methods=['post'])
    def start(self, request, pk=None):
        campaign = self.get_object()
        if campaign.status not in ('scheduled', 'in_progress'):
            return Response({'error': f'A {campaign.status} campaign cannot be started'}, status=status.HTTP_400_BAD_REQUEST)
        if not campaign.recipients.filter(status='pending').exists():
            return Response({'error': 'This campaign has no pending recipients'}, status=status.HTTP_400_BAD_REQUEST)
        start_campaign(campaign)
        data = self.get_serializer(campaign).data
        data['mode'] = provider_mode()
        return Response(data)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        campaign = self.get_object()
        campaign.status = 'cancelled'
        campaign.save()
        return Response(self.get_serializer(campaign).data)

    @action(detail=True, methods=['post'], url_path='retry-failed')
    def retry_failed(self, request, pk=None):
        """Call again everyone who was busy, did not answer or whose call failed."""
        campaign = self.get_object()
        if campaign.status == 'cancelled':
            return Response({'error': 'A cancelled campaign cannot be retried'}, status=status.HTTP_400_BAD_REQUEST)
        retried = campaign.recipients.filter(status__in=['failed', 'busy', 'no_answer']).update(
            status='pending', error_message=None)
        if not retried:
            return Response({'error': 'No failed calls to retry'}, status=status.HTTP_400_BAD_REQUEST)
        start_campaign(campaign)
        data = self.get_serializer(campaign).data
        data['retried'] = retried
        return Response(data)

    @action(detail=True, methods=['post'], url_path='add-recipients')
    def add_recipients(self, request, pk=None):
        """Add numbers from a list/pasted text/CSV file, and/or every registered citizen of a location."""
        campaign = self.get_object()
        raw = request.data.get('numbers', '')
        text = ' '.join(raw) if isinstance(raw, (list, tuple)) else str(raw)
        upload = request.FILES.get('file')
        if upload:
            text += ' ' + upload.read().decode('utf-8', errors='ignore')
        candidates, invalid = extract_phone_numbers(text)
        location_id = request.data.get('location')
        if location_id:
            for raw in User.objects.filter(role='citizen', panchayat_id=location_id).values_list('phone_number', flat=True):
                number = normalize_phone(raw)
                if number:
                    candidates.append(number)

        existing = set(campaign.recipients.values_list('phone_number', flat=True))
        added, duplicate = [], 0
        for number in candidates:
            if number in existing or number in added:
                duplicate += 1
            else:
                added.append(number)
        CampaignRecipient.objects.bulk_create([CampaignRecipient(campaign=campaign, phone_number=n) for n in added])
        return Response({'added': len(added), 'invalid': invalid, 'duplicates': duplicate,
                         'total_recipients': campaign.recipients.count()})

    @action(detail=True, methods=['get'])
    def recipients(self, request, pk=None):
        campaign = self.get_object()
        qs = campaign.recipients.all().order_by('phone_number')
        st = request.query_params.get('status')
        if st:
            qs = qs.filter(status=st)
        return Response(CampaignRecipientSerializer(qs[:500], many=True).data)

    @action(detail=False, methods=['get'], url_path='provider')
    def provider(self, request):
        """Tells the dashboard whether calls are real or simulated."""
        return Response({'mode': provider_mode()})


# ====================== ANALYTICS & DASHBOARD ======================

class DashboardMetricsViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = DashboardMetrics.objects.all()
    serializer_class = DashboardMetricsSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['location_type', 'location', 'date']
    ordering_fields = ['date']


class AssistantThrottle(UserRateThrottle):
    scope = 'assistant'


def _assistant_input(request):
    """(message, language, history, intent) from the app's request, or an error Response."""
    message = str(request.data.get('message') or '').strip()
    if not message:
        return None, Response({'error': 'Type a question first.'}, status=status.HTTP_400_BAD_REQUEST)
    history = request.data.get('history') if isinstance(request.data.get('history'), list) else []
    history = [h for h in history if isinstance(h, dict)]
    intent = request.data.get('intent') if isinstance(request.data.get('intent'), dict) else None
    return (message[:1000], str(request.data.get('language') or 'english'), history, intent), None


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@throttle_classes([AssistantThrottle])
def assistant_chat(request):
    """The app's assistant, the whole answer at once. Body: {message, language: english|hindi|marathi,
    history: [{role, text}], intent: {scheme, ask} (a follow-up chip, optional)}. Cards come in the language."""
    from . import assistant
    args, error = _assistant_input(request)
    if error:
        return error
    message, language, history, intent = args
    return Response(assistant.answer(message, request.user, language, history, intent=intent))


class NdjsonRenderer(JSONRenderer):
    """Lets a client that asks for application/x-ndjson (the app's Sahayak stream) in. The answer itself is a
    StreamingHttpResponse; this only writes the replies DRF makes (a mistake, a refusal) as one JSON line."""
    media_type = 'application/x-ndjson'
    format = 'ndjson'

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return super().render(data, accepted_media_type, renderer_context) + b'\n'


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@throttle_classes([AssistantThrottle])
@renderer_classes([JSONRenderer, NdjsonRenderer])
def assistant_chat_stream(request):
    """The same, as it happens: one JSON event per line (application/x-ndjson): stages, the scheme cards as soon as
    they are found, the answer piece by piece, then 'done' with the final answer and follow-up chips. See
    core.assistant.stream_answer."""
    import json as _json
    from django.http import StreamingHttpResponse
    from . import assistant
    args, error = _assistant_input(request)
    if error:
        return error
    message, language, history, intent = args
    user = request.user

    def events():
        try:
            for event in assistant.stream_answer(message, user, language, history, intent=intent):
                yield _json.dumps(event, ensure_ascii=False, default=str) + '\n'
        except Exception:  # the app shows its "try again" bubble
            logger.exception('Assistant stream failed')
            yield _json.dumps({'type': 'error'}) + '\n'

    response = StreamingHttpResponse(events(), content_type='application/x-ndjson; charset=utf-8')
    response['Cache-Control'] = 'no-cache'
    response['X-Accel-Buffering'] = 'no'  # proxies: pass each line on at once
    return response


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def dashboard_stats(request):
    """Get dashboard statistics based on user role"""
    user = request.user

    try:
        if user.role == 'gram_panchayat_admin':
            # Fix: Use location=user.panchayat instead of location__panchayat=user.panchayat
            if user.panchayat:
                # Gram Panchayat sees only rural complaints in their location that are NOT escalated
                complaints = Complaint.objects.filter(
                    location=user.panchayat,
                    is_urban=False
                ).exclude(escalated_to='zilla_parishad')
                documents = IssuedDocument.objects.filter(issuing_authority=user.panchayat)
                vacancies = JobVacancy.objects.filter(location=user.panchayat, status='open')
                beneficiaries = SchemeBeneficiary.objects.filter(beneficiary__panchayat=user.panchayat, status='approved')
            else:
                # If user has no panchayat assigned, return empty querysets
                complaints = Complaint.objects.none()
                documents = IssuedDocument.objects.none()
                vacancies = JobVacancy.objects.none()
                beneficiaries = SchemeBeneficiary.objects.none()
            location_type = 'gram_panchayat'

        elif user.role == 'zilla_parishad_admin':
            # Zilla Parishad sees urban complaints OR escalated complaints
            complaints = Complaint.objects.filter(
                models.Q(is_urban=True) | models.Q(escalated_to='zilla_parishad')
            )
            documents = IssuedDocument.objects.all()
            vacancies = JobVacancy.objects.filter(status='open')
            beneficiaries = SchemeBeneficiary.objects.filter(status='approved')
            location_type = 'zilla_parishad'

        else:  # citizen or other roles
            complaints = Complaint.objects.filter(citizen=user)
            documents = IssuedDocument.objects.filter(citizen=user)
            vacancies = JobVacancy.objects.none()  # Citizens don't see all vacancies in stats
            beneficiaries = SchemeBeneficiary.objects.none()  # Citizens don't see all beneficiaries
            location_type = 'citizen'

        # Calculate metrics
        resolved = complaints.filter(status='resolved', resolved_at__isnull=False)
        if resolved.exists():
            avg_time = resolved.annotate(
                resolution_time=F('resolved_at') - F('created_at')
            ).aggregate(avg=Avg('resolution_time'))['avg']

            if avg_time:
                avg_days = avg_time.days
                avg_hours = int((avg_time.seconds / 3600))
                avg_resolution_time = f"{avg_days}.{avg_hours} days" if avg_days > 0 else f"{avg_hours} hours"
            else:
                avg_resolution_time = "0 days"
        else:
            avg_resolution_time = "0 days"

        stats = {
            'total_complaints': complaints.count(),
            'pending_complaints': complaints.filter(status='pending').count(),
            'resolved_complaints': complaints.filter(status='resolved').count(),
            'escalated_complaints': complaints.filter(status='escalated').count(),
            'total_documents': documents.count(),
            'total_vacancies': vacancies.count(),
            'total_beneficiaries': beneficiaries.count(),
            'avg_resolution_time': avg_resolution_time,
            'location_type': location_type,
        }

        serializer = DashboardStatsSerializer(stats)
        return Response(serializer.data)

    except Exception as e:
        logger.error(f"Error in dashboard_stats: {str(e)}", exc_info=True)
        return Response(
            {
                'error': 'Failed to fetch dashboard statistics',
                'detail': str(e),
                'total_complaints': 0,
                'pending_complaints': 0,
                'resolved_complaints': 0,
                'escalated_complaints': 0,
                'total_documents': 0,
                'total_vacancies': 0,
                'total_beneficiaries': 0,
                'avg_resolution_time': '0 days'
            },
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

# ====================== USER ACTIVITY & NOTIFICATIONS ======================

class UserActivityViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = UserActivity.objects.all()
    serializer_class = UserActivitySerializer
    permission_classes = [IsAuthenticated]
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['user', 'module']
    ordering_fields = ['timestamp']

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user

        if user.role != 'zilla_parishad_admin':
            queryset = queryset.filter(user=user)

        # newest first; the page size limits how many come back (slicing here would break ?ordering=)
        return queryset.select_related('user').order_by('-timestamp')


class NotificationViewSet(Localized, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.DestroyModelMixin,
                          viewsets.GenericViewSet):
    localized_fields = translation.NOTIFICATION_FIELDS
    """Users read and dismiss their own notifications; only the server creates them."""
    queryset = Notification.objects.all()
    serializer_class = NotificationSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['is_read', 'notification_type']
    ordering_fields = ['created_at']

    def get_queryset(self):
        return Notification.objects.filter(recipient=self.request.user).select_related('recipient')

    @action(detail=True, methods=['post'])
    def mark_read(self, request, pk=None):
        notification = self.get_object()
        notification.is_read = True
        notification.save()
        serializer = self.get_serializer(notification)
        return Response(serializer.data)

    @action(detail=False, methods=['post'])
    def mark_all_read(self, request):
        Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
        return Response({'message': 'All notifications marked as read'})

    @action(detail=False, methods=['get'], url_path='unread-count')
    def unread_count(self, request):
        return Response({'unread': Notification.objects.filter(recipient=request.user, is_read=False).count()})

# ====================== CUSTOM DOCUMENT ENDPOINTS FOR MOBILE & DASHBOARD ======================
import uuid

def _save_or_update_issued_document(data, default_aadhar=None):
    aadhar_card_id = data.get('aadhar_card_id') or data.get('recipientId') or default_aadhar or 'AADHAR-005'
    doc_id = data.get('doc_id') or data.get('documentId') or f'DOC-{uuid.uuid4().hex[:8].upper()}'
    doc_type = data.get('doc_type') or data.get('documentType') or 'birth_certificate'
    doc_hash = data.get('doc_hash') or data.get('documentHash')

    if not doc_hash:
        return Response({'error': 'doc_hash is required'}, status=status.HTTP_400_BAD_REQUEST)

    citizen = User.objects.filter(role='citizen').first() or User.objects.first()
    authority = Location.objects.first()

    doc, created = IssuedDocument.objects.update_or_create(
        blockchain_hash=doc_hash,
        defaults={
            'document_type': doc_type,
            'citizen': citizen,
            'issued_by': citizen,
            'citizen_name': data.get('recipientName') or data.get('recipient_name') or (citizen.get_full_name() if citizen else 'Citizen'),
            'citizen_aadhaar': aadhar_card_id,
            'issuing_authority': authority,
            'document_file': 'documents/issued/placeholder.pdf',
            'metadata': {
                'doc_id': doc_id,
                'aadhar_card_id': aadhar_card_id,
                'doc_type': doc_type,
                'doc_hash': doc_hash
            }
        }
    )

    return Response({
        'success': True,
        'message': 'Document stored in database successfully',
        'doc_id': doc_id,
        'id': str(doc.id)
    }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


def _documents_payload(request, docs):
    """Full certificate data (type label, status, PDF link, verify link) plus the legacy keys older
    app/dashboard code reads (doc_id, doc_hash, doc_type, aadhar_card_id). Aadhaar is always masked."""
    from .serializers import mask_aadhaar
    docs = docs.select_related('issuing_authority', 'issued_by', 'citizen').order_by('-issued_at')
    out = []
    for d in docs:
        data = IssuedDocumentSerializer(d, context={'request': request}).data
        data.pop('verifications', None)
        meta = d.metadata if isinstance(d.metadata, dict) else {}
        data.pop('metadata', None)
        expired = bool(d.expires_at and d.expires_at < timezone.now())
        data.update({
            'doc_id': meta.get('doc_id') or str(d.id),
            'doc_hash': d.blockchain_hash,
            'doc_type': d.document_type,
            'aadhar_card_id': mask_aadhaar(d.citizen_aadhaar or meta.get('aadhar_card_id') or ''),
            'is_valid': d.status == 'active' and not expired,
            'is_expired': expired,
        })
        out.append(data)
    return {'success': True, 'document_count': len(out), 'documents': out, 'count': len(out), 'results': out}


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def document_by_aadhar(request, aadhar_id):
    if request.method == 'POST':
        if not is_admin(request.user):
            return Response({'error': 'Only government staff can issue documents'}, status=status.HTTP_403_FORBIDDEN)
        return _save_or_update_issued_document(request.data, default_aadhar=aadhar_id)

    target = aadhar_id
    docs = IssuedDocument.objects.filter(
        Q(citizen_aadhaar=target) |
        Q(metadata__aadhar_card_id=target) |
        Q(metadata__doc_id=target)
    )

    if not is_admin(request.user):
        docs = IssuedDocument.objects.filter(citizen=request.user)

    return Response(_documents_payload(request, docs))


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def document_collection(request):
    if request.method == 'POST':
        if not is_admin(request.user):
            return Response({'error': 'Only government staff can issue documents'}, status=status.HTTP_403_FORBIDDEN)
        return _save_or_update_issued_document(request.data)

    target = request.query_params.get('aadhar_card_id') or request.query_params.get('aadhar')
    if target:
        docs = IssuedDocument.objects.filter(
            Q(citizen_aadhaar=target) |
            Q(metadata__aadhar_card_id=target)
        )
    elif is_admin(request.user):
        docs = IssuedDocument.objects.all()
    else:
        docs = IssuedDocument.objects.filter(citizen=request.user)

    if not is_admin(request.user):
        docs = docs.filter(citizen=request.user)

    return Response(_documents_payload(request, docs))



# ====================== PUBLIC TRACKING & DEVICES ======================

class TrackThrottle(AnonRateThrottle):
    scope = 'track'


@api_view(['GET'])
@permission_classes([AllowAny])
@throttle_classes([TrackThrottle])
def track_complaint(request, ticket_number):
    """Anyone with a ticket number can see its progress. Returns no personal information."""
    c = Complaint.objects.select_related('location').filter(ticket_number__iexact=ticket_number.strip()).first()
    if not c:
        return Response({'found': False, 'message': 'No complaint found with this ticket number'}, status=status.HTTP_404_NOT_FOUND)
    timeline = [{'status': 'pending', 'label': 'Complaint registered', 'at': c.created_at}]
    for h in c.history.order_by('timestamp'):
        timeline.append({'status': h.new_status, 'label': dict(Complaint.STATUS_CHOICES).get(h.new_status, h.new_status), 'at': h.timestamp})
    return Response({
        'found': True,
        'ticket_number': c.ticket_number,
        'category': c.get_category_display(),
        'status': c.status,
        'status_label': c.get_status_display(),
        'priority': c.priority,
        'location': c.location.name,
        'created_at': c.created_at,
        'due_at': c.due_at,
        'resolved_at': c.resolved_at,
        'escalated': c.escalated_to is not None,
        'timeline': timeline,
    })


@api_view(['POST', 'DELETE'])
@permission_classes([IsAuthenticated])
def register_device(request):
    """POST after login with the phone's push token; DELETE on logout so a shared phone stops getting
    this person's notifications."""
    token = str(request.data.get('token', '')).strip()
    if not token:
        return Response({'error': 'token is required'}, status=status.HTTP_400_BAD_REQUEST)
    if request.method == 'DELETE':
        DeviceToken.objects.filter(token=token, user=request.user).delete()
        return Response({'registered': False})
    DeviceToken.objects.update_or_create(
        token=token, defaults={'user': request.user, 'platform': str(request.data.get('platform', ''))[:20]})
    return Response({'registered': True})



class VerifyThrottle(AnonRateThrottle):
    scope = 'verify'


def _verify_response(request, payload, code=status.HTTP_200_OK):
    """A phone camera opening the QR link gets a readable page; the app and API clients get JSON."""
    wants_html = 'text/html' in request.META.get('HTTP_ACCEPT', '') and request.GET.get('format') != 'json'
    if wants_html:
        from django.shortcuts import render
        return render(request, 'core/verify.html', payload, status=code)
    return Response(payload, status=code)


@api_view(['GET'])
@permission_classes([AllowAny])
@throttle_classes([VerifyThrottle])
def verify_document(request, doc_hash):
    """Public check used by the QR code on a certificate."""
    doc = IssuedDocument.objects.select_related('issuing_authority').filter(blockchain_hash=doc_hash).first()
    ip = request.META.get('REMOTE_ADDR') or '0.0.0.0'
    if not doc:
        return _verify_response(request, {'valid': False, 'result': 'invalid',
                                          'message': 'This document could not be verified. It may be forged or altered.'},
                                status.HTTP_404_NOT_FOUND)
    from .chain import verification_checks
    checks, chain_info, revoked = verification_checks(doc)
    signed = checks[0]['ok']
    expired = bool(doc.expires_at and doc.expires_at < timezone.now())
    if not signed:
        result = 'invalid'
    elif revoked:
        result = 'revoked'
    elif expired:
        result = 'expired'
    else:
        result = 'valid'
    DocumentVerification.objects.create(document=doc, verification_method='blockchain' if chain_info else 'api',
                                        ip_address=ip, result='invalid' if result == 'revoked' else result)
    doc.verification_count += 1
    doc.save(update_fields=['verification_count'])
    first = (doc.citizen_name or '').split()
    return _verify_response(request, {
        'valid': result == 'valid', 'result': result, 'status': doc.status,
        'document_type': doc.get_document_type_display(),
        'holder': (first[0] + ' ' + ''.join(w[0] + '.' for w in first[1:])) if first else '',
        'issued_at': doc.issued_at, 'expires_at': doc.expires_at,
        'authority': doc.issuing_authority.panchayat_name or doc.issuing_authority.name,
        'message': {
            'valid': 'This document is genuine.', 'expired': 'This document is genuine but has expired.',
            'revoked': 'This document has been revoked and is no longer valid.',
        }.get(result, 'This document could not be verified. It may be forged or altered.'),
        'checks': checks, 'blockchain': chain_info,
        'pdf_sha256': (doc.metadata or {}).get('pdf_sha256', ''),
        'doc_hash': doc.blockchain_hash,
    })


@api_view(['GET'])
@permission_classes([AllowAny])
def verify_issuer(request):
    """The issuer's public signing key (Multikey, Ed25519): what anyone needs to check a credential themselves."""
    from .credentials import issuer_document
    return Response(issuer_document())



# ====================== CITIZEN PROFILE ======================

@api_view(['GET', 'PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def my_profile(request):
    profile, _ = CitizenProfile.objects.get_or_create(user=request.user)
    if request.method == 'GET':
        return Response(CitizenProfileSerializer(profile).data)
    ser = CitizenProfileSerializer(profile, data=request.data, partial=request.method == 'PATCH')
    ser.is_valid(raise_exception=True)
    ser.save()
    return Response(ser.data)


class ScanThrottle(UserRateThrottle):
    scope = 'scan'


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@throttle_classes([ScanThrottle])
@parser_classes([MultiPartParser, FormParser])
def profile_scan(request):
    """Read a certificate photo and suggest profile values. Nothing is stored; the citizen confirms each value."""
    from .profile_scan import ScanError, scan
    try:
        return Response(scan(request.FILES.get('file')))
    except ScanError as e:
        return Response({'error': e.message, 'code': e.code}, status=e.status)


class VoiceThrottle(UserRateThrottle):
    scope = 'voice'


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@throttle_classes([VoiceThrottle])
@parser_classes([MultiPartParser, FormParser])
def voice_transcribe(request):
    """Speech-to-text for phones without a working recognizer (POST audio + language). The audio is not stored."""
    from .voice import VoiceError, transcribe
    try:
        return Response({'text': transcribe(request.FILES.get('audio'), request.data.get('language') or 'english')})
    except VoiceError as e:
        return Response({'error': e.message, 'code': e.code}, status=e.status)


# ====================== PHONE LINE (main-ivr server) ======================
# The IVR server signs in with the shared IVR_API_KEY (header X-IVR-Key), never with a citizen's login.

class FromIVR(BasePermission):
    def has_permission(self, request, view):
        return ivr.key_ok(request)


class IVRThrottle(AnonRateThrottle):
    scope = 'ivr'


@api_view(['POST'])
@authentication_classes([])
@permission_classes([FromIVR])
@throttle_classes([IVRThrottle])
def ivr_complaint(request):
    """File a complaint for a caller: phone, description, title, category, place (village as said), language."""
    d = request.data
    try:
        complaint = ivr.file_complaint(d.get('phone'), d.get('description'), d.get('title', ''), d.get('category', ''),
                                       d.get('place', ''), d.get('language', 'hi'))
    except ValueError as e:
        return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
    complaint_created(complaint, complaint.citizen)
    complaint.refresh_from_db()
    return Response({'complaint_id': complaint.ticket_number, 'category': complaint.category,
                     'priority': complaint.priority, 'place': complaint.location.name,
                     'due_at': complaint.due_at, 'linked_to_app': not ivr.is_phone_only(complaint)},
                    status=status.HTTP_201_CREATED)


@api_view(['GET'])
@authentication_classes([])
@permission_classes([FromIVR])
@throttle_classes([IVRThrottle])
def ivr_status(request):
    """The caller's latest complaints (by their phone number), for reading out on the call."""
    return Response({'complaints': [{
        'ticket_number': c.ticket_number, 'category': c.category, 'status': c.status, 'priority': c.priority,
        'created_at': c.created_at, 'due_at': c.due_at, 'resolved_at': c.resolved_at,
    } for c in ivr.complaints_for(request.query_params.get('phone'))]})


@api_view(['POST'])
@authentication_classes([])
@permission_classes([FromIVR])
@throttle_classes([IVRThrottle])
def ivr_ask(request):
    """Sahayak on the phone: a question about schemes, certificates, services -> a short spoken answer."""
    question = str(request.data.get('question') or '').strip()
    if not question:
        return Response({'error': 'question is required'}, status=status.HTTP_400_BAD_REQUEST)
    history = request.data.get('history') if isinstance(request.data.get('history'), list) else []
    return Response(ivr.ask(question, request.data.get('language', 'hi'), request.data.get('phone', ''), history,
                            topic=request.data.get('topic', 'schemes'), last_scheme=request.data.get('last_scheme')))


@api_view(['GET'])
@authentication_classes([])
@permission_classes([FromIVR])
@throttle_classes([IVRThrottle])
def ivr_caller(request):
    """Who is calling, for the greeting: registered or not, their app language (hi/mr), first name."""
    return Response(ivr.caller_info(request.query_params.get('phone')))


@api_view(['POST'])
@authentication_classes([])
@permission_classes([FromIVR])
@throttle_classes([IVRThrottle])
def ivr_complaint_check(request):
    """While a caller describes a problem: the village they named (if any) and whether someone may be in danger."""
    return Response(ivr.complaint_check(str(request.data.get('text') or '')[:2000]))


# ====================== SCHEDULER (authorities) ======================

@api_view(['GET', 'PATCH', 'PUT'])
@permission_classes([IsZPAdminOrStaffReadOnly])
def scheduler_settings(request):
    from .jobs import next_run_times
    setting = SchedulerSetting.get()
    if request.method in ('PATCH', 'PUT'):
        ser = SchedulerSettingSerializer(setting, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save(updated_by=request.user)
    runs = JobRun.objects.all()[:25]
    return Response({
        'settings': SchedulerSettingSerializer(setting).data,
        'next_runs': next_run_times(),
        'recent_runs': JobRunSerializer(runs, many=True).data,
        'feeds': SchemeFeedSerializer(SchemeFeed.objects.all(), many=True).data,
        'pending_announcements': Scheme.objects.filter(announced_at__isnull=True, status='active').count(),
        'leads_waiting': SchemeLead.objects.filter(status='new').count(),
        'unverified_schemes': Scheme.objects.filter(verified=False).count(),
    })


@api_view(['POST'])
@permission_classes([IsZPAdmin])
def scheduler_run_now(request):
    from .jobs import JOBS, run_job_in_background
    job = request.data.get('job')
    if job not in JOBS:
        return Response({'error': f"job must be one of {', '.join(JOBS)}"}, status=status.HTTP_400_BAD_REQUEST)
    run_job_in_background(job, trigger='manual')
    return Response({'started': job}, status=status.HTTP_202_ACCEPTED)


class SchemeFeedViewSet(viewsets.ModelViewSet):
    queryset = SchemeFeed.objects.all()
    serializer_class = SchemeFeedSerializer
    permission_classes = [IsZPAdminOrStaffReadOnly]
    pagination_class = None


class JobRunViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = JobRun.objects.all()
    serializer_class = JobRunSerializer
    permission_classes = [IsStaffRole]
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['job', 'status', 'trigger']



class SchemeLeadViewSet(viewsets.ReadOnlyModelViewSet):
    """Scheme Watch: possible new schemes found in official press releases and news feeds, for officials to review."""
    queryset = SchemeLead.objects.select_related('feed', 'scheme', 'reviewed_by')
    serializer_class = SchemeLeadSerializer
    permission_classes = [IsStaffRole]
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['status', 'feed', 'feed__source_type']
    search_fields = ['title', 'summary']

    @action(detail=True, methods=['post'], permission_classes=[IsZPAdmin])
    def convert(self, request, pk=None):
        """Turn a lead into a real scheme. Body: the scheme fields (name, eligibility, benefits are required);
        anything left out is taken from the lead. Citizens whose profile matches are alerted on the next sync."""
        lead = self.get_object()
        if lead.status == 'converted':
            return Response({'error': 'This lead was already added as a scheme'}, status=status.HTTP_400_BAD_REQUEST)
        data = {'name': lead.title[:300], 'description': lead.summary or lead.title, 'department': 'General',
                **{k: v for k, v in request.data.items()}}
        data.setdefault('source_url', lead.link)
        ser = SchemeSerializer(data=data, context={'request': request})
        ser.is_valid(raise_exception=True)
        scheme = ser.save(source='feed', verified=True, source_key=f'lead-{lead.pk}')
        lead.status, lead.scheme, lead.reviewed_by, lead.reviewed_at = 'converted', scheme, request.user, timezone.now()
        lead.save()
        return Response({'lead': SchemeLeadSerializer(lead).data,
                         'scheme': SchemeSerializer(scheme, context={'request': request}).data},
                        status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def dismiss(self, request, pk=None):
        lead = self.get_object()
        lead.status, lead.reviewed_by, lead.reviewed_at = 'dismissed', request.user, timezone.now()
        lead.save()
        return Response(SchemeLeadSerializer(lead).data)
