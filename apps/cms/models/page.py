from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse

from core.models import TimeStampedModel

from ..constants import CmsPageStatus, CmsPageType
from ..sanitizer import sanitize_cms_html


class CmsPage(TimeStampedModel):
    title = models.CharField(max_length=160)
    slug = models.SlugField(max_length=120, unique=True)
    page_type = models.CharField(
        max_length=20,
        choices=CmsPageType.choices,
        default=CmsPageType.STANDARD,
    )
    status = models.CharField(
        max_length=20,
        choices=CmsPageStatus.choices,
        default=CmsPageStatus.DRAFT,
        db_index=True,
    )
    summary = models.CharField(max_length=255, blank=True, default="")
    content = models.TextField(blank=True, default="")
    seo_title = models.CharField(max_length=70, blank=True, default="")
    seo_description = models.CharField(max_length=160, blank=True, default="")
    policy_version = models.PositiveIntegerField(default=1)
    is_legal_required = models.BooleanField(default=False)
    requires_business_review = models.BooleanField(default=False)
    show_in_header = models.BooleanField(default=False)
    show_in_footer = models.BooleanField(default=True)
    display_order = models.PositiveIntegerField(default=100)
    published_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_cms_pages",
    )

    class Meta:
        db_table = "cms_pages"
        ordering = ["display_order", "title"]
        indexes = [
            models.Index(fields=["status", "show_in_footer"], name="cms_page_pub_footer_idx"),
            models.Index(fields=["status", "page_type"], name="cms_page_pub_type_idx"),
        ]

    def clean(self):
        super().clean()
        if not self.title or not self.title.strip():
            raise ValidationError({"title": "Page title is required."})
        self.title = self.title.strip()
        self.slug = (self.slug or "").strip().lower()
        self.content = sanitize_cms_html(self.content)

    @property
    def is_published(self):
        return self.status == CmsPageStatus.PUBLISHED

    @property
    def effective_seo_title(self):
        return (self.seo_title or "").strip() or self.title

    @property
    def effective_seo_description(self):
        if (self.seo_description or "").strip():
            return self.seo_description.strip()
        if (self.summary or "").strip():
            return self.summary.strip()[:160]
        return self.title

    def get_absolute_url(self):
        return reverse("storefront:cms_page", kwargs={"slug": self.slug})

    def __str__(self):
        return f"{self.title} ({self.get_status_display()})"
