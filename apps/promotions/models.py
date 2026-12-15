from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from core.models import TimeStampedModel

from .constants import (
    BannerLocation,
    DiscountType,
    EligibilityScope,
    RedemptionStatus,
)
from .validators import (
    normalize_coupon_code,
    validate_coupon_code,
    validate_safe_destination,
)


class Coupon(TimeStampedModel):
    code = models.CharField(
        max_length=40,
        unique=True,
        validators=[validate_coupon_code],
    )
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    discount_type = models.CharField(
        max_length=20,
        choices=DiscountType.choices,
        default=DiscountType.PERCENTAGE,
    )
    discount_value = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    minimum_purchase_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    maximum_discount_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    starts_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    global_usage_limit = models.PositiveIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
    )
    per_customer_usage_limit = models.PositiveIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
    )
    first_order_only = models.BooleanField(default=False)
    eligibility_scope = models.CharField(
        max_length=20,
        choices=EligibilityScope.choices,
        default=EligibilityScope.ALL,
    )
    eligible_products = models.ManyToManyField(
        "catalog.Product",
        blank=True,
        related_name="coupons",
    )
    eligible_categories = models.ManyToManyField(
        "catalog.Category",
        blank=True,
        related_name="coupons",
    )

    class Meta:
        db_table = "coupons"
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(
                fields=["is_active", "starts_at", "expires_at"],
                name="coupon_active_window_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(discount_value__gt=0),
                name="coupon_discount_positive",
            ),
            models.CheckConstraint(
                condition=Q(minimum_purchase_amount__gte=0),
                name="coupon_min_purchase_nonneg",
            ),
            models.CheckConstraint(
                condition=(
                    Q(maximum_discount_amount__isnull=True)
                    | Q(maximum_discount_amount__gt=0)
                ),
                name="coupon_max_discount_positive",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(discount_type=DiscountType.PERCENTAGE)
                    | Q(discount_value__lte=Decimal("100.00"))
                ),
                name="coupon_percentage_lte_100",
            ),
            models.CheckConstraint(
                condition=(
                    Q(global_usage_limit__isnull=True)
                    | Q(global_usage_limit__gte=1)
                ),
                name="coupon_global_limit_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(per_customer_usage_limit__isnull=True)
                    | Q(per_customer_usage_limit__gte=1)
                ),
                name="coupon_customer_limit_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(starts_at__isnull=True)
                    | Q(expires_at__isnull=True)
                    | Q(expires_at__gt=F("starts_at"))
                ),
                name="coupon_valid_date_window",
            ),
        ]

    def clean(self):
        super().clean()
        self.code = normalize_coupon_code(self.code)
        self.name = (self.name or "").strip()
        if not self.name:
            raise ValidationError({"name": "Coupon name is required."})
        validate_coupon_code(self.code)
        if self.discount_value is not None and self.discount_value <= Decimal("0.00"):
            raise ValidationError(
                {"discount_value": "Discount value must be greater than zero."}
            )
        if (
            self.discount_type == DiscountType.PERCENTAGE
            and self.discount_value is not None
            and self.discount_value > Decimal("100.00")
        ):
            raise ValidationError(
                {"discount_value": "Percentage discount cannot exceed 100%."}
            )
        if (
            self.minimum_purchase_amount is not None
            and self.minimum_purchase_amount < Decimal("0.00")
        ):
            raise ValidationError(
                {"minimum_purchase_amount": "Minimum purchase cannot be negative."}
            )
        if (
            self.maximum_discount_amount is not None
            and self.maximum_discount_amount <= Decimal("0.00")
        ):
            raise ValidationError(
                {"maximum_discount_amount": "Maximum discount must be greater than zero."}
            )
        if (
            self.starts_at is not None
            and self.expires_at is not None
            and self.expires_at <= self.starts_at
        ):
            raise ValidationError(
                {"expires_at": "Expiry date must be later than start date."}
            )

    def save(self, *args, **kwargs):
        self.code = normalize_coupon_code(self.code)
        self.name = (self.name or "").strip()
        super().save(*args, **kwargs)

    @property
    def is_scheduled(self):
        return (
            self.is_active
            and self.starts_at is not None
            and self.starts_at > timezone.now()
        )

    @property
    def is_expired(self):
        return (
            self.expires_at is not None
            and self.expires_at <= timezone.now()
        )

    @property
    def status_label(self):
        if not self.is_active:
            return "Inactive"
        now = timezone.now()
        if self.expires_at is not None and self.expires_at <= now:
            return "Expired"
        if self.starts_at is not None and self.starts_at > now:
            return "Scheduled"
        return "Active"

    @property
    def has_orders(self):
        return self.orders.exists() or self.redemptions.exists()

    def __str__(self):
        return f"{self.code} — {self.name}"


class CouponRedemption(TimeStampedModel):
    coupon = models.ForeignKey(
        Coupon,
        on_delete=models.PROTECT,
        related_name="redemptions",
    )
    order = models.OneToOneField(
        "orders.Order",
        on_delete=models.PROTECT,
        related_name="coupon_redemption",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="coupon_redemptions",
    )
    coupon_code = models.CharField(max_length=40)
    discount_amount = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    status = models.CharField(
        max_length=20,
        choices=RedemptionStatus.choices,
        default=RedemptionStatus.RESERVED,
        db_index=True,
    )
    redeemed_at = models.DateTimeField(null=True, blank=True)
    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "coupon_redemptions"
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(
                fields=["coupon", "status"],
                name="redemption_coupon_status_idx",
            ),
            models.Index(
                fields=["coupon", "user", "status"],
                name="redemption_coupon_usr_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(discount_amount__gte=0),
                name="redemption_discount_nonneg",
            ),
        ]

    def __str__(self):
        return f"{self.coupon_code} · {self.order.order_number} ({self.status})"


class PromotionalBanner(TimeStampedModel):
    title = models.CharField(max_length=140)
    description = models.TextField(max_length=500, blank=True)
    image = models.ImageField(
        upload_to="promotions/banners/%Y/%m/",
        blank=True,
    )
    cta_text = models.CharField(max_length=60, blank=True)
    destination_url = models.CharField(
        max_length=500,
        blank=True,
        validators=[validate_safe_destination],
    )
    location = models.CharField(
        max_length=30,
        choices=BannerLocation.choices,
        default=BannerLocation.HOMEPAGE,
        db_index=True,
    )
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    display_priority = models.IntegerField(
        default=0,
        help_text="Higher numbers are displayed first.",
    )
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "promotional_banners"
        ordering = ["-display_priority", "-created_at", "-pk"]
        indexes = [
            models.Index(
                fields=["location", "is_active", "starts_at", "ends_at"],
                name="banner_loc_active_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(starts_at__isnull=True)
                    | Q(ends_at__isnull=True)
                    | Q(ends_at__gt=F("starts_at"))
                ),
                name="banner_valid_date_window",
            ),
        ]

    def clean(self):
        super().clean()
        self.title = (self.title or "").strip()
        self.cta_text = (self.cta_text or "").strip()
        self.destination_url = (self.destination_url or "").strip()
        if not self.title:
            raise ValidationError({"title": "Banner title is required."})
        validate_safe_destination(self.destination_url)
        if self.cta_text and not self.destination_url:
            raise ValidationError(
                {"destination_url": "Provide a destination URL when CTA text is set."}
            )
        if (
            self.starts_at is not None
            and self.ends_at is not None
            and self.ends_at <= self.starts_at
        ):
            raise ValidationError(
                {"ends_at": "End date must be later than start date."}
            )

    def save(self, *args, **kwargs):
        self.title = (self.title or "").strip()
        self.cta_text = (self.cta_text or "").strip()
        self.destination_url = (self.destination_url or "").strip()
        super().save(*args, **kwargs)

    @property
    def status_label(self):
        if not self.is_active:
            return "Inactive"
        now = timezone.now()
        if self.ends_at is not None and self.ends_at <= now:
            return "Expired"
        if self.starts_at is not None and self.starts_at > now:
            return "Scheduled"
        return "Active"

    def __str__(self):
        return f"{self.title} ({self.get_location_display()})"
