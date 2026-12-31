import uuid
from decimal import Decimal, ROUND_HALF_UP

from django import forms
from django.forms import BaseFormSet, formset_factory
from django.utils import timezone

from .finance_models import FinanceEntry

ZERO = Decimal("0.00")
CENT = Decimal("0.01")


def money(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


class EntryForm(forms.Form):
    token = forms.UUIDField(widget=forms.HiddenInput)
    entry_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    description = forms.CharField(max_length=200)
    method = forms.ChoiceField(choices=FinanceEntry.Method.choices)
    category = forms.CharField(max_length=80, required=False)
    supplier = forms.CharField(max_length=160, required=False)
    invoice_number = forms.CharField(max_length=100, required=False)
    tax_period = forms.CharField(max_length=30, required=False, help_text="For example: Dec 2026")
    reference = forms.CharField(max_length=100, required=False)
    notes = forms.CharField(max_length=2000, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    delivery = forms.DecimalField(max_digits=12, decimal_places=2, min_value=ZERO, required=False, initial=ZERO)
    receipt = forms.FileField(required=False, help_text="PDF, PNG, JPEG or WebP; maximum 5 MB. Stored privately.")

    def __init__(self, *args, kind, **kwargs):
        super().__init__(*args, **kwargs)
        self.kind = kind
        self.initial.setdefault("entry_date", timezone.localdate())
        self.initial.setdefault("token", uuid.uuid4())
        if kind == FinanceEntry.Kind.PURCHASE:
            del self.fields["amount"]
            self.fields["supplier"].required = True
        else:
            for field in ("supplier", "invoice_number", "delivery"):
                del self.fields[field]
        if kind == FinanceEntry.Kind.GST:
            self.fields["tax_period"].required = True
        else:
            del self.fields["tax_period"]
        if kind == FinanceEntry.Kind.EXPENSE:
            self.fields["category"].required = True
        elif kind == FinanceEntry.Kind.FUNDS:
            self.fields["category"].label = "Source of funds"
        elif kind == FinanceEntry.Kind.GST:
            del self.fields["category"]

    def clean_entry_date(self):
        date = self.cleaned_data["entry_date"]
        if date > timezone.localdate():
            raise forms.ValidationError("Use the date when money actually moved, not a future date.")
        return date

    def clean_receipt(self):
        receipt = self.cleaned_data.get("receipt")
        if not receipt:
            return None
        if receipt.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Receipt must be 5 MB or smaller.")
        data = receipt.read()
        if data.startswith(b"%PDF-"):
            mime = "application/pdf"
        elif data.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "image/png"
        elif data.startswith(b"\xff\xd8\xff"):
            mime = "image/jpeg"
        elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            mime = "image/webp"
        else:
            raise forms.ValidationError("Please upload a PDF, PNG, JPEG or WebP receipt.")
        return (data, receipt.name[-120:], mime)


class PurchaseLineForm(forms.Form):
    product_name = forms.CharField(max_length=160)
    quantity = forms.DecimalField(max_digits=10, decimal_places=3, min_value=Decimal("0.001"))
    unit_price = forms.DecimalField(max_digits=12, decimal_places=2, min_value=ZERO, label="Unit price before GST")
    gst_mode = forms.ChoiceField(choices=[("rate", "GST %"), ("amount", "GST amount")], initial="rate")
    gst_value = forms.DecimalField(max_digits=12, decimal_places=2, min_value=ZERO, initial=ZERO, label="GST value")

    def clean(self):
        d = super().clean()
        if not all(k in d for k in ("quantity", "unit_price", "gst_mode", "gst_value")):
            return d
        if d["gst_mode"] == "rate" and d["gst_value"] > Decimal("100"):
            self.add_error("gst_value", "Percentage cannot exceed 100.")
            return d
        taxable = money(d["quantity"] * d["unit_price"])
        gst = money(taxable * d["gst_value"] / 100) if d["gst_mode"] == "rate" else d["gst_value"]
        if taxable + gst >= Decimal("10000000000000000"):
            self.add_error("unit_price", "Line total is too large.")
        d.update(taxable_amount=taxable, gst_amount=gst, total=taxable + gst)
        return d


class LineSet(BaseFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        rows = [f.cleaned_data for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        if not rows:
            raise forms.ValidationError("Add at least one product.")
        if sum((r["total"] for r in rows), ZERO) >= Decimal("9999000000000000"):
            raise forms.ValidationError("Purchase amount is too large.")


PurchaseLines = formset_factory(PurchaseLineForm, formset=LineSet, extra=1, min_num=1, validate_min=True,
                               max_num=50, validate_max=True, absolute_max=50, can_delete=True)


class VoidForm(forms.Form):
    reason = forms.CharField(max_length=200, label="Reason for correction")
