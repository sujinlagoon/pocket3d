from django.db import models
from core.models import TimeStampedModel

class RefundLedger(TimeStampedModel):
    order = models.OneToOneField('orders.Order', on_delete=models.PROTECT, related_name='refund_ledger')
    reference = models.CharField(max_length=35, unique=True)
    provider_order_id = models.CharField(max_length=128)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    state = models.CharField(max_length=20, default='INITIATED')
    class Meta:
        db_table = 'payment_refund_ledger'
