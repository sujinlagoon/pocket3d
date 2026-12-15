import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone

from .constants import (
    DEFAULT_MAX_ATTEMPTS,
    DeliveryStatus,
    NotificationAudience,
    NotificationCategory,
    RETRY_BACKOFF_MINUTES,
)
from .exceptions import MarketingConsentError
from .models import EmailNotification, Notification, validate_internal_path

logger = logging.getLogger("apps.notifications")
User = get_user_model()


def _sanitize_error(exc):
    msg = f"{type(exc).__name__}: {exc}".replace("\r", " ").replace("\n", " ").strip()
    return msg[:480]


def _render_email_bodies(template_name, context):
    full_context = {
        "app_name": getattr(settings, "APP_NAME", "Pocket3D"),
        **context,
    }
    text_body = render_to_string(f"emails/{template_name}.txt", full_context)
    html_body = render_to_string(f"emails/{template_name}.html", full_context)
    return text_body, html_body


def _send_email_message(*, recipient_email, subject, template_name, context):
    text_body, html_body = _render_email_bodies(template_name, context)
    message = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[recipient_email],
    )
    message.attach_alternative(html_body, "text/html")
    message.send(fail_silently=False)


def deliver_email_notification(notification_id, *, force_retry=False):
    with transaction.atomic():
        notif = (
            EmailNotification.objects.select_for_update()
            .filter(pk=notification_id)
            .first()
        )
        if notif is None or notif.status == DeliveryStatus.SENT:
            return notif
        if not notif.is_retryable and notif.attempt_count > 0:
            return notif
        if not force_retry and notif.attempt_count >= notif.max_attempts:
            return notif

        now = timezone.now()
        try:
            _send_email_message(
                recipient_email=notif.recipient_email,
                subject=notif.subject,
                template_name=notif.template_name,
                context=notif.context_data or {},
            )
        except Exception as exc:
            notif.attempt_count += 1
            notif.last_error = _sanitize_error(exc)
            if notif.attempt_count >= notif.max_attempts:
                notif.status = DeliveryStatus.FAILED
                notif.next_retry_at = None
            else:
                notif.status = DeliveryStatus.RETRYING
                backoff_idx = min(notif.attempt_count - 1, len(RETRY_BACKOFF_MINUTES) - 1)
                notif.next_retry_at = now + timedelta(minutes=RETRY_BACKOFF_MINUTES[backoff_idx])
            notif.save(
                update_fields=[
                    "attempt_count",
                    "last_error",
                    "status",
                    "next_retry_at",
                    "updated_at",
                ]
            )
            logger.warning(
                "Email delivery deferred id=%s event=%s status=%s attempts=%s error=%s",
                notif.pk,
                notif.event_type,
                notif.status,
                notif.attempt_count,
                notif.last_error,
            )
            return notif

        notif.attempt_count += 1
        notif.status = DeliveryStatus.SENT
        notif.sent_at = now
        notif.next_retry_at = None
        notif.last_error = ""
        notif.save(
            update_fields=[
                "attempt_count",
                "status",
                "sent_at",
                "next_retry_at",
                "last_error",
                "updated_at",
            ]
        )
        logger.info(
            "Email delivered id=%s event=%s attempts=%s",
            notif.pk,
            notif.event_type,
            notif.attempt_count,
        )
        return notif


def enqueue_transactional_email(
    *,
    user,
    recipient_email,
    event_type,
    subject,
    template_name,
    context_data,
    dedup_key=None,
    category=NotificationCategory.TRANSACTIONAL,
    deliver_now=True,
):
    if not recipient_email:
        return None
    if dedup_key:
        existing = EmailNotification.objects.filter(dedup_key=dedup_key).first()
        if existing is not None:
            return existing
    try:
        with transaction.atomic():
            notif = EmailNotification.objects.create(
                user=user,
                recipient_email=recipient_email.strip().lower(),
                category=category,
                event_type=event_type,
                dedup_key=dedup_key,
                subject=subject[:200],
                template_name=template_name,
                context_data=context_data,
                status=DeliveryStatus.PENDING,
                max_attempts=DEFAULT_MAX_ATTEMPTS,
                next_retry_at=timezone.now(),
                is_retryable=True,
            )
    except IntegrityError:
        if dedup_key:
            return EmailNotification.objects.filter(dedup_key=dedup_key).first()
        raise

    if deliver_now:
        transaction.on_commit(
            lambda nid=notif.pk: deliver_email_notification(nid),
            robust=True,
        )
    return notif


def send_security_email(*, user, recipient_email, event_type, subject, template_name, context):
    """Send security token emails without persisting raw secrets/tokens in DB logs."""
    notif = EmailNotification.objects.create(
        user=user,
        recipient_email=recipient_email.strip().lower(),
        category=NotificationCategory.SECURITY,
        event_type=event_type,
        subject=subject[:200],
        template_name=template_name,
        context_data={},
        status=DeliveryStatus.PENDING,
        max_attempts=1,
        is_retryable=False,
    )

    def _dispatch():
        now = timezone.now()
        try:
            _send_email_message(
                recipient_email=notif.recipient_email,
                subject=subject,
                template_name=template_name,
                context=context,
            )
        except Exception as exc:
            err = _sanitize_error(exc)
            EmailNotification.objects.filter(pk=notif.pk).update(
                attempt_count=1,
                status=DeliveryStatus.FAILED,
                last_error=err,
                updated_at=now,
            )
            logger.warning(
                "Security email failed id=%s event=%s error=%s",
                notif.pk,
                event_type,
                err,
            )
        else:
            EmailNotification.objects.filter(pk=notif.pk).update(
                attempt_count=1,
                status=DeliveryStatus.SENT,
                sent_at=now,
                last_error="",
                updated_at=now,
            )
            logger.info("Security email sent id=%s event=%s", notif.pk, event_type)

    transaction.on_commit(_dispatch, robust=True)
    return notif


def send_promotional_email(*, user, subject, template_name, context_data, dedup_key=None):
    if user is None or not getattr(user, "email_marketing_consent", False):
        raise MarketingConsentError(
            "Promotional email requires explicit customer marketing consent."
        )
    return enqueue_transactional_email(
        user=user,
        recipient_email=user.email,
        event_type="marketing.promotional",
        subject=subject,
        template_name=template_name,
        context_data=context_data,
        dedup_key=dedup_key,
        category=NotificationCategory.PROMOTIONAL,
    )


def create_in_app_notification(
    *,
    user,
    audience,
    notification_type,
    title,
    message,
    action_url="",
    dedup_key=None,
):
    if user is None or not getattr(user, "pk", None):
        return None
    validate_internal_path(action_url)
    if dedup_key:
        existing = Notification.objects.filter(user=user, dedup_key=dedup_key).first()
        if existing is not None:
            return existing
    try:
        with transaction.atomic():
            return Notification.objects.create(
                user=user,
                audience=audience,
                notification_type=notification_type,
                title=title[:140],
                message=message[:500],
                action_url=action_url,
                dedup_key=dedup_key,
            )
    except IntegrityError:
        if dedup_key:
            return Notification.objects.filter(user=user, dedup_key=dedup_key).first()
        raise


def notify_staff_operational(
    *,
    permission_codename,
    notification_type,
    title,
    message,
    action_url="",
    dedup_prefix=None,
):
    staff_users = list(
        User.objects.filter(is_active=True, is_staff=True).filter(
            Q(is_superuser=True)
            | Q(user_permissions__codename=permission_codename)
            | Q(groups__permissions__codename=permission_codename)
        ).distinct()
    )
    created = []
    for staff in staff_users:
        dkey = f"{dedup_prefix}:user:{staff.pk}" if dedup_prefix else None
        notif = create_in_app_notification(
            user=staff,
            audience=NotificationAudience.STAFF,
            notification_type=notification_type,
            title=title,
            message=message,
            action_url=action_url,
            dedup_key=dkey,
        )
        if notif is not None:
            created.append(notif)
    return created


@transaction.atomic
def mark_notification_read(*, user, notification_id, audience):
    notif = (
        Notification.objects.select_for_update()
        .filter(pk=notification_id, user=user, audience=audience)
        .first()
    )
    if notif is None:
        return None
    if not notif.is_read:
        notif.is_read = True
        notif.read_at = timezone.now()
        notif.save(update_fields=["is_read", "read_at", "updated_at"])
    return notif


@transaction.atomic
def mark_all_notifications_read(*, user, audience):
    now = timezone.now()
    return Notification.objects.filter(
        user=user,
        audience=audience,
        is_read=False,
    ).update(is_read=True, read_at=now, updated_at=now)
