import logging

from django.db import transaction
from django.urls import reverse

from .constants import NotificationAudience, NotificationCategory
from .services import (
    create_in_app_notification,
    enqueue_transactional_email,
    notify_staff_operational,
)

logger = logging.getLogger("apps.notifications")


def _safe_run(fn):
    try:
        with transaction.atomic():
            fn()
    except Exception:
        logger.exception("Notification dispatch failed safely without interrupting caller.")


def _order_url(order):
    return reverse("orders:detail", args=[order.pk])


def _studio_order_url(order):
    return reverse("studio_orders:detail", args=[order.pk])


def _send_order_notification(
    order,
    *,
    event_type,
    subject,
    headline,
    body_message,
    dedup_suffix,
    notif_title,
    notif_message,
    shipment=None,
    detail_note="",
):
    def _op():
        context_data = {
            "customer_name": order.shipping_full_name or order.user.first_name,
            "order_number": order.order_number,
            "headline": headline,
            "body_message": body_message,
            "status_label": order.get_status_display(),
            "total_amount": f"{order.total:.2f}",
            "payment_method": order.payment_method,
            "detail_note": detail_note,
        }
        if shipment is not None:
            context_data.update(
                {
                    "courier": shipment.courier,
                    "awb": shipment.awb,
                    "tracking_url": shipment.tracking_url,
                }
            )
        dedup = f"order:{order.pk}:{dedup_suffix}"
        enqueue_transactional_email(
            user=order.user,
            recipient_email=order.customer_email,
            event_type=event_type,
            subject=subject,
            template_name="order_event",
            context_data=context_data,
            dedup_key=dedup,
            category=NotificationCategory.TRANSACTIONAL,
        )
        create_in_app_notification(
            user=order.user,
            audience=NotificationAudience.CUSTOMER,
            notification_type="order",
            title=notif_title,
            message=notif_message,
            action_url=_order_url(order),
            dedup_key=dedup,
        )

    _safe_run(_op)


def notify_order_placed(order):
    _send_order_notification(
        order,
        event_type="order.placed",
        subject=f"Order received: {order.order_number}",
        headline="We received your order",
        body_message="Thank you for shopping with Pocket3D. Your order has been recorded.",
        dedup_suffix="placed",
        notif_title=f"Order {order.order_number} placed",
        notif_message=f"Total ₹{order.total:.2f} ({order.payment_method.upper() or 'Pending'}).",
    )


def notify_order_confirmed(order):
    _send_order_notification(
        order,
        event_type="order.confirmed",
        subject=f"Order confirmed: {order.order_number}",
        headline="Your order is confirmed",
        body_message="Your order is confirmed and queued for preparation.",
        dedup_suffix="confirmed",
        notif_title=f"Order {order.order_number} confirmed",
        notif_message="Your order is confirmed and being prepared.",
    )


def notify_payment_paid(order):
    _send_order_notification(
        order,
        event_type="order.payment_paid",
        subject=f"Payment received: {order.order_number}",
        headline="Payment successful",
        body_message="We have verified your payment for this order.",
        dedup_suffix="payment_paid",
        notif_title=f"Payment received for {order.order_number}",
        notif_message=f"Verified payment of ₹{order.total:.2f}.",
    )


def notify_payment_expired(order):
    _send_order_notification(
        order,
        event_type="order.payment_expired",
        subject=f"Payment expired: {order.order_number}",
        headline="Payment window expired",
        body_message="Your payment session expired before confirmation. Reserved items have been released.",
        dedup_suffix="payment_expired",
        notif_title=f"Payment expired for {order.order_number}",
        notif_message="Payment was not completed in time and stock was released.",
    )


def notify_order_cancelled(order):
    _send_order_notification(
        order,
        event_type="order.cancelled",
        subject=f"Order cancelled: {order.order_number}",
        headline="Order cancelled",
        body_message="Your pending order has been cancelled and reserved inventory has been released.",
        dedup_suffix="cancelled",
        notif_title=f"Order {order.order_number} cancelled",
        notif_message=order.cancellation_reason or "Order was cancelled.",
    )


def notify_order_status(order, *, shipment=None):
    status = order.status
    if status == "processing":
        _send_order_notification(
            order,
            event_type="order.processing",
            subject=f"Order processing: {order.order_number}",
            headline="Your order is being processed",
            body_message="Our studio team is preparing and packing your items.",
            dedup_suffix="processing",
            notif_title=f"Order {order.order_number} is processing",
            notif_message="Your order is currently being prepared.",
        )
    elif status == "shipped":
        msg = "Your order has been dispatched."
        if shipment is not None:
            msg = f"Dispatched via {shipment.courier} (AWB: {shipment.awb})."
        _send_order_notification(
            order,
            event_type="order.shipped",
            subject=f"Order shipped: {order.order_number}",
            headline="Your order has shipped",
            body_message=msg,
            dedup_suffix="shipped",
            notif_title=f"Order {order.order_number} shipped",
            notif_message=msg,
            shipment=shipment,
        )
    elif status == "delivered":
        _send_order_notification(
            order,
            event_type="order.delivered",
            subject=f"Order delivered: {order.order_number}",
            headline="Order delivered",
            body_message="Your order has been marked delivered. We hope you enjoy your prints!",
            dedup_suffix="delivered",
            notif_title=f"Order {order.order_number} delivered",
            notif_message="Your order has been delivered.",
        )


def notify_cancellation_requested(order, activity_id):
    _send_order_notification(
        order,
        event_type="order.cancel_requested",
        subject=f"Cancellation requested: {order.order_number}",
        headline="Cancellation request received",
        body_message="We received your cancellation request and our team will review it shortly.",
        dedup_suffix=f"cancel_req:{activity_id}",
        notif_title=f"Cancellation requested for {order.order_number}",
        notif_message="Your cancellation request is under review.",
        detail_note=f"Reason: {order.cancellation_reason}",
    )

    def _staff():
        notify_staff_operational(
            permission_codename="change_order",
            notification_type="cancellation",
            title=f"Cancellation request: {order.order_number}",
            message=f"Customer requested cancellation: {order.cancellation_reason}",
            action_url=_studio_order_url(order),
            dedup_prefix=f"staff:cancel_req:{order.pk}:{activity_id}",
        )

    _safe_run(_staff)


def notify_cancellation_decision(order, *, approved, activity_id):
    if approved:
        _send_order_notification(
            order,
            event_type="order.cancel_approved",
            subject=f"Cancellation approved: {order.order_number}",
            headline="Order cancellation approved",
            body_message="Your cancellation request was approved and your order has been cancelled.",
            dedup_suffix="cancel_approved",
            notif_title=f"Cancellation approved for {order.order_number}",
            notif_message="Your order has been cancelled.",
        )
    else:
        _send_order_notification(
            order,
            event_type="order.cancel_rejected",
            subject=f"Cancellation update: {order.order_number}",
            headline="Cancellation request declined",
            body_message="Your cancellation request could not be approved and your order remains active.",
            dedup_suffix=f"cancel_rejected:{activity_id}",
            notif_title=f"Cancellation declined for {order.order_number}",
            notif_message="Your cancellation request was declined.",
        )


def notify_refund_initiated(order):
    _send_order_notification(
        order,
        event_type="order.refund_initiated",
        subject=f"Refund initiated: {order.order_number}",
        headline="Refund initiated",
        body_message=f"A refund of ₹{order.total:.2f} has been approved and initiated.",
        dedup_suffix="refund_initiated",
        notif_title=f"Refund initiated for {order.order_number}",
        notif_message=f"Refund of ₹{order.total:.2f} is awaiting gateway confirmation.",
    )

    def _staff():
        notify_staff_operational(
            permission_codename="change_order",
            notification_type="refund",
            title=f"Refund initiated: {order.order_number}",
            message=f"Refund of ₹{order.total:.2f} initiated for order {order.order_number}.",
            action_url=_studio_order_url(order),
            dedup_prefix=f"staff:refund_init:{order.pk}",
        )

    _safe_run(_staff)


def notify_refund_result(order, *, state):
    if state == "SUCCESS":
        _send_order_notification(
            order,
            event_type="order.refund_succeeded",
            subject=f"Refund completed: {order.order_number}",
            headline="Refund completed",
            body_message=f"Your refund of ₹{order.total:.2f} has been completed by the payment gateway.",
            dedup_suffix="refund_succeeded",
            notif_title=f"Refund completed for {order.order_number}",
            notif_message=f"Refund of ₹{order.total:.2f} succeeded.",
        )
    elif state in ("FAILED", "CANCELLED"):
        _send_order_notification(
            order,
            event_type="order.refund_failed",
            subject=f"Refund issue: {order.order_number}",
            headline="Refund requires attention",
            body_message=f"The gateway reported refund status {state}. Our studio team will follow up.",
            dedup_suffix=f"refund_failed:{state}",
            notif_title=f"Refund {state.lower()} for {order.order_number}",
            notif_message=f"Gateway reported refund status: {state}.",
        )


def notify_low_stock(product, variant, remaining):
    sku = variant.sku if variant is not None else product.sku
    key_target = f"v{variant.pk}" if variant is not None else f"p{product.pk}"
    url = reverse("dashboard:product_manage", args=[product.pk])

    def _op():
        notify_staff_operational(
            permission_codename="change_product",
            notification_type="low_stock",
            title=f"Low stock alert: {sku}",
            message=f"{product.name} ({sku}) has {remaining} unit(s) remaining (threshold {product.low_stock_threshold}).",
            action_url=url,
            dedup_prefix=f"staff:low_stock:{key_target}:{remaining}",
        )

    transaction.on_commit(lambda: _safe_run(_op), robust=True)
