from django.conf import settings
from django.db import models

from core.models import TimeStampedModel


class AccountAuditLog(TimeStampedModel):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="account_audit_actions",
    )
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="account_audit_events",
    )
    target_group = models.ForeignKey(
        "auth.Group",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    action = models.CharField(max_length=50, db_index=True)
    summary = models.CharField(max_length=255)
    before_state = models.JSONField(default=dict, blank=True)
    after_state = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "account_audit_logs"
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.action}: {self.summary}"
