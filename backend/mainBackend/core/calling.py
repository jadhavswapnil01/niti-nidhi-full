"""Place calls / SMS and record every attempt in CallLog.

Mode is chosen automatically:
  * Twilio configured (account sid, token, from-number, public base url in .env)  -> real calls
  * otherwise                                                                    -> "simulated":
    nothing leaves the server; the attempt is logged and clearly marked as simulated so the
    dashboard flow can be demonstrated and tested without an account.
Set CALL_PROVIDER=simulate in .env to force simulation even when Twilio is configured.
"""
import os
import re
import threading

from django.db import close_old_connections
from django.utils import timezone

from .models import BulkCallingCampaign, CallLog, CampaignRecipient
from .twilio_service import twilio_service


def provider_mode():
    if os.getenv('CALL_PROVIDER', '').lower() == 'simulate' or not twilio_service.client:
        return 'simulated'
    return 'twilio'


def normalize_phone(raw):
    """Return +91XXXXXXXXXX style number or None if it does not look like a phone number."""
    digits = re.sub(r'[^\d+]', '', str(raw or ''))
    if digits.startswith('+'):
        return digits if 11 <= len(digits) <= 16 else None
    digits = digits.lstrip('0')
    if digits.startswith('91') and len(digits) == 12:
        return '+' + digits
    if len(digits) == 10 and digits[0] in '6789':
        return '+91' + digits
    return None


def extract_phone_numbers(text):
    """Pull phone numbers out of pasted text or a CSV, whatever the layout.

    Handles "98765 43210" (spaces inside one number) as well as several numbers on a line.
    Returns (numbers, invalid_count). Words without digits (headers, names) are ignored."""
    found, invalid = [], 0
    for chunk in re.split(r'[\n\r,;|\t]+', str(text or '')):
        if not re.search(r'\d', chunk):
            continue
        whole = normalize_phone(chunk)
        if whole:
            found.append(whole)
            continue
        for token in chunk.split():
            if not re.search(r'\d', token):
                continue
            number = normalize_phone(token)
            if number:
                found.append(number)
            else:
                invalid += 1
    return found, invalid


def place_call(to, message, *, complaint=None, campaign=None, recipient=None, hindi_message=None):
    number = normalize_phone(to)
    log = CallLog(kind='voice', to_number=number or str(to), complaint=complaint, campaign=campaign, recipient=recipient)
    if not number:
        log.provider, log.status, log.error = provider_mode(), 'failed', 'Invalid phone number'
        log.save()
        return log
    if provider_mode() == 'simulated':
        log.provider, log.status, log.duration = 'simulated', 'completed', 0
        log.error = 'Simulated - Twilio is not configured, no real call was made'
    else:
        result = twilio_service.make_custom_call(number, message, hindi_message)
        log.provider = 'twilio'
        if result['success']:
            log.status, log.provider_sid = 'queued', result['call_sid']
        else:
            log.status, log.error = 'failed', result.get('error', '')[:500]
    log.save()
    return log


def apply_status_to_recipient(log):
    """Mirror a call result onto its campaign recipient and refresh campaign counters."""
    rec = log.recipient
    if rec is None:
        return
    mapping = {'completed': 'success', 'busy': 'busy', 'no-answer': 'no_answer', 'failed': 'failed', 'canceled': 'failed'}
    new = mapping.get(log.status)
    if not new:
        return
    rec.status, rec.attempted_at, rec.duration = new, timezone.now(), log.duration
    rec.error_message = log.error or None
    rec.save()
    refresh_campaign(rec.campaign)


def refresh_campaign(campaign):
    recs = campaign.recipients.all()
    campaign.completed_calls = recs.filter(status='success').count()
    campaign.failed_calls = recs.filter(status__in=['failed', 'busy', 'no_answer']).count()
    if campaign.status == 'in_progress' and not recs.filter(status='pending').exists():
        campaign.status = 'completed'
    campaign.save()


def _run(campaign_id, in_thread=False):
    if in_thread:
        close_old_connections()
    try:
        campaign = BulkCallingCampaign.objects.get(pk=campaign_id)
        for rec in campaign.recipients.filter(status='pending'):
            # stop if an admin cancelled the campaign while it was running
            campaign.refresh_from_db(fields=['status'])
            if campaign.status == 'cancelled':
                break
            log = place_call(rec.phone_number, campaign.message, campaign=campaign, recipient=rec)
            if log.provider == 'simulated' or log.status == 'failed':
                apply_status_to_recipient(log)
            # real twilio calls are completed later by the status webhook
        refresh_campaign(BulkCallingCampaign.objects.get(pk=campaign_id))
    finally:
        if in_thread:
            close_old_connections()


def start_campaign(campaign, background=True):
    campaign.status = 'in_progress'
    campaign.save()
    if background:
        threading.Thread(target=_run, args=(campaign.pk, True), daemon=True).start()
    else:
        _run(campaign.pk)
