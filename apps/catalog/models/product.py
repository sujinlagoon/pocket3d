from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

from core.models import TimeStampedModel

from apps.catalog.constants import (
    ProductStatus,
    FulfillmentType,
)


class Product(TimeStampedModel):

    category = models.ForeignKey(
        "catalog.Category",
        on_delete=models.PROTECT,
        related_name="products",
    )

    name = models.CharField(max_length=200)

    slug = models.SlugField(
        max_length=220,
        unique=True,
    )

    sku = models.CharField(
        max_length=50,
        unique=True,
    )

    short_description = models.CharField(
        max_length=300,
        blank=True,
    )

    description = models.TextField(blank=True)

    price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0.01"))
        ],
    )

    offer_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal("0.01"))
        ],
    )

    offer_starts_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    offer_ends_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    stock_quantity = models.PositiveIntegerField(
        default=0,
    )

    low_stock_threshold = models.PositiveIntegerField(
        default=5,
    )

    fulfillment_type = models.CharField(
        max_length=20,
        choices=FulfillmentType.choices,
        default=FulfillmentType.READY_STOCK,
    )

    status = models.CharField(
        max_length=20,
        choices=ProductStatus.choices,
        default=ProductStatus.DRAFT,
        db_index=True,
    )

    is_featured = models.BooleanField(
        default=False,
    )

    hsn_code = models.CharField(
        max_length=8,
        blank=True,
        default="",
        validators=[
            RegexValidator(
                regex=r"^(\d{4}|\d{6}|\d{8})$",
                message="HSN code must be 4, 6, or 8 digits.",
            )
        ],
    )

    gst_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal("0.00")),
            MaxValueValidator(Decimal("100.00")),
        ],
    )

    seo_title = models.CharField(
        max_length=70,
        blank=True,
        default="",
    )

    seo_description = models.CharField(
        max_length=160,
        blank=True,
        default="",
    )

    class Meta:
        db_table = "products"
        ordering = ["-created_at"]

        indexes = [
            models.Index(
                fields=["category", "status"]
            ),
            models.Index(
                fields=["status", "is_featured"]
            ),
            models.Index(
                fields=["status", "-created_at"],
                name="product_status_created_idx",
            ),
        ]

        constraints = [
            models.CheckConstraint(
                condition=models.Q(price__gt=0),
                name="product_price_positive",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(offer_price__isnull=True)
                    | (
                        models.Q(offer_price__gt=0)
                        & models.Q(
                            offer_price__lt=models.F("price")
                        )
                    )
                ),
                name="product_valid_offer_price",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(offer_starts_at__isnull=True)
                    | models.Q(offer_ends_at__isnull=True)
                    | models.Q(offer_ends_at__gt=models.F("offer_starts_at"))
                ),
                name="product_valid_offer_window",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(gst_rate__isnull=True)
                    | (
                        models.Q(gst_rate__gte=0)
                        & models.Q(gst_rate__lte=100)
                    )
                ),
                name="product_valid_gst_rate",
            ),
        ]

    def clean(self):
        super().clean()

        if (
            self.offer_price is not None
            and self.price is not None
            and self.offer_price >= self.price
        ):
            raise ValidationError({
                "offer_price":
                    "Offer price must be less than selling price."
            })

        if (self.offer_starts_at is not None or self.offer_ends_at is not None) and self.offer_price is None:
            raise ValidationError({
                "offer_price": "Set an offer price when scheduling an offer window."
            })

        if (
            self.offer_starts_at is not None
            and self.offer_ends_at is not None
            and self.offer_ends_at <= self.offer_starts_at
        ):
            raise ValidationError({
                "offer_ends_at": "Offer end date must be later than offer start date."
            })

    def is_offer_active_at(self, now=None):
        if self.offer_price is None:
            return False
        now = now or timezone.now()
        if self.offer_starts_at is not None and self.offer_starts_at > now:
            return False
        if self.offer_ends_at is not None and self.offer_ends_at <= now:
            return False
        return True

    def get_effective_price(self, now=None):
        if self.is_offer_active_at(now=now):
            return self.offer_price
        return self.price

    @property
    def is_offer_active(self):
        return self.is_offer_active_at()

    @property
    def effective_seo_title(self):
        return (self.seo_title or "").strip() or self.name

    @property
    def effective_seo_description(self):
        if (self.seo_description or "").strip():
            return self.seo_description.strip()
        if (self.short_description or "").strip():
            return self.short_description.strip()[:160]
        return f"{self.name} — crafted by Pocket3D."

    @property
    def effective_price(self):
        return self.get_effective_price()

    @property
    def discount_percentage(self):
        if not self.is_offer_active_at() or not self.price:
            return 0

        discount = (
            (self.price - self.offer_price)
            / self.price
        ) * 100

        return round(discount)

    @property
    def available_stock(self):
        from apps.catalog.inventory import inventory_values
        return inventory_values(self)[2]

    @property
    def stock_label(self):
        from apps.catalog.inventory import inventory_values
        has_variants, active, quantity = inventory_values(self)
        if has_variants and not active:
            return "Unavailable"
        if self.fulfillment_type == FulfillmentType.MADE_TO_ORDER:
            return "Made to order"
        return str(quantity)

    @property
    def is_in_stock(self):
        from apps.catalog.inventory import inventory_values
        has_variants, active, quantity = inventory_values(self)
        return (not has_variants or active) and (self.fulfillment_type == FulfillmentType.MADE_TO_ORDER or quantity > 0)

    @property
    def is_low_stock(self):
        return self.fulfillment_type == FulfillmentType.READY_STOCK and self.available_stock <= self.low_stock_threshold

    @property
    def price_label(self):
        from apps.catalog.pricing import price_bounds
        low, high = price_bounds(self)
        if low is None:
            return "Unavailable"
        return f"₹{low:.2f}" if low == high else f"₹{low:.2f} – ₹{high:.2f}"

    @property
    def show_base_discount(self):
        has_variants = getattr(self, "pricing_has_variants", None)
        if has_variants is None:
            has_variants = self.variants.exists() if self.pk else False
        return not has_variants and self.is_offer_active_at()

    def __str__(self):
        return self.name
