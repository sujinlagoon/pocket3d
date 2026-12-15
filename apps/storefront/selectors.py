from decimal import Decimal, InvalidOperation

from django.db.models import (
    Q,
    F,
    Prefetch,
    DecimalField,
)
from django.db.models.functions import Coalesce

from apps.catalog.constants import ProductStatus
from apps.catalog.pricing import with_prices, filter_prices
from apps.reviews.selectors import with_review_stats

from apps.catalog.models import (
    Category,
    Product,
    ProductImage,
    ProductVariant,
)


def get_public_categories():

    return (
        Category.objects
        .filter(is_active=True)
        .filter(
            Q(parent__isnull=True)
            | Q(parent__is_active=True)
        )
        .select_related("parent")
        .order_by("sort_order", "name")
    )


def get_home_categories():

    return get_public_categories().filter(
        parent__isnull=True
    )[:6]


def get_public_products():

    return (
        with_review_stats(with_prices(Product.objects.all()))
        .filter(
            status=ProductStatus.ACTIVE,
            category__is_active=True,
        )
        .filter(
            Q(category__parent__isnull=True)
            | Q(category__parent__is_active=True)
        )
        .select_related("category")
        .prefetch_related(
            Prefetch(
                "images",
                queryset=ProductImage.objects.order_by(
                    "sort_order",
                    "pk",
                ),
            ),
            Prefetch(
                "variants",
                queryset=ProductVariant.objects.filter(
                    is_active=True
                ).order_by("pk"),
                to_attr="public_variants",
            ),
        )
        .order_by("-created_at", "-pk")
    )


def get_featured_products(limit=8):

    return get_public_products().filter(
        is_featured=True
    )[:limit]


def get_latest_products(limit=8):

    return get_public_products()[:limit]


def parse_price(value):

    if not value:
        return None

    try:
        price = Decimal(value)

        if not price.is_finite():
            return None

        if price < 0 or price > Decimal("9999999999.99"):
            return None

        return price

    except (InvalidOperation, ValueError, TypeError):
        return None


def get_shop_products(
    search="",
    category="",
    min_price="",
    max_price="",
    sort="newest",
):

    products = get_public_products()

    if search:

        products = products.filter(
            Q(name__icontains=search)
            | Q(short_description__icontains=search)
            | Q(category__name__icontains=search)
        )

    if category:

        products = products.filter(
            Q(category__slug=category)
            | Q(category__parent__slug=category)
        )

    minimum = parse_price(min_price)
    maximum = parse_price(max_price)

    if minimum is not None or maximum is not None:
        products = filter_prices(products, minimum, maximum)

    sorting = {
        "newest": ("-created_at", "-pk"),
        "price_low": (F("display_price").asc(nulls_last=True), "pk"),
        "price_high": (F("display_max_price").desc(nulls_last=True), "pk"),
        "name": ("name", "pk"),
    }

    return products.order_by(
        *sorting.get(sort, sorting["newest"])
    )


def get_related_products(product, limit=4):

    return (
        get_public_products()
        .filter(category=product.category)
        .exclude(pk=product.pk)[:limit]
    )