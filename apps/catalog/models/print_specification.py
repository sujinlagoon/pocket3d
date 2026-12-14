from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

from core.models import TimeStampedModel
from apps.catalog.constants import MaterialType


class PrintSpecification(TimeStampedModel):

    product = models.OneToOneField(
        "catalog.Product",
        on_delete=models.CASCADE,
        related_name="print_specification",
    )

    material = models.CharField(
        max_length=20,
        choices=MaterialType.choices,
        default=MaterialType.PLA,
    )

    printer_name = models.CharField(
        max_length=100,
        default="Anycubic Kobra",
    )

    print_duration_minutes = models.PositiveIntegerField(
        default=0,
    )

    filament_weight_grams = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0"))],
    )

    length_mm = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0"))],
    )

    width_mm = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0"))],
    )

    height_mm = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0"))],
    )

    filament_cost = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0"))],
    )

    electricity_cost = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0"))],
    )

    packaging_cost = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0"))],
    )

    other_cost = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0"))],
    )

    production_notes = models.TextField(
        blank=True,
    )

    class Meta:
        db_table = "product_print_specifications"

    @property
    def manufacturing_cost(self):
        return (
            self.filament_cost
            + self.electricity_cost
            + self.packaging_cost
            + self.other_cost
        )

    @property
    def estimated_unit_profit(self):
        return (
            self.product.effective_price
            - self.manufacturing_cost
        )

    def __str__(self):
        return f"Print specifications - {self.product.name}"