# core/twilio_views.py

from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from twilio.twiml.voice_response import VoiceResponse
import logging

logger = logging.getLogger(__name__)


@csrf_exempt
def complaint_resolved_twiml(request):
    """Generate TwiML for complaint resolution call"""
    english_text = request.GET.get('english', 'Your complaint has been resolved.')
    hindi_text = request.GET.get('hindi', 'आपकी शिकायत हल हो गई है।')
    
    logger.info(f"TwiML requested - Hindi: {hindi_text[:50]}... English: {english_text[:50]}...")
    
    response = VoiceResponse()
    
    # First speak in Hindi
    response.say(hindi_text, voice="Polly.Aditi", language="hi-IN")
    
    # Small pause
    response.pause(length=1)
    
    # Then speak in English
    response.say(english_text, voice="Polly.Raveena", language="en-IN")
    
    return HttpResponse(str(response), content_type='application/xml')


@csrf_exempt
def custom_call_twiml(request):
    """Generate TwiML for custom calls"""
    english_text = request.GET.get('english', 'This is an important message.')
    hindi_text = request.GET.get('hindi', 'यह एक महत्वपूर्ण संदेश है।')
    
    response = VoiceResponse()
    
    # First speak in Hindi
    response.say(hindi_text, voice="Polly.Aditi", language="hi-IN")
    response.pause(length=1)
    
    # Then speak in English
    response.say(english_text, voice="Polly.Raveena", language="en-IN")
    
    return HttpResponse(str(response), content_type='application/xml')


def _valid_twilio_request(request):
    """When Twilio is configured, only accept webhooks that carry a valid signature."""
    from django.conf import settings
    from twilio.request_validator import RequestValidator
    token = getattr(settings, 'TWILIO_AUTH_TOKEN', None)
    base = getattr(settings, 'TWILIO_BASE_URL', None)
    if not token or not base:
        return False
    signature = request.META.get('HTTP_X_TWILIO_SIGNATURE', '')
    url = base.rstrip('/') + request.get_full_path()
    return RequestValidator(token).validate(url, request.POST.dict(), signature)


@csrf_exempt
def call_status_callback(request):
    """Handle call status callbacks from Twilio: update the call log and the campaign recipient."""
    from .calling import apply_status_to_recipient
    from .models import CallLog
    if request.method != 'POST':
        return HttpResponse(status=405)
    if not _valid_twilio_request(request):
        logger.warning('Rejected call-status webhook with missing/invalid signature')
        return HttpResponse(status=403)

    call_sid = request.POST.get('CallSid')
    call_status = request.POST.get('CallStatus')
    logger.info(f"Call {call_sid} status: {call_status}")
    log = CallLog.objects.filter(provider_sid=call_sid).select_related('recipient__campaign').first()
    if log:
        log.status = call_status or log.status
        try:
            log.duration = int(request.POST.get('CallDuration') or 0) or log.duration
        except ValueError:
            pass
        log.save()
        apply_status_to_recipient(log)
    return HttpResponse(status=204)
