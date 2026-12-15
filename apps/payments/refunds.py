"""Sandbox full refunds; durable intent stored in existing order activity."""
import re
from decimal import Decimal
from uuid import uuid5, NAMESPACE_URL
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.core.exceptions import ValidationError
from apps.orders.models import Order, OrderActivity
from apps.orders.services.inventory_service import restore_committed_inventory
from .models import PaymentAttempt, RefundLedger
from .gateways.cashfree_checkout import call, validate, GatewayError
from .gateways.config import active_gateway_mode, gateway_runtime_allowed


def approved(order):
    return order.studio_activity.filter(action='refund_start').exists()


def eligible(order):
    mode = active_gateway_mode('cashfree', default='test')
    return (gateway_runtime_allowed('cashfree', mode) and order.payment_method == 'cashfree' and order.payment_status == 'paid'
            and order.currency == 'INR' and order.status in ('confirmed','processing')
            and order.inventory_status == 'committed')


def identity(order):
    attempts = list(PaymentAttempt.objects.filter(order=order, gateway='cashfree', status='paid')[:2])
    if len(attempts) != 1:
        raise GatewayError('Exactly one verified payment attempt is required.')
    a = attempts[0]
    if a.amount != order.total or a.currency != order.currency or not re.fullmatch(r'p3d_[0-9a-f]{32}', a.provider_order_id):
        raise GatewayError('Payment attempt mismatch.')
    key = uuid5(NAMESPACE_URL, 'pocket3d-refund:'+str(order.idempotency_key))
    return a.provider_order_id, 'rf_'+key.hex, key


@transaction.atomic
def prepare(pk, actor, start):
    from apps.orders.cancellation import pending
    order = Order.objects.select_for_update().get(pk=pk)
    if not eligible(order) or not pending(order):
        raise ValidationError('Refund unavailable.')
    pid, rid, key = identity(order)
    if start and not approved(order):
        OrderActivity.objects.create(order=order, actor=actor, action='refund_start', before='requested', after='initiated')
        from apps.notifications.events import notify_refund_initiated
        notify_refund_initiated(order)
    elif not approved(order):
        raise ValidationError('Refund has not been approved.')
    RefundLedger.objects.get_or_create(order=order, defaults=dict(reference=rid, provider_order_id=pid, amount=order.total))
    return order, pid, rid, key


@transaction.atomic
def apply_result(pk, actor, result):
    order = Order.objects.select_for_update().get(pk=pk)
    pid, rid, _ = identity(order)
    try:
        valid = (result['order_id']==pid and result['refund_id']==rid and result['refund_currency']=='INR'
                 and Decimal(str(result['refund_amount']))==order.total)
    except (KeyError, TypeError, ValueError, ArithmeticError):
        valid = False
    if not valid or not approved(order):
        raise GatewayError('Refund identity or amount mismatch.')
    if order.payment_status == 'refunded' and order.status == 'cancelled':
        return 'SUCCESS'
    if not eligible(order):
        raise GatewayError('Refund requires manual reconciliation.')
    state = result.get('refund_status')
    if state not in ('SUCCESS','PENDING','ONHOLD','FAILED','CANCELLED'):
        raise GatewayError('Unknown refund status.')
    if state == 'SUCCESS':
        restore_committed_inventory(order)
        order.status='cancelled'; order.payment_status='refunded'; order.cancelled_at=timezone.now()
        order.save(update_fields=['status','payment_status','cancelled_at','updated_at'])
        OrderActivity.objects.create(order=order,actor=actor,action='cancel_approve',before='requested',after='cancelled')
        from apps.orders.invoice_service import issue_credit_note_for_order
        issue_credit_note_for_order(order, reason=order.cancellation_reason or 'Full refund after cancellation')
    if not order.studio_activity.filter(action='refund_status',after=state).exists():
        OrderActivity.objects.create(order=order,actor=actor,action='refund_status',before='initiated',after=state)
        from apps.notifications.events import notify_refund_result
        notify_refund_result(order, state=state)
    RefundLedger.objects.update_or_create(order=order, defaults=dict(reference=rid, provider_order_id=pid, amount=order.total, state=state))
    return state


def execute(pk, actor, start=False):
    if not (actor.is_authenticated and actor.is_active and actor.is_staff and actor.has_perm('orders.change_order')):
        raise ValidationError('Refund permission required.')
    order,pid,rid,key = prepare(pk,actor,start)
    path='/'+pid+'/refunds'
    if start:
        paid=validate(call('/'+pid),order,pid)
        if paid.get('order_status')!='PAID':
            raise GatewayError('Original payment not verified.')
        # Same merchant refund ID and idempotency key on every retry.
        call(path, {'refund_id':rid,'refund_amount':float(order.total),'refund_note':'Order cancellation'},key)
    return apply_result(pk,actor,call(path+'/'+rid))
