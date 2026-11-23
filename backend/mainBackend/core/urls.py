from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
    TokenVerifyView
)
from .views import (
    UserViewSet, LocationViewSet, ComplaintViewSet,
    ComplaintAttachmentViewSet, IssuedDocumentViewSet,
    JobVacancyViewSet, JobApplicationViewSet,
    NewsItemViewSet, SchemeViewSet, SchemeBeneficiaryViewSet,
    BulkCallingCampaignViewSet, DashboardMetricsViewSet,
    UserActivityViewSet, NotificationViewSet,
    dashboard_stats, track_complaint, register_device, verify_document, verify_issuer,
    my_profile, profile_scan, voice_transcribe, ivr_complaint, ivr_status, ivr_ask, ivr_caller, ivr_complaint_check, assistant_chat, assistant_chat_stream, scheduler_settings, scheduler_run_now, SchemeFeedViewSet, JobRunViewSet, SchemeLeadViewSet,
    document_by_aadhar, document_collection
)
from .views import CustomTokenObtainPairView
from .serializers import SafeTokenRefreshSerializer
from .files import serve as serve_file
from .accounts import (change_password, forgot_password, panchayat_account_reset, panchayat_accounts, reset_password,
                       signup_code)


from .twilio_views import (
    complaint_resolved_twiml,
    custom_call_twiml,
    call_status_callback
)
# Create router
router = DefaultRouter()

# Register viewsets
router.register(r'users', UserViewSet, basename='user')
router.register(r'locations', LocationViewSet, basename='location')
router.register(r'complaints', ComplaintViewSet, basename='complaint')
router.register(r'complaint-attachments', ComplaintAttachmentViewSet, basename='complaint-attachment')
router.register(r'documents', IssuedDocumentViewSet, basename='document')
router.register(r'job-vacancies', JobVacancyViewSet, basename='job-vacancy')
router.register(r'job-applications', JobApplicationViewSet, basename='job-application')
router.register(r'news', NewsItemViewSet, basename='news')
router.register(r'schemes', SchemeViewSet, basename='scheme')
router.register(r'scheme-beneficiaries', SchemeBeneficiaryViewSet, basename='scheme-beneficiary')
router.register(r'campaigns', BulkCallingCampaignViewSet, basename='campaign')
router.register(r'metrics', DashboardMetricsViewSet, basename='metrics')
router.register(r'activities', UserActivityViewSet, basename='activity')
router.register(r'notifications', NotificationViewSet, basename='notification')
router.register(r'scheme-feeds', SchemeFeedViewSet, basename='scheme-feed')
router.register(r'job-runs', JobRunViewSet, basename='job-run')
router.register(r'scheme-leads', SchemeLeadViewSet, basename='scheme-lead')

urlpatterns = [
    # Authentication endpoints
    path('auth/token/', CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('auth/token/refresh/', TokenRefreshView.as_view(serializer_class=SafeTokenRefreshSerializer), name='token_refresh'),
    path('auth/token/verify/', TokenVerifyView.as_view(), name='token_verify'),
    path('auth/password/forgot/', forgot_password, name='forgot-password'),
    path('auth/password/reset/', reset_password, name='reset-password'),
    path('auth/signup/code/', signup_code, name='signup-code'),
    path('auth/change-password/', change_password, name='change-password'),
    path('panchayat-accounts/', panchayat_accounts, name='panchayat-accounts'),
    path('panchayat-accounts/<uuid:user_id>/reset-password/', panchayat_account_reset, name='panchayat-account-reset'),
    
    # Dashboard statistics
    path('dashboard/stats/', dashboard_stats, name='dashboard-stats'),
    path('track/<str:ticket_number>/', track_complaint, name='track-complaint'),
    path('devices/register/', register_device, name='register-device'),
    path('profile/', my_profile, name='my-profile'),
    path('profile/scan/', profile_scan, name='profile-scan'),
    path('voice/transcribe/', voice_transcribe, name='voice-transcribe'),
    path('ivr/complaints/', ivr_complaint, name='ivr-complaint'),
    path('ivr/status/', ivr_status, name='ivr-status'),
    path('ivr/ask/', ivr_ask, name='ivr-ask'),
    path('ivr/caller/', ivr_caller, name='ivr-caller'),
    path('ivr/complaint-check/', ivr_complaint_check, name='ivr-complaint-check'),
    path('assistant/chat/', assistant_chat, name='assistant-chat'),
    path('assistant/chat/stream/', assistant_chat_stream, name='assistant-chat-stream'),
    path('files/<str:token>/', serve_file, name='private-file'),
    path('admin/scheduler/', scheduler_settings, name='scheduler-settings'),
    path('admin/scheduler/run/', scheduler_run_now, name='scheduler-run'),
    path('verify/issuer/', verify_issuer, name='verify-issuer'),  # before the hash route below
    path('verify/<str:doc_hash>/', verify_document, name='verify-document'),

    path('twilio/complaint-resolved', complaint_resolved_twiml, name='twilio-complaint-resolved'),
    path('twilio/custom-call', custom_call_twiml, name='twilio-custom-call'),
    path('twilio/call-status', call_status_callback, name='twilio-call-status'),

    # Router actions that must win over the Aadhaar catch-all below
    path('documents/issue/', IssuedDocumentViewSet.as_view({'post': 'issue'}), name='document-issue'),
    path('documents/verify_by_hash/', IssuedDocumentViewSet.as_view({'post': 'verify_by_hash'}), name='document-verify-by-hash'),

    # Custom document endpoints for mobile app & authority dashboard
    path('documents/<str:aadhar_id>/', document_by_aadhar, name='document_by_aadhar_slash'),
    path('documents/<str:aadhar_id>', document_by_aadhar, name='document_by_aadhar'),
    path('documents/', document_collection, name='document_collection_slash'),
    path('documents', document_collection, name='document_collection'),

    
    # Include router URLs   
    path('', include(router.urls)),
]