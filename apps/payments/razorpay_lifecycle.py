import json
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.orders.models import Order, OrderActivity
from apps.orders.services.inventory_service import release_order_inventory, restore_committed_inventory
from apps.payments.cart_cleanup import cleanup_paid_cart
from apps.payments.gateways.config import (
    active_gateway_mode,
    gateway_runtime_allowed,
    get_razorpay_config,
)
from apps.payments.gateways.razorpay_checkout import (
    RazorpayGatewayError,
    call,
    validate_order_response,
    verify_webhook_signature,
)
from apps.payments.models import PaymentAttempt, RefundLedger
from apps.payments.online_models import GatewayObservation
from apps.promotions.services import (
    finalize_coupon_redemption,
    release_coupon_redemption,
)


@transaction.atomic
def apply_state(attempt_id, result):
    attempt = PaymentAttempt.objects.get(pk=attempt_id, gateway="razorpay")
    order = Order.objects.select_for_update().get(pk=attempt.order_id, payment_method="razorpay")
    attempt = PaymentAttempt.objects.select_for_update().get(pk=attempt_id)
    validate_order_response(result, order, attempt.provider_order_id)

    state = (result.get("status") or "").lower()
    if state not in ("created", "attempted", "paid", "expired"):
        raise RazorpayGatewayError("Unrecognized Razorpay state.")
    if attempt.amount != order.total or attempt.currency != order.currency:
        raise RazorpayGatewayError("Payment attempt mismatch.")

    GatewayObservation.objects.get_or_create(attempt=attempt, state=state)

    if state == "paid":
        newly_paid = False
        if order.status == "pending_payment" and order.inventory_status == "reserved":
            order.status = "confirmed"
            order.payment_status = "paid"
            order.inventory_status = "committed"
            order.save(update_fields=["status", "payment_status", "inventory_status", "updated_at"])
            newly_paid = True
        if order.payment_status == "refunded" and order.status == "cancelled":
            return order
        if order.payment_status != "paid":
            raise RazorpayGatewayError("Paid order requires manual reconciliation.")
        attempt.status = "paid"
        finalize_coupon_redemption(order)
        cleanup_paid_cart(order)
        if order.tax_enabled:
            from apps.orders.invoice_service import issue_tax_invoice_for_order
            issue_tax_invoice_for_order(order)
        if newly_paid:
            from apps.notifications.events import notify_order_confirmed, notify_payment_paid
            notify_payment_paid(order)
            notify_order_confirmed(order)
    elif state == "expired" and order.status == "pending_payment":
        release_order_inventory(order)
        release_coupon_redemption(order)
        order.status = "expired"
        order.save(update_fields=["status", "updated_at"])
        attempt.status = "failed"
        from apps.notifications.events import notify_payment_expired
        notify_payment_expired(order)
    elif state in ("created", "attempted") and order.status == "pending_payment":
        attempt.status = "session_created"

    attempt.save(update_fields=["status", "updated_at"])
    return order


@transaction.atomic
def apply_refund_result(order_id, actor, refund_result):
    order = Order.objects.select_for_update().get(pk=order_id, payment_method="razorpay")
    attempt = PaymentAttempt.objects.filter(order=order, gateway="razorpay", status="paid").first()
    if attempt is None:
        raise RazorpayGatewayError("Verified paid Razorpay attempt required.")
    expected_paise = int((Decimal(order.total) * 100).quantize(Decimal("1")))
    try:
        valid = (
            refund_result.get("currency") == "INR"
            and int(refund_result.get("amount", 0)) == expected_paise
        )
    except (ValueError, TypeError, ArithmeticError):
        valid = False
    if not valid:
        raise RazorpayGatewayError("Razorpay refund amount or currency mismatch.")
    state = (refund_result.get("status") or "").lower()
    if state not in ("pending", "processed", "failed"):
        raise RazorpayGatewayError("Unknown Razorpay refund state.")

    ref_id = str(refund_result.get("id") or ("rzp_rf_" + uuid5(NAMESPACE_URL, str(order.idempotency_key)).hex[:24]))[:35]
    if state == "processed" and not (order.payment_status == "refunded" and order.status == "cancelled"):
        restore_committed_inventory(order)
        order.status = "cancelled"
        order.payment_status = "refunded"
        order.cancelled_at = timezone.now()
        order.save(update_fields=["status", "payment_status", "cancelled_at", "updated_at"])
        OrderActivity.objects.create(order=order, actor=actor, action="cancel_approve", before="requested", after="cancelled")
        from apps.orders.invoice_service import issue_credit_note_for_order
        issue_credit_note_for_order(order, reason=order.cancellation_reason or "Full refund after cancellation")
    RefundLedger.objects.update_or_create(
        order=order,
        defaults={
            "reference": ref_id,
            "provider_order_id": attempt.provider_order_id,
            "amount": order.total,
            "state": state.upper(),
        },
    )
    return state


@csrf_exempt
@require_POST
def webhook(request):
    from decouple import config

    allow_live = config("PAYMENTS_ALLOW_LIVE", default=False, cast=bool)
    allow_sandbox = settings.DEBUG or config("PAYMENTS_ALLOW_SANDBOX", default=False, cast=bool)
    if not allow_live and not allow_sandbox:
        return HttpResponse(status=404)
    mode = active_gateway_mode("razorpay", default="test")
    if not gateway_runtime_allowed("razorpay", mode):
        return HttpResponse(status=404)
    cfg = get_razorpay_config(mode=mode)
    raw = request.body
    if len(raw) > 262144:
        return HttpResponse(status=413)
    sig = request.headers.get("X-Razorpay-Signature", "")
    if not cfg or not verify_webhook_signature(raw_body=raw, signature=sig, webhook_secret=cfg["webhook_secret"]):
        return HttpResponse(status=403)
    try:
        event = json.loads(raw)
        payment_entity = event["payload"]["payment"]["entity"]
        rzp_order_id = payment_entity["order_id"]
        if not isinstance(rzp_order_id, str) or not rzp_order_id.startswith("order_"):
            return HttpResponse(status=400)
    except (ValueError, KeyError, TypeError):
        return HttpResponse(status=400)

    try:
        attempt = PaymentAttempt.objects.get(gateway="razorpay", provider_order_id=rzp_order_id)
        apply_state(attempt.pk, call(f"/orders/{rzp_order_id}", mode=mode))
    except PaymentAttempt.DoesNotExist:
        return HttpResponse(status=404)
    except (RazorpayGatewayError, PaymentAttempt.MultipleObjectsReturned):
        return HttpResponse(status=503)
    return HttpResponse(status=200)
