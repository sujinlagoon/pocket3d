from django import forms
from django.core.validators import URLValidator
from django.utils import timezone
from .models import Shipment

class DispatchForm(forms.Form):
    courier = forms.CharField(max_length=100)
    awb = forms.CharField(max_length=100)
    tracking_url = forms.CharField(max_length=500, required=False, validators=[URLValidator(schemes=['https'])])

def record_dispatch(order, data):
    # Caller holds the order row lock inside an atomic transaction.
    form = DispatchForm(data)
    if not form.is_valid():
        return False
    Shipment.objects.create(order=order, dispatched_at=timezone.now(), **form.cleaned_data)
    return True
