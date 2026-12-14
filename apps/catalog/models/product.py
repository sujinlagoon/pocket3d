from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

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

    @property
    def effective_price(self):
        if self.offer_price is not None:
            return self.offer_price

        return self.price

    @property
    def discount_percentage(self):
        if self.offer_price is None or not self.price:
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
        return not has_variants and self.offer_price is not None

    def __str__(self):
        return self.name
