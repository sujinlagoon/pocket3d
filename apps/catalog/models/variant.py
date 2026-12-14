from decimal import Decimal

from django.core.validators import (
    MinValueValidator,
    RegexValidator,
)
from django.db import models

from core.models import TimeStampedModel
from apps.catalog.constants import MaterialType


class ProductVariant(TimeStampedModel):

    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.CASCADE,
        related_name="variants",
    )

    sku = models.CharField(
        max_length=60,
        unique=True,
    )

    color = models.CharField(
        max_length=50,
        blank=True,
    )

    color_hex = models.CharField(
        max_length=7,
        blank=True,
        validators=[
            RegexValidator(
                regex=r"^#[0-9A-Fa-f]{6}$",
                message="Enter a valid hex color."
            )
        ],
    )

    size = models.CharField(
        max_length=50,
        blank=True,
    )

    material = models.CharField(
        max_length=20,
        choices=MaterialType.choices,
        default=MaterialType.PLA,
    )

    price_override = models.DecimalField(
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

    is_active = models.BooleanField(
        default=True,
    )

    class Meta:
        db_table = "product_variants"

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "product",
                    "color",
                    "size",
                    "material",
                ],
                name="unique_product_variant",
            ),
        ]

    @property
    def effective_price(self):

        if self.price_override is not None:
            return self.price_override

        return self.product.effective_price

    def __str__(self):
        return f"{self.product.name} - {self.sku}"