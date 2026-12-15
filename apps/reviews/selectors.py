from decimal import Decimal
from django.db.models import Avg, Count, DecimalField, IntegerField, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce

from apps.cart.session import is_customer_user
from apps.orders.constants import InventoryStatus, OrderStatus
from apps.orders.models import OrderItem

from .constants import MAX_RATING, MIN_RATING, ReviewStatus
from .models import ProductReview


def with_review_stats(queryset):
    approved = (
        ProductReview.objects.filter(
            product_id=OuterRef("pk"),
            status=ReviewStatus.APPROVED,
        )
        .order_by()
        .values("product_id")
    )
    count_sq = approved.annotate(c=Count("pk")).values("c")[:1]
    avg_sq = approved.annotate(a=Avg("rating")).values("a")[:1]
    return queryset.annotate(
        approved_review_count=Coalesce(
            Subquery(count_sq, output_field=IntegerField()),
            0,
        ),
        approved_avg_rating=Subquery(
            avg_sq,
            output_field=DecimalField(max_digits=4, decimal_places=2),
        ),
    )


def get_approved_product_reviews(product):
    return (
        ProductReview.objects.filter(
            product=product,
            status=ReviewStatus.APPROVED,
        )
        .select_related("user", "merchant_responded_by")
        .prefetch_related("images")
        .order_by("-created_at", "-pk")
    )


def get_product_rating_summary(product):
    rows = (
        ProductReview.objects.filter(
            product=product,
            status=ReviewStatus.APPROVED,
        )
        .values("rating")
        .annotate(count=Count("pk"))
    )
    counts = {star: 0 for star in range(MIN_RATING, MAX_RATING + 1)}
    total_count = 0
    weighted_sum = 0
    for row in rows:
        star = row["rating"]
        cnt = row["count"]
        if star in counts:
            counts[star] = cnt
            total_count += cnt
            weighted_sum += star * cnt

    average_rating = (
        (Decimal(weighted_sum) / Decimal(total_count)).quantize(Decimal("0.1"))
        if total_count > 0
        else Decimal("0.0")
    )
    distribution = []
    for star in range(MAX_RATING, MIN_RATING - 1, -1):
        cnt = counts[star]
        pct = round((cnt * 100) / total_count) if total_count > 0 else 0
        distribution.append({"stars": star, "count": cnt, "percent": pct})

    return {
        "total_count": total_count,
        "average_rating": average_rating,
        "distribution": distribution,
    }


def get_qualifying_order_item(user, product):
    if not is_customer_user(user):
        return None
    return (
        OrderItem.objects.filter(
            order__user=user,
            product=product,
            order__status=OrderStatus.DELIVERED,
            order__inventory_status=InventoryStatus.COMMITTED,
        )
        .select_related("order")
        .order_by("-order__created_at", "-pk")
        .first()
    )


def get_customer_product_review(user, product):
    if not is_customer_user(user):
        return None
    return (
        ProductReview.objects.filter(user=user, product=product)
        .prefetch_related("images")
        .first()
    )


def get_customer_reviews(user):
    if not is_customer_user(user):
        return ProductReview.objects.none()
    return (
        ProductReview.objects.filter(user=user)
        .select_related("product", "product__category")
        .prefetch_related("images")
        .order_by("-created_at", "-pk")
    )


def get_customer_reviews_by_product_ids(user, product_ids):
    if not is_customer_user(user) or not product_ids:
        return {}
    reviews = ProductReview.objects.filter(
        user=user,
        product_id__in=product_ids,
    )
    return {review.product_id: review for review in reviews}


def get_studio_reviews(search="", status="", rating=""):
    qs = ProductReview.objects.select_related(
        "product",
        "user",
        "moderated_by",
        "merchant_responded_by",
    ).prefetch_related("images")
    if search:
        qs = qs.filter(
            Q(product__name__icontains=search)
            | Q(title__icontains=search)
            | Q(description__icontains=search)
            | Q(user__email__icontains=search)
            | Q(user__first_name__icontains=search)
        )
    if status in ReviewStatus.values:
        qs = qs.filter(status=status)
    if rating in ("1", "2", "3", "4", "5"):
        qs = qs.filter(rating=int(rating))
    return qs.order_by("-created_at", "-pk")


def get_review_statistics():
    agg = ProductReview.objects.aggregate(
        total=Count("pk"),
        pending=Count("pk", filter=Q(status=ReviewStatus.PENDING)),
        approved=Count("pk", filter=Q(status=ReviewStatus.APPROVED)),
        rejected=Count("pk", filter=Q(status=ReviewStatus.REJECTED)),
    )
    return agg
