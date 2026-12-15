from django.db import transaction
from django.utils import timezone
from apps.cart.models import Cart
from apps.payments.online_models import CheckoutCartSnapshot


def cleanup_paid_cart(order):
    # Caller holds the order lock. Never infer historical cart contents.
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError('Order transaction required')
    if order.payment_method != 'cashfree' or order.payment_status != 'paid' or order.inventory_status != 'committed':
        return 0
    snapshot = CheckoutCartSnapshot.objects.select_for_update().filter(order=order).first()
    if snapshot is None or snapshot.cleaned_at is not None:
        return 0
    cart = Cart.objects.select_for_update().filter(user_id=order.user_id).first()
    removed = 0
    if cart:
        current = {i.pk:i for i in cart.items.select_for_update().order_by('pk')}
        for line in snapshot.lines:
            item = current.get(line['id'])
            if item and item.quantity == line['quantity'] and item.updated_at.isoformat() == line['updated_at']:
                item.delete()
                removed += 1
        if removed > 0 and cart.applied_coupon_id is not None:
            cart.applied_coupon = None
            cart.save(update_fields=['applied_coupon', 'updated_at'])
    snapshot.cleaned_at = timezone.now()
    snapshot.removed_lines = removed
    snapshot.save(update_fields=['cleaned_at','removed_lines','updated_at'])
    return removed
