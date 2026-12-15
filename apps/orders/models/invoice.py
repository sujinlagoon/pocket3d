from decimal import Decimal
from django.db import models
from core.models import TimeStampedModel


class InvoiceSequence(TimeStampedModel):
    DOC_TAX_INVOICE = "tax_invoice"
    DOC_CREDIT_NOTE = "credit_note"
    DOC_TYPE_CHOICES = [
        (DOC_TAX_INVOICE, "Tax Invoice"),
        (DOC_CREDIT_NOTE, "Credit Note"),
    ]

    financial_year = models.CharField(max_length=9)
    doc_type = models.CharField(max_length=20, choices=DOC_TYPE_CHOICES)
    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "order_invoice_sequences"
        constraints = [
            models.UniqueConstraint(
                fields=["financial_year", "doc_type"],
                name="unique_fy_doc_sequence",
            ),
        ]

    def __str__(self):
        return f"{self.doc_type} {self.financial_year} #{self.last_number}"


class OrderInvoice(TimeStampedModel):
    order = models.OneToOneField(
        "orders.Order",
        on_delete=models.PROTECT,
        related_name="invoice",
    )
    invoice_number = models.CharField(max_length=64, unique=True)
    financial_year = models.CharField(max_length=9)
    sequence_number = models.PositiveIntegerField()
    issued_at = models.DateTimeField()
    seller_legal_name = models.CharField(max_length=200)
    seller_gstin = models.CharField(max_length=15)
    seller_address = models.TextField(blank=True, default="")
    seller_state = models.CharField(max_length=2)
    buyer_name = models.CharField(max_length=150)
    buyer_address = models.TextField(blank=True, default="")
    buyer_state = models.CharField(max_length=2)
    place_of_supply = models.CharField(max_length=2)
    currency = models.CharField(max_length=3, default="INR")
    tax_pricing_mode = models.CharField(max_length=20, default="exclusive")
    subtotal = models.DecimalField(max_digits=18, decimal_places=2)
    product_discount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    coupon_code = models.CharField(max_length=40, blank=True, default="")
    coupon_discount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    merchandise_total = models.DecimalField(max_digits=18, decimal_places=2)
    shipping_charge = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    payment_fee = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    taxable_value = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    cgst_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    sgst_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    igst_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    tax_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    total = models.DecimalField(max_digits=18, decimal_places=2)
    line_items = models.JSONField(default=list)

    class Meta:
        db_table = "order_invoices"
        ordering = ["-issued_at", "-pk"]

    def __str__(self):
        return self.invoice_number


class CreditNote(TimeStampedModel):
    order = models.OneToOneField(
        "orders.Order",
        on_delete=models.PROTECT,
        related_name="credit_note",
    )
    invoice = models.ForeignKey(
        OrderInvoice,
        on_delete=models.PROTECT,
        related_name="credit_notes",
    )
    credit_note_number = models.CharField(max_length=64, unique=True)
    financial_year = models.CharField(max_length=9)
    sequence_number = models.PositiveIntegerField()
    issued_at = models.DateTimeField()
    reason = models.CharField(max_length=255, blank=True, default="")
    taxable_value = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    cgst_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    sgst_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    igst_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    tax_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    total = models.DecimalField(max_digits=18, decimal_places=2)
    snapshot = models.JSONField(default=dict)

    class Meta:
        db_table = "order_credit_notes"
        ordering = ["-issued_at", "-pk"]

    def __str__(self):
        return self.credit_note_number
