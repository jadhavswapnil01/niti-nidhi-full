"""Uploads that are safe to send twice.

On village internet the phone often sends a file, the server saves it, and the answer is lost on the way back. The
app then tries again (lib/uploadCore.js) with the same X-Idempotency-Key header. replay_or_run() gives that retry the
answer the first request got, instead of saving a second job application or a second complaint photo.

Keys are per person and per endpoint, so one citizen can never see another's answer by sending the same key.
"""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.response import Response

from .models import UploadReceipt

KEEP = timedelta(days=7)


def replay_or_run(request, endpoint, run):
    """run() makes the real Response; a successful one is remembered under the request's key."""
    key = str(request.headers.get('X-Idempotency-Key') or '').strip()[:64]
    user = request.user
    if not key or not user.is_authenticated:
        return run()
    found = UploadReceipt.objects.filter(user=user, key=key, endpoint=endpoint).first()
    if found:
        return Response(found.body, status=found.status)
    response = run()
    if 200 <= response.status_code < 300:
        try:
            with transaction.atomic():
                UploadReceipt.objects.create(user=user, key=key, endpoint=endpoint, status=response.status_code,
                                             body=response.data)
        except IntegrityError:  # the same retry arrived twice at once; the first one's answer is kept
            pass
        UploadReceipt.objects.filter(user=user, created_at__lt=timezone.now() - KEEP).delete()
    return response
