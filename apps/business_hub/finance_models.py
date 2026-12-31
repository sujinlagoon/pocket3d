from django.conf import settings
from django.db import models
from django.db.models import Q


class FinanceEntry(models.Model):
    class Kind(models.TextChoices):
        FUNDS = "funds", "Add money"
        PURCHASE = "purchase", "Purchase"
        EXPENSE = "expense", "Other expense"
        GST = "gst", "Government GST payment"

    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        UPI = "upi", "UPI"
        BANK = "bank", "Bank transfer"
        OTHER = "other", "Other"

    kind = models.CharField(max_length=12, choices=Kind.choices)
    entry_date = models.DateField(db_index=True)
    description = models.CharField(max_length=200)
    category = models.CharField(max_length=80, blank=True)
    method = models.CharField(max_length=12, choices=Method.choices)
    supplier = models.CharField(max_length=160, blank=True)
    invoice_number = models.CharField(max_length=100, blank=True)
    tax_period = models.CharField(max_length=30, blank=True)
    reference = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    base_amount = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    purchase_gst = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    delivery = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=18, decimal_places=2)
    request_token = models.UUIDField(unique=True, editable=False)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    void_reason = models.CharField(max_length=200, blank=True)
    receipt = models.BinaryField(null=True, blank=True, editable=False)
    receipt_name = models.CharField(max_length=120, blank=True, editable=False)
    receipt_type = models.CharField(max_length=40, blank=True, editable=False)

    class Meta:
        ordering = ("-entry_date", "-pk")
        constraints = [
            models.CheckConstraint(condition=Q(total__gt=0), name="finance_positive_total"),
            models.CheckConstraint(condition=Q(base_amount__gte=0, purchase_gst__gte=0, delivery__gte=0), name="finance_nonnegative_parts"),
        ]
        indexes = [models.Index(fields=("kind", "entry_date"), name="finance_kind_date_idx")]


class FinancePurchaseLine(models.Model):
    entry = models.ForeignKey(FinanceEntry, on_delete=models.PROTECT, related_name="lines")
    product_name = models.CharField(max_length=160)
    quantity = models.DecimalField(max_digits=10, decimal_places=3)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    gst_mode = models.CharField(max_length=8, choices=[("rate", "GST %"), ("amount", "GST amount")])
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    taxable_amount = models.DecimalField(max_digits=18, decimal_places=2)
    gst_amount = models.DecimalField(max_digits=18, decimal_places=2)
    total = models.DecimalField(max_digits=18, decimal_places=2)

    class Meta:
        ordering = ("pk",)
        default_permissions = ()
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0, unit_price__gte=0, taxable_amount__gte=0, gst_amount__gte=0, total__gte=0), name="finance_line_valid_amounts"),
        ]
