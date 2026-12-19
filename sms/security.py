import logging
import smtplib
from base64 import b64encode
from datetime import timedelta
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .access import active_memberships
from .identity import contact_lookup
from .models import GroupReporter, Membership, SecurityAttempt

logger = logging.getLogger(__name__)


def needs_mfa(user):
    return (
        user.is_superuser
        or active_memberships(user).filter(role=Membership.Role.ADMIN).exists()
        or GroupReporter.objects.filter(user=user).exists()
    )


class AdminMFAMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if (
            settings.REQUIRE_ADMIN_MFA
            and request.user.is_authenticated
            and request.resolver_match.url_name not in {"verify_mfa", "logout", "set_language"}
            and not request.user.is_verified()
            and needs_mfa(request.user)
        ):
            target = request.get_full_path() if request.method == "GET" else reverse("home")
            return redirect(reverse("verify_mfa", query={"next": target}))
        return None


def attempt_key(purpose, value):
    return salted_hmac(f"sms.security.{purpose}", value, algorithm="sha256").hexdigest()


@transaction.atomic
def record_attempt(key, limit, minutes):
    now = timezone.now()
    window_end = now + timedelta(minutes=minutes)
    attempt, created = SecurityAttempt.objects.select_for_update().get_or_create(
        key=key, defaults={"expires_at": window_end, "count": 1},
    )
    if created:
        return True
    if attempt.expires_at <= now:
        attempt.expires_at = window_end
        attempt.count = 0
    if attempt.count >= limit:
        return False
    attempt.count += 1
    attempt.save(update_fields=["expires_at", "count"])
    return True


def contact_key(contact):
    try:
        return next(iter(contact_lookup(contact).values()))
    except ValidationError:
        return contact.strip().lower()


class RecoveryTokenGenerator(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        return f"{super()._make_hash_value(user, timestamp)}|{user.phone or ''}"


recovery_token = RecoveryTokenGenerator()


def send_reset_link(channel, destination, link):
    body = f"Use this link to reset your school portal password within 15 minutes: {link}"
    try:
        if channel == "email":
            send_mail("Reset your school portal password", body, None, [destination])
            return
        if settings.DEVELOPMENT and settings.EMAIL_BACKEND == "django.core.mail.backends.console.EmailBackend":
            send_mail("Development SMS recovery", body, None, [f"{destination}@sms.example.test"])
            return
        sid = settings.TWILIO_ACCOUNT_SID
        if not (sid and settings.TWILIO_AUTH_TOKEN and settings.TWILIO_SENDER):
            logger.warning("SMS recovery delivery is not configured")
            return
        authorization = b64encode(f"{sid}:{settings.TWILIO_AUTH_TOKEN}".encode()).decode()
        request = Request(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            data=urlencode({"From": settings.TWILIO_SENDER, "To": destination, "Body": body}).encode(),
            headers={"Authorization": f"Basic {authorization}"},
        )
        with urlopen(request, timeout=5):
            pass
    except (OSError, smtplib.SMTPException):
        # Provider details may include recipient information. Keep them out of logs.
        logger.warning("Password recovery delivery failed for channel %s", channel)
