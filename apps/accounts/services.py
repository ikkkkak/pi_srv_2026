import math
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework.exceptions import Throttled, ValidationError
from rest_framework_simplejwt.tokens import RefreshToken

from .models import PhoneCode, User
from .sms import send_sms

CODE_MESSAGES = {
    User.Language.FRENCH: "Balagh : votre code est {code}. Il expire dans {minutes} minutes.",
    User.Language.ARABIC: "بلاغ: رمزك هو {code}. تنتهي صلاحيته بعد {minutes} دقائق.",
    User.Language.ENGLISH: "Balagh: your code is {code}. It expires in {minutes} minutes.",
}


def _hash_code(phone, code):
    return salted_hmac("accounts.phone-code", f"{phone}:{code}", algorithm="sha256").hexdigest()


def _lock_phone(phone):
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [phone])


def _check_sending_limits(phone, now):
    recent = PhoneCode.objects.filter(phone=phone, created_at__gt=now - timedelta(hours=1))
    latest = recent.first()
    if latest is None:
        return
    available_at = latest.created_at + settings.OTP_RESEND_DELAY
    if available_at > now:
        raise Throttled(wait=math.ceil((available_at - now).total_seconds()))
    if recent.count() >= settings.OTP_MAX_PER_HOUR:
        available_at = recent.last().created_at + timedelta(hours=1)
        raise Throttled(wait=math.ceil((available_at - now).total_seconds()))


def request_code(phone, language=User.Language.FRENCH):
    now = timezone.now()
    code = f"{secrets.randbelow(10**settings.OTP_LENGTH):0{settings.OTP_LENGTH}d}"
    with transaction.atomic():
        _lock_phone(phone)
        _check_sending_limits(phone, now)
        PhoneCode.objects.create(
            phone=phone,
            code_hash=_hash_code(phone, code),
            expires_at=now + settings.OTP_LIFETIME,
        )
    user = User.objects.filter(phone=phone).first()
    if user is None or (user.is_active and user.signs_in_with_code):
        minutes = int(settings.OTP_LIFETIME.total_seconds() // 60)
        send_sms(phone, CODE_MESSAGES[language].format(code=code, minutes=minutes))
    return code


def _consume_code(phone, code):
    with transaction.atomic():
        _lock_phone(phone)
        latest = PhoneCode.objects.filter(phone=phone).first()
        now = timezone.now()
        if (
            latest is None
            or latest.used_at is not None
            or latest.expires_at <= now
            or latest.attempts >= settings.OTP_MAX_ATTEMPTS
        ):
            return False
        if not constant_time_compare(latest.code_hash, _hash_code(phone, code)):
            latest.attempts += 1
            latest.save(update_fields=["attempts"])
            return False
        latest.used_at = now
        latest.save(update_fields=["used_at"])
        return True


def verify_code(phone, code, language=User.Language.FRENCH):
    error = ValidationError({"code": ["This code is invalid or has expired."]})
    if not _consume_code(phone, code):
        raise error
    user, created = User.objects.get_or_create(
        phone=phone,
        defaults={"password": "!", "language": language},
    )
    if not (user.is_active and user.signs_in_with_code):
        raise error
    return user, created


def issue_tokens(user):
    refresh = RefreshToken.for_user(user)
    refresh["role"] = user.role
    User.objects.filter(pk=user.pk).update(last_login=timezone.now())
    return {"access": str(refresh.access_token), "refresh": str(refresh)}
