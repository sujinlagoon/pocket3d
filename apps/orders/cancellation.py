from django.db import transaction
from django.utils import timezone
from django.core.exceptions import ValidationError
from .models import Order, OrderActivity
from .services.inventory_service import restore_committed_inventory


def eligible(order):
    from apps.payments.refunds import eligible as refund_eligible
    return (order.status in ('confirmed', 'processing') and order.inventory_status == 'committed' and order.payment_method == 'cod' and order.payment_status == 'pending') or refund_eligible(order)


def pending(order):
    return order.studio_activity.filter(action__in=['cancel_request', 'cancel_reject', 'cancel_approve']).order_by('-pk').values_list('action', flat=True).first() == 'cancel_request'


@transaction.atomic
def request_cancellation(order_id, user, reason):
    order = Order.objects.select_for_update().get(pk=order_id, user=user)
    reason = reason.strip()
    if not eligible(order) or pending(order) or not 1 <= len(reason) <= 255:
        raise ValidationError('Cancellation request unavailable or invalid reason.')
    order.cancellation_reason = reason
    order.save(update_fields=['cancellation_reason', 'updated_at'])
    activity = OrderActivity.objects.create(order=order, actor=user, action='cancel_request', before='none', after='requested')
    from apps.notifications.events import notify_cancellation_requested
    notify_cancellation_requested(order, activity.pk)


@transaction.atomic
def decide(order, actor, approve):
    order = Order.objects.select_for_update().get(pk=order.pk)
    if not eligible(order) or not pending(order):
        raise ValidationError('No eligible cancellation request.')
    if order.payment_method != 'cod':
        from apps.payments.refunds import approved
        if approve or approved(order):
            raise ValidationError('Use the refund workflow; approved refunds cannot be rejected.')
    if approve:
        restore_committed_inventory(order)
        order.status = 'cancelled'
        order.cancelled_at = timezone.now()
        order.save(update_fields=['status', 'cancelled_at', 'updated_at'])
    activity = OrderActivity.objects.create(order=order, actor=actor, action='cancel_approve' if approve else 'cancel_reject', before='requested', after='cancelled' if approve else 'rejected')
    from apps.notifications.events import notify_cancellation_decision
    notify_cancellation_decision(order, approved=approve, activity_id=activity.pk)
