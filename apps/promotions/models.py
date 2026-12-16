from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.urls import reverse
from django.utils import timezone

from core.models import TimeStampedModel

from .constants import (
    BannerCtaStyle,
    BannerGradientDirection,
    BannerLocation,
    BannerOverlayMode,
    BannerPresentationMode,
    BannerTextAlignment,
    DiscountType,
    EligibilityScope,
    RedemptionStatus,
)
from core.banner_layout import build_layer_inline_style, sanitize_layout_config
from .validators import (
    normalize_coupon_code,
    validate_coupon_code,
    validate_hex_color,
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
    mobile_image = models.ImageField(
        upload_to="promotions/banners/mobile/%Y/%m/",
        blank=True,
    )
    alt_text = models.CharField(max_length=200, blank=True, default="")
    presentation_mode = models.CharField(
        max_length=20,
        choices=BannerPresentationMode.choices,
        default=BannerPresentationMode.CONTENT_OVERLAY,
    )
    eyebrow = models.CharField(max_length=60, blank=True, default="")
    heading = models.CharField(max_length=160, blank=True, default="")
    text_alignment = models.CharField(
        max_length=12,
        choices=BannerTextAlignment.choices,
        default=BannerTextAlignment.LEFT,
    )
    text_color = models.CharField(
        max_length=7,
        default="#FFFFFF",
        validators=[validate_hex_color],
    )
    overlay_enabled = models.BooleanField(default=False)
    overlay_mode = models.CharField(
        max_length=20,
        choices=BannerOverlayMode.choices,
        default=BannerOverlayMode.SOLID,
    )
    overlay_gradient_direction = models.CharField(
        max_length=24,
        choices=BannerGradientDirection.choices,
        default=BannerGradientDirection.TO_RIGHT,
    )
    overlay_color = models.CharField(
        max_length=7,
        default="#171717",
        validators=[validate_hex_color],
    )
    overlay_opacity = models.PositiveSmallIntegerField(
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    show_text_content = models.BooleanField(default=True)
    show_eyebrow = models.BooleanField(default=True)
    show_heading = models.BooleanField(default=True)
    show_description = models.BooleanField(default=True)
    show_cta = models.BooleanField(default=True)
    make_banner_clickable = models.BooleanField(default=False)
    cta_text = models.CharField(max_length=60, blank=True)
    cta_url = models.CharField(
        max_length=500,
        blank=True,
        default="",
        validators=[validate_safe_destination],
    )
    cta_style = models.CharField(
        max_length=20,
        choices=BannerCtaStyle.choices,
        default=BannerCtaStyle.ACCENT,
    )
    layout_config = models.JSONField(default=dict, blank=True)
    destination_url = models.CharField(
        max_length=500,
        blank=True,
        validators=[validate_safe_destination],
    )
    linked_product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="promotional_banners",
    )
    linked_category = models.ForeignKey(
        "catalog.Category",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="promotional_banners",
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
            models.CheckConstraint(
                condition=Q(overlay_opacity__gte=0, overlay_opacity__lte=100),
                name="banner_valid_overlay_opacity",
            ),
        ]

    def clean(self):
        super().clean()
        self.title = (self.title or "").strip()
        self.alt_text = (self.alt_text or "").strip()
        self.eyebrow = (self.eyebrow or "").strip()
        self.heading = (self.heading or "").strip()
        self.cta_text = (self.cta_text or "").strip()
        self.cta_url = (self.cta_url or "").strip()
        self.destination_url = (self.destination_url or "").strip()
        self.text_color = (self.text_color or "#FFFFFF").strip().upper()
        self.overlay_color = (self.overlay_color or "#171717").strip().upper()

        if not self.title:
            raise ValidationError({"title": "Banner title is required."})
        validate_safe_destination(self.destination_url)
        validate_safe_destination(self.cta_url)
        validate_hex_color(self.text_color)
        validate_hex_color(self.overlay_color)

        if self.linked_product_id and self.linked_category_id:
            raise ValidationError(
                "Choose either a linked product or a linked category, not both."
            )

        if self.location == BannerLocation.HOMEPAGE_HERO and not self.image:
            raise ValidationError(
                {"image": "A desktop hero image is required for Homepage full-width hero banners."}
            )

        has_cta_dest = bool(
            self.cta_url or self.destination_url or self.linked_product_id or self.linked_category_id
        )
        if self.show_cta and self.cta_text and not has_cta_dest:
            raise ValidationError(
                {"cta_url": "Provide a CTA URL or banner destination when CTA button is enabled with label."}
            )
        if (
            self.starts_at is not None
            and self.ends_at is not None
            and self.ends_at <= self.starts_at
        ):
            raise ValidationError(
                {"ends_at": "End date must be later than start date."}
            )
        if self.layout_config:
            self.layout_config = sanitize_layout_config(self.layout_config, banner=self)

    def save(self, *args, **kwargs):
        self.title = (self.title or "").strip()
        self.alt_text = (self.alt_text or "").strip()
        self.eyebrow = (self.eyebrow or "").strip()
        self.heading = (self.heading or "").strip()
        self.cta_text = (self.cta_text or "").strip()
        self.cta_url = (self.cta_url or "").strip()
        self.destination_url = (self.destination_url or "").strip()
        self.text_color = (self.text_color or "#FFFFFF").strip().upper()
        self.overlay_color = (self.overlay_color or "#171717").strip().upper()
        if self.layout_config:
            self.layout_config = sanitize_layout_config(self.layout_config, banner=self)
        super().save(*args, **kwargs)

    @property
    def effective_destination_url(self):
        if self.destination_url:
            return self.destination_url
        if self.linked_product_id and self.linked_product is not None:
            return reverse("storefront:product_detail", kwargs={"slug": self.linked_product.slug})
        if self.linked_category_id and self.linked_category is not None:
            return f"{reverse('storefront:shop')}?category={self.linked_category.slug}"
        return ""

    @property
    def effective_cta_url(self):
        return self.cta_url or self.effective_destination_url

    @property
    def has_clickable_banner(self):
        return bool(self.make_banner_clickable and self.effective_destination_url)

    @property
    def should_render_eyebrow(self):
        return bool(
            self.presentation_mode != BannerPresentationMode.IMAGE_ONLY
            and self.show_text_content
            and self.show_eyebrow
            and (self.eyebrow or "").strip()
        )

    @property
    def should_render_heading(self):
        return bool(
            self.presentation_mode != BannerPresentationMode.IMAGE_ONLY
            and self.show_text_content
            and self.show_heading
            and (self.heading or "").strip()
        )

    @property
    def should_render_description(self):
        return bool(
            self.presentation_mode != BannerPresentationMode.IMAGE_ONLY
            and self.show_text_content
            and self.show_description
            and (self.description or "").strip()
        )

    @property
    def should_render_text_group(self):
        return self.should_render_eyebrow or self.should_render_heading or self.should_render_description

    @property
    def should_render_cta(self):
        return bool(
            self.presentation_mode != BannerPresentationMode.IMAGE_ONLY
            and self.show_cta
            and (self.cta_text or "").strip()
            and (self.effective_cta_url or "").strip()
        )

    @property
    def should_render_overlay(self):
        return bool(self.overlay_enabled and self.overlay_opacity > 0)

    @property
    def overlay_rgba(self):
        if not self.overlay_enabled or self.overlay_opacity <= 0:
            return "rgba(23, 23, 23, 0)"
        hex_val = (self.overlay_color or "#171717").lstrip("#")
        if len(hex_val) != 6:
            return "rgba(23, 23, 23, 0)"
        try:
            r = int(hex_val[0:2], 16)
            g = int(hex_val[2:4], 16)
            b = int(hex_val[4:6], 16)
        except ValueError:
            return "rgba(23, 23, 23, 0)"
        alpha = max(0.0, min(1.0, self.overlay_opacity / 100.0))
        return f"rgba({r}, {g}, {b}, {alpha:.2f})"

    @property
    def overlay_css_background(self):
        if not self.should_render_overlay:
            return "none"
        rgba = self.overlay_rgba
        if self.overlay_mode == BannerOverlayMode.GRADIENT:
            direction = self.overlay_gradient_direction or BannerGradientDirection.TO_RIGHT
            if direction not in BannerGradientDirection.values:
                direction = BannerGradientDirection.TO_RIGHT
            hex_val = (self.overlay_color or "#171717").lstrip("#")
            try:
                r = int(hex_val[0:2], 16)
                g = int(hex_val[2:4], 16)
                b = int(hex_val[4:6], 16)
            except ValueError:
                r, g, b = 23, 23, 23
            return f"linear-gradient({direction}, {rgba} 0%, rgba({r}, {g}, {b}, 0.00) 100%)"
        return rgba

    @property
    def resolved_layout(self):
        return sanitize_layout_config(self.layout_config, banner=self)

    @property
    def layer_styles(self):
        cfg = self.resolved_layout
        d = cfg["desktop"]
        m = cfg["mobile"]
        return {
            name: build_layer_inline_style(name, d, m)
            for name in ("eyebrow", "heading", "description", "cta")
        }

    @property
    def effective_alt_text(self):
        return self.alt_text or self.heading or self.title

    @property
    def has_usable_desktop_image(self):
        if not self.image or not getattr(self.image, "name", ""):
            return False
        try:
            return self.image.storage.exists(self.image.name)
        except Exception:
            return False

    @property
    def has_usable_mobile_image(self):
        if not self.mobile_image or not getattr(self.mobile_image, "name", ""):
            return False
        try:
            return self.mobile_image.storage.exists(self.mobile_image.name)
        except Exception:
            return False

    @property
    def overlay_rgba(self):
        if not self.overlay_enabled or self.overlay_opacity <= 0:
            return "rgba(23, 23, 23, 0)"
        hex_val = (self.overlay_color or "#171717").lstrip("#")
        if len(hex_val) != 6:
            return "rgba(23, 23, 23, 0.45)"
        try:
            r = int(hex_val[0:2], 16)
            g = int(hex_val[2:4], 16)
            b = int(hex_val[4:6], 16)
        except ValueError:
            return "rgba(23, 23, 23, 0.45)"
        alpha = max(0.0, min(0.9, self.overlay_opacity / 100.0))
        return f"rgba({r}, {g}, {b}, {alpha:.2f})"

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
