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
        if order.status == 'pending_payment' and order.inventory_status == 'reserved':
            order.status = 'confirmed'
            order.payment_status = 'paid'
            order.inventory_status = 'committed'
            order.save(update_fields=['status','payment_status','inventory_status','updated_at'])
        if order.payment_status == 'refunded' and order.status == 'cancelled':
            return order
        if order.payment_status != 'paid':
            raise GatewayError('Paid order requires manual reconciliation.')
        attempt.status = 'paid'
        cleanup_paid_cart(order)
    elif state in ('EXPIRED','TERMINATED') and order.status == 'pending_payment':
        release_order_inventory(order)
        order.status = 'expired'
        order.save(update_fields=['status','updated_at'])
        attempt.status = 'failed'
    elif state == 'ACTIVE' and order.status == 'pending_payment' and result.get('payment_session_id'):
        attempt.status = 'session_created'
    attempt.save(update_fields=['status','updated_at'])
    return order


@csrf_exempt
@require_POST
def webhook(request):
    if not settings.DEBUG:
        return HttpResponse(status=404)
    raw = request.body
    if len(raw) > 262144:
        return HttpResponse(status=413)
    if not signature_valid(raw, request.headers.get('x-webhook-timestamp',''), request.headers.get('x-webhook-signature',''), config('CASHFREE_TEST_SECRET_KEY',default='')):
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
        apply_state(attempt.pk, call('/'+pid))
    except PaymentAttempt.DoesNotExist:
        return HttpResponse(status=404)
    except (GatewayError, PaymentAttempt.MultipleObjectsReturned):
        return HttpResponse(status=503)
    return HttpResponse(status=200)
