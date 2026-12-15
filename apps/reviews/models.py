from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from core.models import TimeStampedModel

from .constants import MAX_RATING, MIN_RATING, ReviewStatus


class ProductReview(TimeStampedModel):
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    order_item = models.ForeignKey(
        "orders.OrderItem",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviews",
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(MIN_RATING), MaxValueValidator(MAX_RATING)],
    )
    title = models.CharField(max_length=140)
    description = models.TextField(max_length=2000)
    is_verified_purchase = models.BooleanField(default=True, db_index=True)
    status = models.CharField(
        max_length=20,
        choices=ReviewStatus.choices,
        default=ReviewStatus.PENDING,
        db_index=True,
    )
    moderation_reason = models.CharField(max_length=255, blank=True)
    moderated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="moderated_reviews",
    )
    moderated_at = models.DateTimeField(null=True, blank=True)
    merchant_response = models.TextField(max_length=1000, blank=True)
    merchant_responded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="responded_reviews",
    )
    merchant_responded_at = models.DateTimeField(null=True, blank=True)
    customer_edited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "product_reviews"
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(
                fields=["product", "status", "-created_at"],
                name="review_prod_status_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "product"],
                name="unique_customer_product_review",
            ),
            models.CheckConstraint(
                condition=Q(rating__gte=MIN_RATING, rating__lte=MAX_RATING),
                name="review_valid_rating_range",
            ),
        ]

    def clean(self):
        super().clean()
        self.title = (self.title or "").strip()
        self.description = (self.description or "").strip()
        if not self.title:
            raise ValidationError({"title": "Review title is required."})
        if not self.description:
            raise ValidationError({"description": "Review description is required."})
        if self.rating is None or not (MIN_RATING <= self.rating <= MAX_RATING):
            raise ValidationError({"rating": "Rating must be between 1 and 5."})

    def save(self, *args, **kwargs):
        self.title = (self.title or "").strip()
        self.description = (self.description or "").strip()
        super().save(*args, **kwargs)

    @property
    def author_display_name(self):
        first = (self.user.first_name or "").strip()
        last = (self.user.last_name or "").strip()
        if first and last:
            return f"{first} {last[0].upper()}."
        if first:
            return first
        return "Verified Customer" if self.is_verified_purchase else "Pocket3D Customer"

    @property
    def can_customer_edit(self):
        return self.status in (ReviewStatus.PENDING, ReviewStatus.APPROVED)

    def __str__(self):
        return f"{self.product.name} · {self.rating}★ ({self.status})"


class ReviewImage(TimeStampedModel):
    review = models.ForeignKey(
        ProductReview,
        on_delete=models.CASCADE,
        related_name="images",
    )
    image = models.ImageField(upload_to="reviews/images/%Y/%m/")
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "review_images"
        ordering = ["sort_order", "pk"]

    def __str__(self):
        return f"Review #{self.review_id} image #{self.pk}"


class ReviewModerationAudit(TimeStampedModel):
    review = models.ForeignKey(
        ProductReview,
        on_delete=models.CASCADE,
        related_name="moderation_audits",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="review_moderation_actions",
    )
    action = models.CharField(max_length=30)
    previous_status = models.CharField(max_length=20)
    new_status = models.CharField(max_length=20)
    reason = models.CharField(max_length=255, blank=True)
    merchant_response_snapshot = models.TextField(blank=True)

    class Meta:
        db_table = "review_moderation_audits"
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"Review #{self.review_id}: {self.action} ({self.previous_status} -> {self.new_status})"
