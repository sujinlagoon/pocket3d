from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db.models import Count, Q, Sum
from django.shortcuts import render
from django.utils import timezone

from apps.accounts.constants import UserRole
from apps.catalog.constants import ProductStatus
from apps.catalog.models import Product
from apps.notifications.constants import DeliveryStatus
from apps.notifications.models import EmailNotification
from apps.orders.constants import OrderStatus, PaymentStatus
from apps.orders.models import Order
from apps.payments.models import PaymentAttempt, RefundLedger

from ..decorators import studio_required

User = get_user_model()


@studio_required
def overview_view(request):
    user = request.user
    can_orders = user.has_perm("orders.view_order")
    can_products = user.has_perm("catalog.view_product")
    can_customers = user.has_perm("accounts.view_customer_account")
    can_emails = user.has_perm("notifications.view_emailnotification")

    now = timezone.now()
    zero = Decimal("0.00")

    if can_orders:
        order_stats = Order.objects.aggregate(
            total_orders=Count("pk"),
            paid_revenue=Sum(
                "total",
                filter=Q(
                    payment_status=PaymentStatus.PAID,
                    status__in=[
                        OrderStatus.CONFIRMED,
                        OrderStatus.PROCESSING,
                        OrderStatus.SHIPPED,
                        OrderStatus.DELIVERED,
                    ],
                ),
            ),
            overdue_pending=Count(
                "pk",
                filter=Q(status=OrderStatus.PENDING_PAYMENT, expires_at__lte=now),
            ),
        )
        paid_revenue = f"₹{order_stats['paid_revenue'] or zero:.2f}"
        total_orders = str(order_stats["total_orders"] or 0)
        overdue_pending = order_stats["overdue_pending"] or 0
        unresolved_attempts = (
            PaymentAttempt.objects.filter(
                order__status=OrderStatus.PENDING_PAYMENT,
                status__in=["created", "session_created"],
            ).count()
        )
        pending_refunds = RefundLedger.objects.filter(
            state__in=["INITIATED", "PENDING", "ONHOLD", "FAILED"],
        ).count()
        recent_orders = list(
            Order.objects.order_by("-created_at", "-pk")
            .only("pk", "order_number", "status", "payment_status", "total", "created_at")[:5]
        )
    else:
        paid_revenue = "Restricted"
        total_orders = "Restricted"
        overdue_pending = None
        unresolved_attempts = None
        pending_refunds = None
        recent_orders = []

    active_products = (
        str(Product.objects.filter(status=ProductStatus.ACTIVE).count())
        if can_products
        else "Restricted"
    )
    customer_count = (
        str(
            User.objects.filter(
                role=UserRole.CUSTOMER,
                is_staff=False,
                is_superuser=False,
            ).count()
        )
        if can_customers
        else "Restricted"
    )

    email_agg = (
        EmailNotification.objects.aggregate(
            failed=Count("pk", filter=Q(status=DeliveryStatus.FAILED)),
            retrying=Count("pk", filter=Q(status=DeliveryStatus.RETRYING)),
        )
        if can_emails
        else {"failed": None, "retrying": None}
    )

    stats = [
        {
            "label": "Verified Revenue",
            "value": paid_revenue,
            "description": "Paid non-cancelled orders",
        },
        {
            "label": "Total Orders",
            "value": total_orders,
            "description": "All customer orders",
        },
        {
            "label": "Active Products",
            "value": active_products,
            "description": "Published catalog items",
        },
        {
            "label": "Customers",
            "value": customer_count,
            "description": "Registered customer accounts",
        },
    ]

    context = {
        "page_title": "Overview",
        "stats": stats,
        "can_orders": can_orders,
        "can_emails": can_emails,
        "ops": {
            "overdue_pending": overdue_pending,
            "unresolved_attempts": unresolved_attempts,
            "pending_refunds": pending_refunds,
            "failed_emails": email_agg["failed"],
            "retrying_emails": email_agg["retrying"],
        },
        "recent_orders": recent_orders,
    }

    return render(
        request,
        "dashboard/overview.html",
        context,
    )
