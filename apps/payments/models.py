from django.db import models
from django.conf import settings
from django.db.models import Q, F
from core.models import TimeStampedModel

class Method(models.TextChoices):
    CASHFREE = 'cashfree', 'Cashfree'
    RAZORPAY = 'razorpay', 'Razorpay'
    COD = 'cod', 'Cash on Delivery'

class PaymentMethod(TimeStampedModel):
    code = models.CharField(max_length=20, choices=Method.choices, unique=True)
    enabled = models.BooleanField(default=False)
    mode = models.CharField(max_length=4, choices=[('test','Test'),('live','Live')], default='test')
    sort_order = models.PositiveIntegerField(default=10)
    is_default = models.BooleanField(default=False)
    cod_fee = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    cod_min = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    cod_max = models.DecimalField(max_digits=12, decimal_places=2, default=5000)
    cod_pincodes = models.TextField(blank=True, help_text='Comma-separated PIN codes; blank means unrestricted.')
    cod_made_to_order = models.BooleanField(default=False)
    maintenance_message = models.CharField(max_length=250, blank=True)
    class Meta:
        ordering = ['sort_order','code']
        constraints = [models.CheckConstraint(condition=Q(cod_fee__gte=0,cod_min__gte=0,cod_max__gte=F('cod_min')),name='payment_valid_cod_amounts')]

class SettingsAudit(TimeStampedModel):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    method = models.ForeignKey(PaymentMethod,on_delete=models.PROTECT)
    before = models.JSONField()
    after = models.JSONField()

from .online_models import PaymentAttempt

from .refund_models import RefundLedger
