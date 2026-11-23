"""Accounts: the app and the dashboard as two sides, sign-up with a checked email, and "Forgot password".

Two sides. Citizens use the app; officials (Gram Panchayat, Zilla Parishad, departments) use the dashboard. One
mobile number may have one account on each side, so an officer can also sign up in the app with their own number.
Sign-in sends `platform: "app"` or `"dashboard"`; a mobile number then means the account on that side, and an
account from the other side is refused with code `wrong_platform`. Without `platform` (older app builds) both
sides work and a mobile number means the citizen account first.

Sign-up (app): the person gets a 6-digit code at the email address they typed, and the account is only created
with that code, so every new app account has a checked email.

Forgot password (app): a 6-digit code goes to the citizen account's mobile number by SMS (Twilio); when SMS is
not set up, or fails, it goes to the account's checked email. Without either, and only while DEBUG is on, the
code is written to the backend log, so the flows can be tried on this laptop.

Codes are stored hashed, work for 10 minutes and 5 tries, only the newest one works, and a number or address gets
at most 3 codes an hour.
"""
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db.models import Case, F, IntegerField, Value, When
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from .calling import normalize_phone
from .models import EmailCode, PasswordResetCode, User
from .permissions import ADMIN_ROLES
from .twilio_service import twilio_service

logger = logging.getLogger(__name__)

CODE_MINUTES = 10
MAX_TRIES = 5
MAX_CODES_PER_HOUR = 3
PLATFORMS = ('app', 'dashboard')
# addresses that cannot receive mail: placeholders of older accounts and the reserved example/test names
NO_MAIL_DOMAINS = {'example.com', 'example.org', 'example.net'}
NO_MAIL_ENDINGS = ('.local', '.test', '.invalid', '.localhost', '.example')

SMS_TEXT = {
    'english': 'Niti Nidhi: your password reset code is {code}. It works for {m} minutes. Do not share it with anyone.',
    'hindi': 'नीति निधि: पासवर्ड बदलने का आपका कोड {code} है। यह {m} मिनट तक चलेगा। इसे किसी को न बताएं।',
    'marathi': 'नीती निधी: पासवर्ड बदलण्यासाठी तुमचा कोड {code} आहे. तो {m} मिनिटे चालेल. तो कोणालाही सांगू नका.',
}

EMAIL_TEXT = {
    'signup': {
        'english': ('Niti Nidhi: your verification code',
                    'Your Niti Nidhi verification code is {code}.\n\nEnter it in the app to finish creating your account. '
                    'It works for {m} minutes.\n\nIf you did not ask for this, you can ignore this email.'),
        'hindi': ('नीति निधि: आपका सत्यापन कोड',
                  'आपका नीति निधि सत्यापन कोड {code} है।\n\nखाता बनाने के लिए इसे ऐप में लिखें। यह {m} मिनट तक चलेगा।\n\n'
                  'अगर आपने यह नहीं मांगा, तो इस ईमेल को अनदेखा करें।'),
        'marathi': ('नीती निधी: तुमचा पडताळणी कोड',
                    'तुमचा नीती निधी पडताळणी कोड {code} आहे.\n\nखाते तयार करण्यासाठी तो ॲपमध्ये लिहा. तो {m} मिनिटे चालेल.\n\n'
                    'तुम्ही हे मागितले नसेल, तर या ईमेलकडे दुर्लक्ष करा.'),
    },
    'reset': {
        'english': ('Niti Nidhi: your password reset code',
                    'Your Niti Nidhi password reset code is {code}.\n\nEnter it in the app to set a new password. It works '
                    'for {m} minutes. Do not share it with anyone.\n\nIf you did not ask for this, you can ignore this '
                    'email; your password stays the same.'),
        'hindi': ('नीति निधि: पासवर्ड बदलने का कोड',
                  'आपका नीति निधि पासवर्ड बदलने का कोड {code} है।\n\nनया पासवर्ड रखने के लिए इसे ऐप में लिखें। यह {m} मिनट तक '
                  'चलेगा। इसे किसी को न बताएं।\n\nअगर आपने यह नहीं मांगा, तो इस ईमेल को अनदेखा करें; आपका पासवर्ड वही रहेगा।'),
        'marathi': ('नीती निधी: पासवर्ड बदलण्याचा कोड',
                    'तुमचा नीती निधी पासवर्ड बदलण्याचा कोड {code} आहे.\n\nनवीन पासवर्ड ठेवण्यासाठी तो ॲपमध्ये लिहा. तो {m} '
                    'मिनिटे चालेल. तो कोणालाही सांगू नका.\n\nतुम्ही हे मागितले नसेल, तर या ईमेलकडे दुर्लक्ष करा; तुमचा पासवर्ड '
                    'तसाच राहील.'),
    },
}

# the sender's name in the person's language, so the whole email is in one language
SENDER_NAME = {'english': 'Niti Nidhi', 'hindi': 'नीति निधि', 'marathi': 'नीती निधी'}

WRONG_SIDE = {
    'app': 'This is an officer account for the dashboard. In the app, sign in with your own citizen account, '
           'or create one with your mobile number.',
    'dashboard': 'This is a citizen account for the Niti Nidhi app. The dashboard is only for Gram Panchayat and '
                 'Zilla Parishad officers.',
}


class AuthThrottle(AnonRateThrottle):
    scope = 'auth'


# ---------------------------------------------------------------- the two sides
def platform_of(data):
    value = (data or {}).get('platform')
    return value if value in PLATFORMS else None


def on_side(user, platform):
    if platform == 'app':
        return user.role == 'citizen'
    if platform == 'dashboard':
        return user.role in ADMIN_ROLES or user.is_superuser
    return True


def side_error(user, platform):
    """Why this account cannot sign in on this platform, or None."""
    return None if on_side(user, platform) else WRONG_SIDE[platform]


def phone_variants(phone):
    """Ways a +91XXXXXXXXXX number may be stored on older accounts."""
    if phone.startswith('+91'):
        return [phone, phone[1:], phone[3:]]
    return [phone, phone.lstrip('+')]


def user_for_mobile(raw, platform=None):
    """(active account with this mobile number on this side or None, normalised number or None).
    Without a platform the citizen account comes first."""
    phone = normalize_phone(str(raw or '').strip())
    if not phone:
        return None, None
    qs = User.objects.filter(phone_number__in=phone_variants(phone), is_active=True)
    if platform == 'app':
        qs = qs.filter(role='citizen')
    elif platform == 'dashboard':
        qs = qs.exclude(role='citizen')
    qs = qs.annotate(side=Case(When(role='citizen', then=Value(0)), default=Value(1), output_field=IntegerField()))
    return qs.order_by('side', 'date_joined').first(), phone


def citizen_mobile_taken(phone):
    return User.objects.filter(role='citizen', phone_number__in=phone_variants(phone)).exists()


def username_for_login(login, platform=None):
    """Citizens sign in with their mobile number (usually also their username); officials with their username.
    A mobile number works on both sides and means the account on the side being signed in to."""
    login = str(login or '').strip()
    if not login:
        return login
    direct = User.objects.filter(username=login).first()
    if direct and on_side(direct, platform):
        return login
    user, _ = user_for_mobile(login, platform)
    return user.username if user else login


# ---------------------------------------------------------------- email
def email_ready():
    """Can we send real email? (Tests and local experiments use non-SMTP backends, which always can.)"""
    if not settings.EMAIL_BACKEND.endswith('smtp.EmailBackend'):
        return True
    return bool(settings.EMAIL_HOST and settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD)


def can_receive_mail(address):
    address = (address or '').strip().lower()
    if '@' not in address:
        return False
    domain = address.rsplit('@', 1)[1]
    return domain not in NO_MAIL_DOMAINS and not domain.endswith(NO_MAIL_ENDINGS)


def mask_email(address):
    local, _, domain = (address or '').partition('@')
    return f'{local[:2]}{"*" * max(len(local) - 2, 3)}@{domain}' if domain else address


def _mask_phone(phone):
    return f'{phone[:-6]}xxxx{phone[-2:]}' if phone and len(phone) > 6 else phone


def send_code_email(to, purpose, code, language):
    """The code email, entirely in the person's language: sender name, subject and text."""
    language = language if language in EMAIL_TEXT[purpose] else 'english'
    subject, body = EMAIL_TEXT[purpose][language]
    sender = f'{SENDER_NAME[language]} <{settings.EMAIL_HOST_USER}>' if settings.EMAIL_HOST_USER else settings.DEFAULT_FROM_EMAIL
    try:
        send_mail(subject, body.format(code=code, m=CODE_MINUTES), sender, [to], fail_silently=False)
        return True
    except Exception as e:  # SMTP refused, wrong app password, no internet...
        logger.warning('Could not email a %s code to %s: %s', purpose, mask_email(to), e)
        return False


# ---------------------------------------------------------------- codes
def _error(code, detail, status=400, **extra):
    return Response({'code': code, 'detail': detail, **extra}, status=status)


def _new_code():
    return f'{secrets.randbelow(10 ** 6):06d}'


def _language(request, user=None):
    """The language chosen in the app (sent with the request); else the one saved in the person's profile."""
    lang = request.data.get('language')
    if lang in SMS_TEXT:
        return lang
    saved = getattr(getattr(user, 'profile', None), 'language', None) if user else None
    return saved if saved in SMS_TEXT else 'english'


def _check_code(entry, code, now):
    """None when `code` matches the unused, unexpired `entry` (the caller then marks it used), else an error."""
    if not entry or entry.expires_at <= now:
        return _error('code_expired', 'This code has expired. Ask for a new one.')
    # count the try first, in one UPDATE, so parallel guesses cannot get past the limit
    if not type(entry).objects.filter(pk=entry.pk, attempts__lt=MAX_TRIES).update(attempts=F('attempts') + 1):
        type(entry).objects.filter(pk=entry.pk).update(used_at=now)
        return _error('too_many_tries', 'Too many wrong tries. Ask for a new code.')
    entry.refresh_from_db(fields=['attempts'])
    if not check_password(str(code or '').strip(), entry.code_hash):
        if entry.attempts >= MAX_TRIES:
            type(entry).objects.filter(pk=entry.pk).update(used_at=now)
            return _error('too_many_tries', 'Too many wrong tries. Ask for a new code.')
        return _error('wrong_code', 'That code is not right.', tries_left=MAX_TRIES - entry.attempts)
    return None


# ---------------------------------------------------------------- sign-up email check
@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([AuthThrottle])
def signup_code(request):
    """Step 1 of app sign-up: email a code to the address typed in the form."""
    email = str(request.data.get('email') or '').strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        email = ''
    if not email or not can_receive_mail(email):
        return _error('bad_email', 'Enter a valid email address.')
    phone = normalize_phone(str(request.data.get('mobile') or ''))
    if not phone or not phone.startswith('+91') or len(phone) != 13:
        return _error('bad_mobile', 'Enter a valid 10-digit mobile number.')
    if citizen_mobile_taken(phone):
        return _error('mobile_taken', 'This mobile number already has an app account. Sign in, or use Forgot password.')
    channel = 'email' if email_ready() else ('log' if settings.DEBUG else 'off')
    if channel == 'off':
        logger.warning('Sign-up code asked for %s, but email is not set up (EMAIL_HOST_USER/PASSWORD)', mask_email(email))
        return _error('email_off', 'Email codes are not set up yet.', status=503)

    now = timezone.now()
    codes = EmailCode.objects.filter(email=email, purpose='signup')
    if codes.filter(created_at__gte=now - timedelta(hours=1)).count() >= MAX_CODES_PER_HOUR:
        return _error('too_many_codes', 'Too many codes for this address. Try again in an hour.', status=429)
    code = _new_code()
    codes.filter(used_at__isnull=True).update(used_at=now)  # only the newest works
    EmailCode.objects.create(email=email, purpose='signup', code_hash=make_password(code),
                             expires_at=now + timedelta(minutes=CODE_MINUTES))
    if channel == 'email':
        if not send_code_email(email, 'signup', code, _language(request)):
            return _error('send_failed', 'The email could not be sent. Check the address and try again.', status=502)
    else:
        logger.warning('SIGN-UP EMAIL CODE for %s: %s  -- email is off until EMAIL_HOST_USER/PASSWORD are set; '
                       'shown here only because DEBUG is on', mask_email(email), code)
    return Response({'sent': True, 'via': channel, 'to': mask_email(email), 'minutes': CODE_MINUTES})


def signup_code_problem(email, code):
    """Step 2, used by POST /api/users/register/: None when the code for this address is right, else an error."""
    entry = EmailCode.objects.filter(email=(email or '').strip().lower(), purpose='signup',
                                     used_at__isnull=True).order_by('-created_at').first()
    if not str(code or '').strip():
        return _error('need_code', 'Enter the 6-digit code we emailed you.')
    return _check_code(entry, code, timezone.now())


def use_up_signup_codes(email):
    EmailCode.objects.filter(email=(email or '').strip().lower(), purpose='signup',
                             used_at__isnull=True).update(used_at=timezone.now())


# ---------------------------------------------------------------- forgot password
def _default_channel():
    if twilio_service.client:
        return 'sms'
    if email_ready():
        return 'email'
    return 'log' if settings.DEBUG else 'off'


def _deliver_reset(user, phone, code, language):
    """(how the code went out: sms/email/log, masked address or None); ('failed'|'none', None) when it could not."""
    if twilio_service.client:
        sent = twilio_service.send_sms(phone, SMS_TEXT[language].format(code=code, m=CODE_MINUTES))
        if sent.get('success'):
            logger.info('Password reset code sent by SMS to %s (%s)', user.username, _mask_phone(phone))
            return 'sms', None
        logger.warning('Password reset SMS to %s failed: %s', _mask_phone(phone), sent.get('error'))
    if user.email_verified and can_receive_mail(user.email) and email_ready():
        if send_code_email(user.email, 'reset', code, language):
            logger.info('Password reset code emailed to %s (%s)', user.username, mask_email(user.email))
            return 'email', mask_email(user.email)
        return 'failed', None
    if settings.DEBUG:
        logger.warning('PASSWORD RESET CODE for %s (%s): %s  -- no SMS or checked email to send it to; '
                       'shown here only because DEBUG is on', user.username, _mask_phone(phone), code)
        return 'log', None
    return ('failed' if twilio_service.client else 'none'), None


@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([AuthThrottle])
def forgot_password(request):
    user, phone = user_for_mobile(request.data.get('mobile'), 'app')
    if not phone:
        return _error('bad_mobile', 'Enter a valid 10-digit mobile number.')
    channel = _default_channel()
    if channel == 'off':
        logger.warning('Password reset asked for %s, but neither SMS nor email is set up', _mask_phone(phone))
        return _error('reset_off', 'Password reset codes are not set up yet.', status=503)
    if not user:  # same reply as for a real account
        return Response({'sent': True, 'via': channel, 'minutes': CODE_MINUTES})

    now = timezone.now()
    if PasswordResetCode.objects.filter(user=user, created_at__gte=now - timedelta(hours=1)).count() >= MAX_CODES_PER_HOUR:
        return _error('too_many_codes', 'Too many codes for this number. Try again in an hour.', status=429)
    code = _new_code()
    PasswordResetCode.objects.filter(user=user, used_at__isnull=True).update(used_at=now)  # only the newest works
    PasswordResetCode.objects.create(user=user, code_hash=make_password(code), expires_at=now + timedelta(minutes=CODE_MINUTES))
    via, to = _deliver_reset(user, phone, code, _language(request, user))
    if via == 'none':
        return _error('no_channel', 'This account has no checked email, and SMS is not set up.', status=503)
    if via == 'failed':
        return _error('send_failed', 'The code could not be sent. Try again in a little while.', status=502)
    reply = {'sent': True, 'via': via, 'minutes': CODE_MINUTES}
    if to:
        reply['to'] = to
    return Response(reply)


@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([AuthThrottle])
def reset_password(request):
    user, _ = user_for_mobile(request.data.get('mobile'), 'app')
    password = str(request.data.get('password') or '')
    now = timezone.now()
    entry = user and PasswordResetCode.objects.filter(user=user, used_at__isnull=True).order_by('-created_at').first()
    problem = _check_code(entry, request.data.get('code'), now)
    if problem:
        return problem
    try:
        validate_password(password, user)
    except ValidationError as e:  # the code stays usable for a stronger password
        return _error('weak_password', ' '.join(e.messages), password=list(e.messages))
    user.set_password(password)
    user.save(update_fields=['password'])
    PasswordResetCode.objects.filter(user=user, used_at__isnull=True).update(used_at=now)
    logger.info('Password reset with a code for %s', user.username)
    return Response({'reset': True})


# ------------------------------------------------------------------ officials: own password, panchayat logins
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def change_password(request):
    """A signed-in person sets a new password (the dashboard asks for this after a password someone else made).
    Officials can add their name and mobile number at the same time."""
    user = request.user
    if not user.check_password(str(request.data.get('old_password') or '')):
        return _error('wrong_password', 'The current password is not right.')
    new = str(request.data.get('new_password') or '')
    try:
        validate_password(new, user)
    except ValidationError as e:
        return _error('weak_password', ' '.join(e.messages), password=list(e.messages))
    changed = ['password', 'must_change_password', 'updated_at']
    for field in ('first_name', 'last_name'):
        value = str(request.data.get(field) or '').strip()[:150]
        if value:
            setattr(user, field, value)
            changed.append(field)
    raw_phone = str(request.data.get('phone_number') or '').strip()
    if raw_phone and user.role != 'citizen':
        phone = normalize_phone(raw_phone)
        if not phone:
            return _error('bad_phone', 'Enter a 10-digit mobile number.')
        if User.objects.exclude(pk=user.pk).exclude(role='citizen').filter(phone_number=phone).exists():
            return _error('phone_taken', 'Another official account already uses this mobile number.')
        user.phone_number = phone
        changed.append('phone_number')
    user.set_password(new)
    user.must_change_password = False
    user.save(update_fields=changed)
    logger.info('%s set a new password', user.username)
    return Response({'changed': True})


def _zp_only(request):
    if request.user.role != 'zilla_parishad_admin':
        return Response({'detail': 'Only the Zilla Parishad manages Gram Panchayat logins.'}, status=403)
    return None


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def panchayat_accounts(request):
    """GET: every village with its Gram Panchayat login. POST {location}: a login for a village without one; the
    answer holds its password once (it must be changed at the first sign-in)."""
    from .models import Location
    from .panchayats import account_of, create_for, overview, villages
    denied = _zp_only(request)
    if denied:
        return denied
    if request.method == 'GET':
        return Response(overview())
    loc = villages().filter(pk=request.data.get('location')).first() if request.data.get('location') else None
    if not loc:
        return _error('no_village', 'Choose a village.')
    if account_of(loc):
        return _error('has_login', f'{loc.name} already has a Gram Panchayat login.')
    user, password = create_for(loc)
    logger.info('%s made the Gram Panchayat login %s', request.user.username, user.username)
    return Response({'user_id': str(user.id), 'username': user.username, 'password': password, 'village': loc.name},
                    status=201)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def panchayat_account_reset(request, user_id):
    from .panchayats import GP_ROLE, reset
    denied = _zp_only(request)
    if denied:
        return denied
    user = User.objects.filter(pk=user_id, role=GP_ROLE).first()
    if not user:
        return _error('not_found', 'No such Gram Panchayat login.', status=404)
    password = reset(user)
    logger.info('%s reset the password of %s', request.user.username, user.username)
    return Response({'username': user.username, 'password': password})
