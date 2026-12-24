from decimal import Decimal
from uuid import uuid4
from django import forms
from django.forms import BaseFormSet, formset_factory
from django.utils import timezone

from .costing import MAX_AMOUNT, MAX_QUANTITY
from .models import RetailPartner
from .tracker_math import MAX_RECEIPT, MAX_LINES


class Styled:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if not field.widget.is_hidden and not isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs["class"] = "form-control"


class ShopForm(Styled, forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.fields.pop("is_active", None)

    class Meta:
        model = RetailPartner
        fields = ("name", "phone", "address", "is_active")
        labels = {"name": "Shop name", "phone": "Phone (optional)", "address": "Address (optional)", "is_active": "Active shop"}
        widgets = {"address": forms.Textarea(attrs={"rows": 2})}


class DeliveryForm(Styled, forms.Form):
    partner = forms.ModelChoiceField(queryset=RetailPartner.objects.filter(is_active=True), label="Shop")
    date = forms.DateField(label="Date supplied", initial=timezone.localdate, widget=forms.DateInput(attrs={"type": "date"}))
    received_now = forms.DecimalField(label="Amount received now (₹)", required=False, initial=0,
        min_value=0, max_value=MAX_RECEIPT, max_digits=28, decimal_places=2)
    token = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


class ItemForm(Styled, forms.Form):
    item = forms.ChoiceField(label="Product", choices=())
    quantity = forms.IntegerField(label="Qty", min_value=1, max_value=MAX_QUANTITY, initial=1)
    unit_price = forms.DecimalField(label="Agreed price / piece (₹)", required=False, min_value=Decimal("0.01"),
                                   max_value=MAX_AMOUNT, max_digits=10, decimal_places=2)

    def __init__(self, *args, choices=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["item"].choices = choices


class ItemBase(BaseFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        items = [f.cleaned_data["item"] for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        if len(items) != len(set(items)):
            raise forms.ValidationError("Combine duplicate products into one line.")


DeliveryItems = formset_factory(ItemForm, formset=ItemBase, extra=0, min_num=1, max_num=MAX_LINES,
    validate_min=True, validate_max=True, absolute_max=MAX_LINES, can_delete=True)


class ReceiptForm(Styled, forms.Form):
    amount = forms.DecimalField(label="Amount received (₹)", min_value=Decimal("0.01"),
        max_value=MAX_RECEIPT, max_digits=28, decimal_places=2)
    date = forms.DateField(label="Date received", initial=timezone.localdate, widget=forms.DateInput(attrs={"type": "date"}))
    token = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)
