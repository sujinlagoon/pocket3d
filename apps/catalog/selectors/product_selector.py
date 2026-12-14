from django.db.models import Count, F, Q

from apps.catalog.constants import (
    ProductStatus,
    FulfillmentType,
)
from apps.catalog.models import Product
from apps.catalog.inventory import with_inventory
from apps.catalog.pricing import with_prices


def get_products(
    search="",
    status="",
    stock="",
    category="",
):

    queryset = (
        with_prices(with_inventory(Product.objects.all()))
        .select_related("category")
        .prefetch_related("images")
    )

    if search:
        queryset = queryset.filter(
            Q(name__icontains=search)
            | Q(sku__icontains=search)
            | Q(category__name__icontains=search)
        )

    if status in ProductStatus.values:
        queryset = queryset.filter(status=status)

    if category and str(category).isdigit():
        queryset = queryset.filter(
            category_id=category
        )

    if stock == "low":
        queryset = queryset.filter(
            fulfillment_type=FulfillmentType.READY_STOCK,
            sellable_quantity__gt=0,
            sellable_quantity__lte=F(
                "low_stock_threshold"
            ),
        )

    elif stock == "out":
        queryset = queryset.filter(
            fulfillment_type=FulfillmentType.READY_STOCK,
            sellable_quantity=0,
        )

    return queryset.order_by("-created_at", "-pk")


def get_product_statistics():

    return with_inventory(Product.objects.all()).aggregate(

        total=Count("pk"),

        active=Count(
            "pk",
            filter=Q(status=ProductStatus.ACTIVE),
        ),

        draft=Count(
            "pk",
            filter=Q(status=ProductStatus.DRAFT),
        ),

        low_stock=Count(
            "pk",
            filter=Q(
                status=ProductStatus.ACTIVE,
                fulfillment_type=(
                    FulfillmentType.READY_STOCK
                ),
                sellable_quantity__lte=F(
                    "low_stock_threshold"
                ),
            ),
        ),
    )