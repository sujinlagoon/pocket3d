from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import TimeStampedModel

from ..constants import ConsentSource


class PolicyAcceptance(TimeStampedModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="policy_acceptances",
    )
    page = models.ForeignKey(
        "cms.CmsPage",
        on_delete=models.PROTECT,
        related_name="acceptances",
    )
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.PROTECT,
        related_name="policy_acceptances",
        null=True,
        blank=True,
    )
    page_slug = models.CharField(max_length=120)
    policy_title = models.CharField(max_length=160)
    policy_version = models.PositiveIntegerField()
    source = models.CharField(max_length=20, choices=ConsentSource.choices)
    accepted_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "cms_policy_acceptances"
        ordering = ["-accepted_at", "-pk"]
        indexes = [
            models.Index(fields=["user", "-accepted_at"], name="cms_accept_user_idx"),
            models.Index(fields=["page_slug", "policy_version"], name="cms_accept_page_ver_idx"),
        ]

    def __str__(self):
        return f"{self.user_id} accepted {self.page_slug} v{self.policy_version} ({self.source})"
