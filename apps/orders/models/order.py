from django.conf import settings
from django.db import models
from django.db.models import F, Q
from core.models import TimeStampedModel
from ..constants import OrderStatus, PaymentStatus, InventoryStatus
class Order(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='orders')
    order_number = models.CharField(max_length=64, unique=True, editable=False)
    idempotency_key = models.UUIDField(editable=False)
    status = models.CharField(max_length=20, choices=OrderStatus.choices, default=OrderStatus.PENDING_PAYMENT)
    payment_status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.PENDING)
    inventory_status = models.CharField(max_length=20, choices=InventoryStatus.choices, default=InventoryStatus.RESERVED)
    currency = models.CharField(max_length=3, default='INR')
    subtotal = models.DecimalField(max_digits=18, decimal_places=2)
    discount = models.DecimalField(max_digits=18, decimal_places=2)
    merchandise_total = models.DecimalField(max_digits=18, decimal_places=2)
    shipping_charge = models.DecimalField(max_digits=18, decimal_places=2)
    payment_method = models.CharField(max_length=20, default="", blank=True)
    payment_fee = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=18, decimal_places=2)
    item_count = models.PositiveIntegerField()
    customer_email = models.EmailField()
    shipping_full_name = models.CharField(max_length=150, blank=False)
    shipping_phone_number = models.CharField(max_length=10, blank=False)
    shipping_address_line_1 = models.CharField(max_length=255, blank=False)
    shipping_address_line_2 = models.CharField(max_length=255, blank=True)
    shipping_landmark = models.CharField(max_length=150, blank=True)
    shipping_city = models.CharField(max_length=100, blank=False)
    shipping_district = models.CharField(max_length=100, blank=True)
    shipping_state = models.CharField(max_length=2, blank=False)
    shipping_postal_code = models.CharField(max_length=6, blank=False)
    shipping_country = models.CharField(max_length=2, blank=False)
    expires_at = models.DateTimeField()
    cancelled_at = models.DateTimeField(null=True, blank=True)
    inventory_released_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.CharField(max_length=255, blank=True)
    class Meta:
        db_table = 'orders'
        ordering = ['-created_at', '-pk']
        indexes = [models.Index(fields=['user','-created_at'], name='order_user_created_idx'), models.Index(fields=['status','expires_at'], name='order_status_expiry_idx')]
        constraints = [
            models.UniqueConstraint(fields=['user','idempotency_key'], name='unique_order_customer_key'),
            models.CheckConstraint(condition=Q(subtotal__gte=0, discount__gte=0, merchandise_total__gt=0, shipping_charge__gte=0, payment_fee__gte=0, total__gt=0, item_count__gt=0), name='order_valid_amounts'),
            models.CheckConstraint(condition=Q(merchandise_total=F('subtotal')-F('discount')), name='order_valid_merchandise_total'),
            models.CheckConstraint(condition=Q(total=F('merchandise_total')+F('shipping_charge')+F('payment_fee')), name='order_valid_grand_total'),
        ]
    def __str__(self):
        return self.order_number
