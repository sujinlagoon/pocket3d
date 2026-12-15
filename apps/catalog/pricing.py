from django.db.models import Case, DecimalField, Exists, F, OuterRef, Subquery, When, Q
from django.db.models.functions import Coalesce
from django.utils import timezone


def active_product_price_expr(prefix="", now=None):
    now = now or timezone.now()
    money = DecimalField(max_digits=12, decimal_places=2)
    offer_active = (
        Q(**{f"{prefix}offer_price__isnull": False})
        & (
            Q(**{f"{prefix}offer_starts_at__isnull": True})
            | Q(**{f"{prefix}offer_starts_at__lte": now})
        )
        & (
            Q(**{f"{prefix}offer_ends_at__isnull": True})
            | Q(**{f"{prefix}offer_ends_at__gt": now})
        )
    )
    return Case(
        When(offer_active, then=F(f"{prefix}offer_price")),
        default=F(f"{prefix}price"),
        output_field=money,
    )


def with_prices(queryset):
    from apps.catalog.models import ProductVariant
    now = timezone.now()
    money = DecimalField(max_digits=12, decimal_places=2)
    variants = ProductVariant.objects.filter(product_id=OuterRef("pk"))
    product_price = active_product_price_expr(prefix="", now=now)
    variant_product_price = active_product_price_expr(prefix="product__", now=now)
    active = variants.filter(is_active=True).annotate(
        option_price=Coalesce("price_override", variant_product_price, output_field=money)
    )
    return queryset.annotate(pricing_has_variants=Exists(variants)).annotate(
        display_price=Case(
            When(
                pricing_has_variants=True,
                then=Subquery(
                    active.order_by("option_price", "pk").values("option_price")[:1],
                    output_field=money,
                ),
            ),
            default=product_price,
            output_field=money,
        ),
        display_max_price=Case(
            When(
                pricing_has_variants=True,
                then=Subquery(
                    active.order_by("-option_price", "pk").values("option_price")[:1],
                    output_field=money,
                ),
            ),
            default=product_price,
            output_field=money,
        ),
    )


def filter_prices(queryset, minimum, maximum):
    from apps.catalog.models import ProductVariant
    now = timezone.now()
    money = DecimalField(max_digits=12, decimal_places=2)
    variant_product_price = active_product_price_expr(prefix="product__", now=now)
    options = ProductVariant.objects.filter(
        product_id=OuterRef("pk"),
        is_active=True,
    ).annotate(
        option_price=Coalesce("price_override", variant_product_price, output_field=money)
    )
    base = Q(pricing_has_variants=False)
    if minimum is not None:
        options = options.filter(option_price__gte=minimum)
        base &= Q(display_price__gte=minimum)
    if maximum is not None:
        options = options.filter(option_price__lte=maximum)
        base &= Q(display_price__lte=maximum)
    return queryset.filter(base | Q(Exists(options)))


def price_bounds(product):
    if hasattr(product, "display_max_price"):
        return product.display_price, product.display_max_price
    variants = list(product.variants.all()) if product.pk else []
    if not variants:
        return product.effective_price, product.effective_price
    prices = [v.effective_price for v in variants if v.is_active]
    return (min(prices), max(prices)) if prices else (None, None)
