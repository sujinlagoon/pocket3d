from django.db import transaction
from django.core.exceptions import PermissionDenied
from .models import PaymentMethod, SettingsAudit
from .forms import PaymentMethodForm
from .gateways.config import credentials_ready

def can_manage(user):
    return user.is_authenticated and user.is_active and user.is_staff and (user.is_superuser or user.has_perm('payments.change_paymentmethod'))

def snapshot(method):
    return {name: str(getattr(method,name)) for name in PaymentMethodForm.Meta.fields}

@transaction.atomic
def update_method(user, code, data):
    if not can_manage(user): raise PermissionDenied
    methods = list(PaymentMethod.objects.select_for_update().order_by('pk'))
    method = next(m for m in methods if m.code == code)
    before = snapshot(method)
    form = PaymentMethodForm(data,instance=method)
    if not form.is_valid(): return form,False
    if form.cleaned_data['is_default']:
        for other in methods:
            if other.pk != method.pk and other.is_default:
                old = snapshot(other)
                other.is_default = False
                other.save(update_fields=['is_default','updated_at'])
                SettingsAudit.objects.create(actor=user,method=other,before=old,after=snapshot(other))
    form.save()
    SettingsAudit.objects.create(actor=user,method=method,before=before,after=snapshot(method))
    return form,True

def available_methods():
    return [m for m in PaymentMethod.objects.filter(enabled=True) if credentials_ready(m.code,m.mode)]