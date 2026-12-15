from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import signing
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from apps.cart.session import is_customer_user
from apps.cms.constants import ConsentSource
from apps.cms.services import record_policy_acceptances
from apps.notifications.constants import NotificationCategory
from apps.notifications.exceptions import RateLimitExceededError
from apps.notifications.models import EmailNotification
from apps.notifications.services import enqueue_transactional_email, send_security_email

User = get_user_model()
VERIFY_EMAIL_SALT = "pocket3d.account.verify_email"


def _absolute_url(request, path):
    if request is not None:
        return request.build_absolute_uri(path)
    return path


@transaction.atomic
def register_customer(form, accepted_legal_pages=None):

    user = form.save(commit=False)

    user.email = user.email.strip().lower()

    user.role = "customer"

    user.is_staff = False
    user.is_superuser = False
    user.is_active = True

    user.is_email_verified = False
    user.is_phone_verified = False

    user.set_password(
        form.cleaned_data["password1"]
    )

    user.full_clean()
    user.save()

    if accepted_legal_pages and form.cleaned_data.get("accept_policies"):
        record_policy_acceptances(
            user=user,
            pages=accepted_legal_pages,
            source=ConsentSource.REGISTRATION,
        )

    return user


@transaction.atomic
def update_customer_profile(form):

    user = form.save(commit=False)

    if "phone_number" in form.changed_data:

        user.is_phone_verified = False

    user.full_clean()
    user.save()

    return user


def make_email_verification_token(user):
    return signing.dumps(
        {
            "uid": user.pk,
            "email": user.email.strip().lower(),
            "purpose": "verify_email",
        },
        salt=VERIFY_EMAIL_SALT,
    )


def send_customer_verification_email(user, request=None, *, enforce_rate_limit=True):
    if not is_customer_user(user) or user.is_email_verified:
        return None

    email = user.email.strip().lower()
    now = timezone.now()

    if enforce_rate_limit:
        cooldown = getattr(settings, "EMAIL_VERIFICATION_RESEND_COOLDOWN", 60)
        max_per_hour = getattr(settings, "EMAIL_VERIFICATION_MAX_PER_HOUR", 5)

        if EmailNotification.objects.filter(
            event_type="account.verify_email",
            recipient_email=email,
            created_at__gte=now - timedelta(seconds=cooldown),
        ).exists():
            raise RateLimitExceededError(
                "Please wait a moment before requesting another verification email."
            )

        hourly_count = EmailNotification.objects.filter(
            event_type="account.verify_email",
            recipient_email=email,
            created_at__gte=now - timedelta(hours=1),
        ).count()
        if hourly_count >= max_per_hour:
            raise RateLimitExceededError(
                "Too many verification requests. Please try again later."
            )

    token = make_email_verification_token(user)
    path = reverse("customer:verify_email", kwargs={"token": token})
    return send_security_email(
        user=user,
        recipient_email=email,
        event_type="account.verify_email",
        subject="Verify your Pocket3D email address",
        template_name="verify_email",
        context={
            "first_name": user.first_name,
            "verification_url": _absolute_url(request, path),
        },
    )


@transaction.atomic
def verify_customer_email_token(token):
    max_age = getattr(settings, "EMAIL_VERIFICATION_MAX_AGE", 86400)
    try:
        payload = signing.loads(
            token,
            salt=VERIFY_EMAIL_SALT,
            max_age=max_age,
        )
    except signing.BadSignature:
        return None, "invalid"

    if not isinstance(payload, dict) or payload.get("purpose") != "verify_email":
        return None, "invalid"

    user = User.objects.select_for_update().filter(pk=payload.get("uid")).first()
    if user is None or not is_customer_user(user):
        return None, "invalid"

    if user.email.strip().lower() != (payload.get("email") or "").strip().lower():
        return None, "invalid"

    if user.is_email_verified:
        return user, "already_verified"

    user.is_email_verified = True
    user.save(update_fields=["is_email_verified", "updated_at"])
    return user, "verified"


def send_customer_password_reset_email(email, request=None):
    normalized = (email or "").strip().lower()
    if not normalized:
        return None
    user = User.objects.filter(
        email__iexact=normalized,
        role="customer",
        is_active=True,
        is_staff=False,
        is_superuser=False,
    ).first()
    if user is None:
        return None

    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    path = reverse(
        "customer:password_reset_confirm",
        kwargs={"uidb64": uidb64, "token": token},
    )
    return send_security_email(
        user=user,
        recipient_email=user.email,
        event_type="account.password_reset",
        subject="Reset your Pocket3D password",
        template_name="password_reset",
        context={
            "first_name": user.first_name,
            "reset_url": _absolute_url(request, path),
        },
    )


def resolve_password_reset_user(uidb64, token):
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.filter(pk=uid).first()
    except (TypeError, ValueError, OverflowError):
        return None
    if user is None or not is_customer_user(user):
        return None
    if not default_token_generator.check_token(user, token):
        return None
    return user


def send_password_changed_email(user):
    if not is_customer_user(user):
        return None
    return enqueue_transactional_email(
        user=user,
        recipient_email=user.email,
        event_type="account.password_changed",
        subject="Your Pocket3D password was changed",
        template_name="password_changed",
        context_data={
            "first_name": user.first_name,
            "email": user.email,
        },
        category=NotificationCategory.SECURITY,
    )
