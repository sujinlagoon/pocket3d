from django.utils import timezone
from apps.cart.session import is_customer_user
from .constants import OrderStatus, PaymentStatus
from .models import Order

def get_customer_orders(user):
    return Order.objects.filter(user=user).prefetch_related('items') if is_customer_user(user) else Order.objects.none()

def get_customer_order(user,order_number):
    return get_customer_orders(user).filter(order_number=order_number).first()

def get_pending_order(user):
    return get_customer_orders(user).filter(status=OrderStatus.PENDING_PAYMENT).first()

def get_expired_order_ids(limit=None):
    qs = Order.objects.filter(
        status=OrderStatus.PENDING_PAYMENT,
        payment_status=PaymentStatus.PENDING,
        expires_at__lte=timezone.now(),
    ).order_by('pk').values_list('pk', flat=True)
    if limit is not None:
        qs = qs[:limit]
    return qs
