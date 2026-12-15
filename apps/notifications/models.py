from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from core.models import TimeStampedModel

from .constants import (
    DEFAULT_MAX_ATTEMPTS,
    DeliveryStatus,
    NotificationAudience,
    NotificationCategory,
)


def validate_internal_path(value):
    url = (value or "").strip()
    if not url:
        return
    if any(ch in url for ch in ("\r", "\n", "\x00", "\\")):
        raise ValidationError("Notification link contains invalid characters.")
    if not url.startswith("/") or url.startswith("//"):
        raise ValidationError("Notification link must be an internal path starting with '/'.")


class EmailNotification(TimeStampedModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="email_notifications",
    )
    recipient_email = models.EmailField(db_index=True)
    category = models.CharField(
        max_length=20,
        choices=NotificationCategory.choices,
        default=NotificationCategory.TRANSACTIONAL,
        db_index=True,
    )
    event_type = models.CharField(max_length=60, db_index=True)
    dedup_key = models.CharField(
        max_length=160,
        unique=True,
        null=True,
        blank=True,
    )
    subject = models.CharField(max_length=200)
    template_name = models.CharField(max_length=120, blank=True)
    context_data = models.JSONField(default=dict, blank=True)
    status = models.CharField(
        max_length=20,
        choices=DeliveryStatus.choices,
        default=DeliveryStatus.PENDING,
        db_index=True,
    )
    attempt_count = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(
        default=DEFAULT_MAX_ATTEMPTS,
        validators=[MinValueValidator(1)],
    )
    next_retry_at = models.DateTimeField(null=True, blank=True, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=500, blank=True)
    is_retryable = models.BooleanField(default=True)

    class Meta:
        db_table = "email_notifications"
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(
                fields=["status", "next_retry_at"],
                name="email_outbox_due_idx",
            ),
            models.Index(
                fields=["event_type", "recipient_email", "created_at"],
                name="email_rate_limit_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(max_attempts__gte=1),
                name="email_max_attempts_positive",
            ),
        ]

    def __str__(self):
        return f"{self.event_type} -> {self.recipient_email} ({self.status})"


class Notification(TimeStampedModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    audience = models.CharField(
        max_length=20,
        choices=NotificationAudience.choices,
        default=NotificationAudience.CUSTOMER,
        db_index=True,
    )
    notification_type = models.CharField(max_length=50, db_index=True)
    title = models.CharField(max_length=140)
    message = models.TextField(max_length=500)
    action_url = models.CharField(
        max_length=300,
        blank=True,
        validators=[validate_internal_path],
    )
    dedup_key = models.CharField(max_length=160, null=True, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "notifications"
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(
                fields=["user", "audience", "is_read", "-created_at"],
                name="notif_user_unread_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "dedup_key"],
                name="unique_user_notification_dedup",
            ),
        ]

    def clean(self):
        super().clean()
        self.title = (self.title or "").strip()
        self.message = (self.message or "").strip()
        self.action_url = (self.action_url or "").strip()
        validate_internal_path(self.action_url)

    def save(self, *args, **kwargs):
        self.title = (self.title or "").strip()
        self.message = (self.message or "").strip()
        self.action_url = (self.action_url or "").strip()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.title} ({self.audience})"
