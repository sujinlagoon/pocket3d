from datetime import datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db.models import Count, Max, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.orders.constants import OrderStatus, PaymentStatus

from .constants import UserRole
from .models import AccountAuditLog

User = get_user_model()

RELEVANT_PERMISSION_APPS = (
    "accounts",
    "addresses",
    "auth",
    "catalog",
    "business_hub",
    "notifications",
    "orders",
    "payments",
    "promotions",
    "reviews",
)

PAID_ORDER_FILTER = Q(
    orders__payment_status=PaymentStatus.PAID,
    orders__status__in=[
        OrderStatus.CONFIRMED,
        OrderStatus.PROCESSING,
        OrderStatus.SHIPPED,
        OrderStatus.DELIVERED,
    ],
)


def get_high_value_threshold():
    raw = getattr(settings, "HIGH_VALUE_CUSTOMER_THRESHOLD", "2000.00")
    try:
        val = Decimal(str(raw))
        return val if val >= Decimal("0.00") else Decimal("2000.00")
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("2000.00")


def get_inactive_cutoff():
    days = getattr(settings, "INACTIVE_CUSTOMER_DAYS", 90)
    try:
        days = max(1, int(days))
    except (TypeError, ValueError):
        days = 90
    return timezone.now() - timedelta(days=days)


def get_customer_base_queryset():
    return (
        User.objects.filter(
            role=UserRole.CUSTOMER,
            is_staff=False,
            is_superuser=False,
        )
        .annotate(
            total_order_count=Count("orders", distinct=True),
            completed_order_count=Count("orders", filter=PAID_ORDER_FILTER, distinct=True),
            paid_spend=Coalesce(Sum("orders__total", filter=PAID_ORDER_FILTER), Decimal("0.00")),
            cancelled_count=Count(
                "orders",
                filter=Q(orders__status=OrderStatus.CANCELLED),
                distinct=True,
            ),
            refunded_count=Count(
                "orders",
                filter=Q(orders__payment_status=PaymentStatus.REFUNDED),
                distinct=True,
            ),
            refunded_total=Coalesce(
                Sum("orders__total", filter=Q(orders__payment_status=PaymentStatus.REFUNDED)),
                Decimal("0.00"),
            ),
            last_order_at=Max("orders__created_at"),
        )
    )


def get_studio_customers(
    *,
    search="",
    status="",
    verified="",
    segment="",
    date_from="",
    date_to="",
):
    qs = get_customer_base_queryset()
    if search:
        qs = qs.filter(
            Q(email__icontains=search)
            | Q(first_name__icontains=search)
            | Q(last_name__icontains=search)
            | Q(phone_number__icontains=search)
            | Q(addresses__phone_number__icontains=search)
        ).distinct()

    if status == "active":
        qs = qs.filter(is_active=True)
    elif status == "inactive":
        qs = qs.filter(is_active=False)

    if verified == "verified":
        qs = qs.filter(is_email_verified=True)
    elif verified == "unverified":
        qs = qs.filter(is_email_verified=False)

    tz = timezone.get_current_timezone()
    if date_from:
        try:
            start_d = datetime.strptime(date_from, "%Y-%m-%d").date()
            qs = qs.filter(date_joined__gte=timezone.make_aware(datetime.combine(start_d, time.min), tz))
        except ValueError:
            pass
    if date_to:
        try:
            end_d = datetime.strptime(date_to, "%Y-%m-%d").date()
            qs = qs.filter(
                date_joined__lt=timezone.make_aware(datetime.combine(end_d + timedelta(days=1), time.min), tz)
            )
        except ValueError:
            pass

    cutoff = get_inactive_cutoff()
    threshold = get_high_value_threshold()

    if segment == "new":
        qs = qs.filter(is_active=True, completed_order_count=0)
    elif segment == "returning":
        qs = qs.filter(completed_order_count__gte=2)
    elif segment == "completed":
        qs = qs.filter(completed_order_count__gte=1)
    elif segment == "inactive":
        qs = qs.filter(
            Q(is_active=False)
            | Q(last_order_at__lt=cutoff)
            | (Q(last_order_at__isnull=True) & Q(date_joined__lt=cutoff))
        )
    elif segment == "high_value":
        qs = qs.filter(paid_spend__gte=threshold)

    return qs.order_by("-date_joined", "-pk")


def get_customer_segmentation_summary():
    cutoff = get_inactive_cutoff()
    threshold = get_high_value_threshold()
    rows = get_customer_base_queryset().values_list(
        "is_active",
        "completed_order_count",
        "paid_spend",
        "last_order_at",
        "date_joined",
    )
    total = active = new = returning = completed = inactive = high_value = 0
    for is_active, comp_count, paid_spend, last_order_at, date_joined in rows:
        total += 1
        if is_active:
            active += 1
            if comp_count == 0:
                new += 1
        if comp_count >= 1:
            completed += 1
        if comp_count >= 2:
            returning += 1
        if paid_spend >= threshold:
            high_value += 1
        if (
            not is_active
            or (last_order_at is not None and last_order_at < cutoff)
            or (last_order_at is None and date_joined < cutoff)
        ):
            inactive += 1

    return {
        "total": total,
        "active": active,
        "new": new,
        "returning": returning,
        "completed": completed,
        "inactive": inactive,
        "high_value": high_value,
        "high_value_threshold": threshold,
        "inactive_days": int(getattr(settings, "INACTIVE_CUSTOMER_DAYS", 90)),
    }


def get_customer_segments_for_row(customer, *, threshold=None, cutoff=None):
    threshold = threshold if threshold is not None else get_high_value_threshold()
    cutoff = cutoff if cutoff is not None else get_inactive_cutoff()
    segments = []
    if customer.is_active and getattr(customer, "completed_order_count", 0) == 0:
        segments.append("New")
    if getattr(customer, "completed_order_count", 0) >= 1:
        segments.append("Completed Purchase")
    if getattr(customer, "completed_order_count", 0) >= 2:
        segments.append("Returning")
    if getattr(customer, "paid_spend", Decimal("0.00")) >= threshold:
        segments.append("High Value")
    last_order_at = getattr(customer, "last_order_at", None)
    if (
        not customer.is_active
        or (last_order_at is not None and last_order_at < cutoff)
        or (last_order_at is None and customer.date_joined < cutoff)
    ):
        segments.append("Inactive")
    return segments


def get_studio_staff(*, search="", status="", role=""):
    qs = (
        User.objects.filter(
            Q(is_staff=True)
            | Q(is_superuser=True)
            | Q(role__in=[UserRole.STAFF, UserRole.ADMIN])
        )
        .prefetch_related("groups")
        .distinct()
    )
    if search:
        qs = qs.filter(
            Q(email__icontains=search)
            | Q(first_name__icontains=search)
            | Q(last_name__icontains=search)
        )
    if status == "active":
        qs = qs.filter(is_active=True)
    elif status == "inactive":
        qs = qs.filter(is_active=False)
    if role in (UserRole.STAFF, UserRole.ADMIN):
        qs = qs.filter(role=role)
    return qs.order_by("-is_superuser", "-date_joined", "email")


def get_assignable_permissions(actor):
    qs = (
        Permission.objects.filter(content_type__app_label__in=RELEVANT_PERMISSION_APPS)
        .select_related("content_type")
        .order_by("content_type__app_label", "codename")
    )
    if actor.is_superuser:
        return qs
    allowed_pks = [
        perm.pk
        for perm in qs
        if actor.has_perm(f"{perm.content_type.app_label}.{perm.codename}")
    ]
    return qs.filter(pk__in=allowed_pks)


def get_assignable_groups(actor):
    qs = Group.objects.prefetch_related("permissions__content_type").order_by("name")
    if actor.is_superuser:
        return qs
    allowed_pks = []
    for group in qs:
        if all(
            actor.has_perm(f"{perm.content_type.app_label}.{perm.codename}")
            for perm in group.permissions.all()
        ):
            allowed_pks.append(group.pk)
    return qs.filter(pk__in=allowed_pks)


def get_account_audit_logs(target_user=None, limit=100):
    qs = AccountAuditLog.objects.select_related("actor", "target_user", "target_group")
    if target_user is not None:
        qs = qs.filter(target_user=target_user)
    return qs[:limit]
