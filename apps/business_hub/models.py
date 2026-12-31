from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from core.models import TimeStampedModel
from .costing import PARAMETERS, validate_profile


class CostProfile(TimeStampedModel):
    """Private current costing profile for exactly one product or variant."""
    product = models.OneToOneField(
        "catalog.Product", null=True, blank=True, on_delete=models.CASCADE,
        related_name="business_cost_profile",
    )
    variant = models.OneToOneField(
        "catalog.ProductVariant", null=True, blank=True, on_delete=models.CASCADE,
        related_name="business_cost_profile",
    )
    material_grams = models.DecimalField(
        'Filament used per good unit (g)', max_digits=10, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))],
    )
    material_rate_kg = models.DecimalField(
        'Filament price (₹/kg)', max_digits=10, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))],
    )
    print_minutes = models.DecimalField(
        'Print time per good unit (minutes)', max_digits=10, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))],
    )
    power_watts = models.DecimalField(
        'Average printer power (watts)', max_digits=10, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))],
    )
    electricity_rate_kwh = models.DecimalField(
        'Electricity rate (₹/kWh)', max_digits=10, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))],
    )
    machine_rate_hour = models.DecimalField(
        'Machine wear / maintenance (₹/hour)', max_digits=10, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))],
    )
    labor_minutes = models.DecimalField(
        'Labour per good unit (minutes)', max_digits=10, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))],
    )
    labor_rate_hour = models.DecimalField(
        'Labour rate (₹/hour)', max_digits=10, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))],
    )
    finishing_per_unit = models.DecimalField(
        'Finishing and consumables (₹/unit)', max_digits=10, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))],
    )
    packaging_per_unit = models.DecimalField(
        'Packaging (₹/unit)', max_digits=10, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))],
    )
    overhead_per_unit = models.DecimalField(
        'Allocated overhead (₹/unit)', max_digits=10, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))],
    )
    other_per_unit = models.DecimalField(
        'Other expenses (₹/unit)', max_digits=10, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))],
    )
    failure_pct = models.DecimalField(
        'Expected failed prints (%)', max_digits=10, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("95.00"))],
    )
    setup_per_batch = models.DecimalField(
        'Setup cost (₹/batch)', max_digits=10, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("99999999.99"))],
    )
    target_margin_pct = models.DecimalField(
        'Target profit margin (%)', max_digits=10, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("95.00"))],
    )
    batch_capacity = models.PositiveIntegerField(
        "Good units per production batch", default=1,
        validators=[MinValueValidator(1), MaxValueValidator(100000)],
    )
    revision = models.PositiveIntegerField(default=1, editable=False)
    notes = models.TextField(blank=True, max_length=1000)

    class Meta:
        db_table = "business_cost_profiles"
        default_permissions = ("view", "add", "change")
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(product__isnull=False, variant__isnull=True) |
                    models.Q(product__isnull=True, variant__isnull=False)
                ), name="business_cost_exactly_one_scope",
            ),
        ]

    def inputs(self):
        return {name: getattr(self, name) for name in PARAMETERS}

    def clean(self):
        super().clean()
        if bool(self.product_id) == bool(self.variant_id):
            raise ValidationError("Choose exactly one product or variant.")
        try:
            validate_profile(self.inputs())
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc


class CostRevision(models.Model):
    """Append-only snapshot captured on each successful profile update."""
    profile = models.ForeignKey(CostProfile, on_delete=models.CASCADE, related_name="revisions")
    revision = models.PositiveIntegerField()
    snapshot = models.JSONField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "business_cost_revisions"
        ordering = ("-revision",)
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=("profile", "revision"), name="business_cost_revision_unique"),
        ]


# Wholesale is deliberately separate from the online cart/order/payment models.
class RetailPartner(TimeStampedModel):
    class Kind(models.TextChoices):
        SHOP = "shop", "Shop"
        SPECIAL = "special", "Special / known customer"

    name = models.CharField(max_length=160)
    contact_name = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(max_length=500, blank=True)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.SHOP)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "business_retail_partners"
        ordering = ("name", "pk")
        default_permissions = ("view", "add", "change", "delete")

    def __str__(self):
        return self.name


class PartnerRate(TimeStampedModel):
    partner = models.ForeignKey(RetailPartner, on_delete=models.CASCADE, related_name="rates")
    profile = models.ForeignKey(CostProfile, on_delete=models.CASCADE, related_name="partner_rates")
    minimum_quantity = models.PositiveIntegerField(validators=[MinValueValidator(1), MaxValueValidator(100000)])
    unit_price = models.DecimalField(max_digits=10, decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01")), MaxValueValidator(Decimal("99999999.99"))])

    class Meta:
        db_table = "business_partner_rates"
        ordering = ("profile_id", "minimum_quantity")
        default_permissions = ("view", "add", "change", "delete")
        constraints = [
            models.UniqueConstraint(fields=("partner", "profile", "minimum_quantity"), name="business_rate_unique_tier"),
        ]


class WholesaleSupply(TimeStampedModel):
    class Status(models.TextChoices):
        QUOTE = "quote", "Quotation"
        SUPPLIED = "supplied", "Supplied"

    partner = models.ForeignKey(RetailPartner, on_delete=models.PROTECT, related_name="supplies")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUOTE, db_index=True)
    request_token = models.UUIDField(unique=True, editable=False)
    tracking_only = models.BooleanField(default=False)
    partner_name = models.CharField(max_length=160)
    partner_contact = models.CharField(max_length=120, blank=True)
    partner_phone = models.CharField(max_length=30, blank=True)
    partner_address = models.TextField(max_length=500, blank=True)
    supply_date = models.DateField(null=True, blank=True)
    delivery_expense = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    total_revenue = models.DecimalField(max_digits=28, decimal_places=2, default=Decimal("0"))
    total_cost = models.DecimalField(max_digits=28, decimal_places=2, default=Decimal("0"))
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        db_table = "business_wholesale_supplies"
        ordering = ("-created_at", "-pk")
        default_permissions = ("view", "add", "change")
        indexes = [models.Index(fields=("partner", "status"), name="business_supply_partner_status")]


class SupplyLine(models.Model):
    supply = models.ForeignKey(WholesaleSupply, on_delete=models.CASCADE, related_name="lines")
    profile = models.ForeignKey(CostProfile, null=True, blank=True, on_delete=models.SET_NULL)
    product = models.ForeignKey("catalog.Product", null=True, blank=True, on_delete=models.SET_NULL, related_name="shop_supply_lines")
    variant = models.ForeignKey("catalog.ProductVariant", null=True, blank=True, on_delete=models.SET_NULL, related_name="shop_supply_lines")
    item_name = models.CharField(max_length=300)
    sku = models.CharField(max_length=60)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1), MaxValueValidator(100000)])
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    line_revenue = models.DecimalField(max_digits=28, decimal_places=2)
    line_cost = models.DecimalField(max_digits=28, decimal_places=2)
    cost_revision = models.PositiveIntegerField()
    cost_snapshot = models.JSONField()

    class Meta:
        db_table = "business_wholesale_lines"
        ordering = ("pk",)
        default_permissions = ()


class SupplyPayment(models.Model):
    supply = models.ForeignKey(WholesaleSupply, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=28, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    paid_on = models.DateField()
    method = models.CharField(max_length=20, choices=[
        ("cash", "Cash"), ("upi", "UPI"), ("bank", "Bank transfer"), ("other", "Other"),
    ])
    reference = models.CharField(max_length=120, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    request_token = models.UUIDField(unique=True, editable=False)
    receipt_group = models.UUIDField(null=True, blank=True, db_index=True, editable=False)

    class Meta:
        db_table = "business_supply_payments"
        ordering = ("-paid_on", "-pk")
        default_permissions = ("view", "add")


# Private cash ledger and supplier purchases.
from .finance_models import FinanceEntry, FinancePurchaseLine  # noqa: F401,E402
