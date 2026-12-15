import base64
import hashlib
import hmac
import json
from django.conf import settings
from django.db import transaction
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from decouple import config
from apps.orders.models import Order
from apps.orders.services.inventory_service import release_order_inventory
from apps.payments.models import PaymentAttempt
from apps.payments.online_models import GatewayObservation
from apps.payments.cart_cleanup import cleanup_paid_cart
from apps.payments.gateways.cashfree_checkout import call, validate, GatewayError
from apps.payments.gateways.config import active_gateway_mode, gateway_runtime_allowed
from apps.promotions.services import (
    finalize_coupon_redemption,
    release_coupon_redemption,
)


def signature_valid(raw, timestamp, signature, secret):
    if not secret or not timestamp or not signature:
        return False
    expected = base64.b64encode(hmac.new(secret.encode(), timestamp.encode()+raw, hashlib.sha256).digest()).decode()
    return hmac.compare_digest(expected, signature)


@transaction.atomic
def apply_state(attempt_id, result):
    attempt = PaymentAttempt.objects.get(pk=attempt_id, gateway='cashfree')
    order = Order.objects.select_for_update().get(pk=attempt.order_id, payment_method='cashfree')
    attempt = PaymentAttempt.objects.select_for_update().get(pk=attempt_id)
    validate(result, order, attempt.provider_order_id)
    state = result.get('order_status')
    if state not in ('PAID','ACTIVE','EXPIRED','TERMINATED','TERMINATION_REQUESTED'):
        raise GatewayError('Unrecognized gateway state.')
    if attempt.amount != order.total or attempt.currency != order.currency:
        raise GatewayError('Payment attempt mismatch.')
    GatewayObservation.objects.get_or_create(attempt=attempt,state=state)
    if state == 'PAID':
        newly_paid = False
        if order.status == 'pending_payment' and order.inventory_status == 'reserved':
            order.status = 'confirmed'
            order.payment_status = 'paid'
            order.inventory_status = 'committed'
            order.save(update_fields=['status','payment_status','inventory_status','updated_at'])
            newly_paid = True
        if order.payment_status == 'refunded' and order.status == 'cancelled':
            return order
        if order.payment_status != 'paid':
            raise GatewayError('Paid order requires manual reconciliation.')
        attempt.status = 'paid'
        finalize_coupon_redemption(order)
        cleanup_paid_cart(order)
        if order.tax_enabled:
            from apps.orders.invoice_service import issue_tax_invoice_for_order
            issue_tax_invoice_for_order(order)
        if newly_paid:
            from apps.notifications.events import notify_order_confirmed, notify_payment_paid
            notify_payment_paid(order)
            notify_order_confirmed(order)
    elif state in ('EXPIRED','TERMINATED') and order.status == 'pending_payment':
        release_order_inventory(order)
        release_coupon_redemption(order)
        order.status = 'expired'
        order.save(update_fields=['status','updated_at'])
        attempt.status = 'failed'
        from apps.notifications.events import notify_payment_expired
        notify_payment_expired(order)
    elif state == 'ACTIVE' and order.status == 'pending_payment' and result.get('payment_session_id'):
        attempt.status = 'session_created'
    attempt.save(update_fields=['status','updated_at'])
    return order


@csrf_exempt
@require_POST
def webhook(request):
    allow_live = config('PAYMENTS_ALLOW_LIVE', default=False, cast=bool)
    allow_sandbox = settings.DEBUG or config('PAYMENTS_ALLOW_SANDBOX', default=False, cast=bool)
    if not allow_live and not allow_sandbox:
        return HttpResponse(status=404)
    mode = active_gateway_mode('cashfree', default='live' if (not settings.DEBUG and allow_live) else 'test')
    if not gateway_runtime_allowed('cashfree', mode):
        return HttpResponse(status=404)
    secret_env = 'CASHFREE_LIVE_SECRET_KEY' if mode == 'live' else 'CASHFREE_TEST_SECRET_KEY'
    raw = request.body
    if len(raw) > 262144:
        return HttpResponse(status=413)
    if not signature_valid(raw, request.headers.get('x-webhook-timestamp',''), request.headers.get('x-webhook-signature',''), config(secret_env,default='')):
        return HttpResponse(status=403)
    try:
        event = json.loads(raw)
        pid = event['data']['order']['order_id']
        if not isinstance(pid,str) or not pid.startswith('p3d_') or len(pid)!=36 or any(c not in '0123456789abcdef' for c in pid[4:]):
            return HttpResponse(status=400)
    except (ValueError, KeyError, TypeError):
        return HttpResponse(status=400)
    try:
        attempt = PaymentAttempt.objects.get(gateway='cashfree',provider_order_id=pid)
        apply_state(attempt.pk, call('/'+pid, mode=mode))
    except PaymentAttempt.DoesNotExist:
        return HttpResponse(status=404)
    except (GatewayError, PaymentAttempt.MultipleObjectsReturned):
        return HttpResponse(status=503)
    return HttpResponse(status=200)
