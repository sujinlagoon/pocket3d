from django.db.models import Case, DecimalField, Exists, F, OuterRef, Subquery, When, Q
from django.db.models.functions import Coalesce


def with_prices(queryset):
    from apps.catalog.models import ProductVariant
    money = DecimalField(max_digits=12, decimal_places=2)
    variants = ProductVariant.objects.filter(product_id=OuterRef("pk"))
    active = variants.filter(is_active=True).annotate(option_price=Coalesce("price_override", "product__offer_price", "product__price", output_field=money))
    return queryset.annotate(pricing_has_variants=Exists(variants)).annotate(
        display_price=Case(When(pricing_has_variants=True, then=Subquery(active.order_by("option_price", "pk").values("option_price")[:1], output_field=money)), default=Coalesce("offer_price", "price"), output_field=money),
        display_max_price=Case(When(pricing_has_variants=True, then=Subquery(active.order_by("-option_price", "pk").values("option_price")[:1], output_field=money)), default=Coalesce("offer_price", "price"), output_field=money))


def filter_prices(queryset, minimum, maximum):
    from apps.catalog.models import ProductVariant
    options = ProductVariant.objects.filter(product_id=OuterRef("pk"), is_active=True).annotate(option_price=Coalesce("price_override", "product__offer_price", "product__price"))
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
