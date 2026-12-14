from django.db import models
from core.models import TimeStampedModel

class PaymentAttempt(TimeStampedModel):
    order = models.ForeignKey('orders.Order', on_delete=models.PROTECT, related_name='payment_attempts')
    gateway = models.CharField(max_length=20, choices=[('cashfree','Cashfree'),('razorpay','Razorpay')])
    request_key = models.UUIDField(unique=True, editable=False)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    currency = models.CharField(max_length=3, default='INR')
    provider_order_id = models.CharField(max_length=128, blank=True)
    status = models.CharField(max_length=20, default='created', choices=[('created','Created'),('session_created','Session created'),('failed','Failed'),('paid','Paid')])
    class Meta:
        db_table = 'payment_attempts'
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name='payment_attempt_positive_amount')]


class CheckoutCartSnapshot(TimeStampedModel):
    order = models.OneToOneField('orders.Order', on_delete=models.PROTECT, related_name='checkout_cart_snapshot')
    lines = models.JSONField(default=list)
    cleaned_at = models.DateTimeField(null=True, blank=True)
    removed_lines = models.PositiveIntegerField(default=0)
    class Meta:
        db_table = 'payment_cart_snapshots'


class GatewayObservation(TimeStampedModel):
    attempt = models.ForeignKey(PaymentAttempt, on_delete=models.PROTECT, related_name='observations')
    state = models.CharField(max_length=32)
    class Meta:
        db_table = 'payment_gateway_observations'
        constraints = [models.UniqueConstraint(fields=['attempt','state'], name='unique_attempt_observed_state')]
