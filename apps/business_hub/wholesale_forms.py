from uuid import uuid4
from decimal import Decimal
from django import forms
from django.forms import BaseFormSet, formset_factory
from django.utils import timezone
from .costing import MAX_AMOUNT, MAX_QUANTITY
from .models import RetailPartner, WholesaleSupply, SupplyPayment
from .wholesale import profiles_queryset, item_label
from .wholesale_math import MAX_LINES


class Styled:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if not field.widget.is_hidden and not isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs["class"] = "form-control"


class PartnerForm(Styled, forms.ModelForm):
    class Meta:
        model = RetailPartner
        fields = ("name", "contact_name", "phone", "address", "kind", "is_active")
        labels = {"name": "Shop / customer name", "contact_name": "Contact person", "is_active": "Active"}
        widgets = {"address": forms.Textarea(attrs={"rows": 2})}


class ProfileField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return item_label(obj)[0] if obj.variant_id else f"{obj.product.name} — {obj.product.sku}"


def profile_field():
    # Only previously configured cost profiles can be selected.
    return ProfileField(queryset=profiles_queryset().order_by("pk"), label="Product / variant")


class RateForm(Styled, forms.Form):
    profile = profile_field()
    minimum_quantity = forms.IntegerField(label="Minimum quantity", min_value=1, max_value=MAX_QUANTITY, initial=1)
    unit_price = forms.DecimalField(label="Selling rate / piece (₹)", min_value=Decimal("0.01"), max_value=MAX_AMOUNT, max_digits=10, decimal_places=2)


class SupplyForm(Styled, forms.Form):
    partner = forms.ModelChoiceField(queryset=RetailPartner.objects.filter(is_active=True), label="Shop / customer")
    status = forms.ChoiceField(choices=WholesaleSupply.Status.choices, initial=WholesaleSupply.Status.SUPPLIED, label="Record type")
    date = forms.DateField(required=False, initial=timezone.localdate, widget=forms.DateInput(attrs={"type": "date"}), label="Supply date")
    delivery = forms.DecimalField(label="Delivery expense (₹, private)", min_value=0, max_value=MAX_AMOUNT, max_digits=10, decimal_places=2, initial=0, required=False)
    token = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)


class LineForm(Styled, forms.Form):
    profile = profile_field()
    quantity = forms.IntegerField(min_value=1, max_value=MAX_QUANTITY)
    unit_price = forms.DecimalField(label="Selling rate / piece (₹)", min_value=Decimal("0.01"), max_value=MAX_AMOUNT, max_digits=10, decimal_places=2,
                                    required=False, help_text="Leave blank to use the shop's quantity rate.")


class LinesBase(BaseFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        chosen = [f.cleaned_data["profile"].pk for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        if len(chosen) != len(set(chosen)):
            raise forms.ValidationError("Combine repeated products / variants into one line.")


SupplyLines = formset_factory(LineForm, formset=LinesBase, extra=0, min_num=1, max_num=MAX_LINES,
                              validate_min=True, validate_max=True, absolute_max=MAX_LINES, can_delete=True)


class PaymentForm(Styled, forms.ModelForm):
    request_token = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)
    paid_on = forms.DateField(initial=timezone.localdate, widget=forms.DateInput(attrs={"type": "date"}))

    class Meta:
        model = SupplyPayment
        fields = ("amount", "paid_on", "method", "reference")
        labels = {"amount": "Amount received (₹)", "method": "Payment method"}


class ConfirmForm(Styled, forms.Form):
    date = forms.DateField(initial=timezone.localdate, widget=forms.DateInput(attrs={"type": "date"}), label="Actual supply date")
