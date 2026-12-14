from django.db.models import BigIntegerField, Case, Exists, F, OuterRef, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce


def with_inventory(queryset):
    from apps.catalog.models import ProductVariant
    variants = ProductVariant.objects.filter(product_id=OuterRef("pk"))
    totals = variants.filter(is_active=True).order_by().values("product_id").annotate(total=Sum("stock_quantity")).values("total")
    return queryset.annotate(has_variants=Exists(variants), has_active_variants=Exists(variants.filter(is_active=True))).annotate(sellable_quantity=Case(When(has_variants=True, then=Coalesce(Subquery(totals, output_field=BigIntegerField()), Value(0))), default=F("stock_quantity"), output_field=BigIntegerField()))


def inventory_values(product):
    if hasattr(product, "sellable_quantity"):
        return product.has_variants, product.has_active_variants, product.sellable_quantity
    variants = list(product.variants.all()) if product.pk else []
    active = [v for v in variants if v.is_active]
    return bool(variants), bool(active), sum(v.stock_quantity for v in active) if variants else product.stock_quantity
