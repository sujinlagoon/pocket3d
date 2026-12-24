"""Bounded, read-only suggestions for the public storefront search overlay."""

from urllib.parse import urlencode

from django.db.models import Case, IntegerField, OuterRef, Q, Subquery, Value, When
from django.http import JsonResponse
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.catalog.models import ProductImage
from core.images import resolve_variant_urls

from .selectors import get_public_categories, get_shop_products


MIN_QUERY_LENGTH = 2
MAX_QUERY_LENGTH = 80
PRODUCT_LIMIT = 6
CATEGORY_LIMIT = 4


def _rank(query):
    return Case(
        When(name__iexact=query, then=Value(0)),
        When(name__istartswith=query, then=Value(1)),
        When(name__icontains=query, then=Value(2)),
        default=Value(3),
        output_field=IntegerField(),
    )


def _price_label(low, high):
    # Same displayed bounds and formatting as Product.price_label.
    if low is None:
        return "Unavailable"
    if low == high:
        return f"₹{low:.2f}"
    return f"₹{low:.2f} – ₹{high:.2f}"


def _thumbnail(name):
    if not name:
        return {"image": "", "image_fallback": ""}
    # Resolve existing optimized files only; never encode images in a GET.
    field = ProductImage(image=name).image
    urls = resolve_variant_urls(field, preset_name="thumb")
    return {
        "image": urls.get("webp_url") or urls.get("fallback_url") or "",
        "image_fallback": urls.get("fallback_url") or "",
    }


@never_cache
@require_safe
def search_suggestions(request):
    query = request.GET.get("q", "").strip()
    result = {"products": [], "categories": []}
    if not MIN_QUERY_LENGTH <= len(query) <= MAX_QUERY_LENGTH:
        response = JsonResponse(result)
        response["X-Robots-Tag"] = "noindex"
        return response

    primary_image = (
        ProductImage.objects.filter(product_id=OuterRef("pk"))
        .order_by("sort_order", "pk")
        .values("image")[:1]
    )
    # Reuse the exact public shop visibility and search predicates, with the
    # existing annotation-based pricing. Select only needed columns; no review,
    # variant or gallery prefetches, total COUNT, or per-product database calls.
    products = (
        get_shop_products(search=query)
        .prefetch_related(None)
        .annotate(suggestion_rank=_rank(query), suggestion_image=Subquery(primary_image))
        .order_by("suggestion_rank", "-created_at", "-pk")
        .values("name", "slug", "category__name", "display_price",
                "display_max_price", "suggestion_image")[:PRODUCT_LIMIT]
    )
    for product in products:
        result["products"].append({
            "name": product["name"],
            "category": product["category__name"],
            "price": _price_label(product["display_price"], product["display_max_price"]),
            "url": reverse("storefront:product_detail", args=[product["slug"]]),
            **_thumbnail(product["suggestion_image"]),
        })

    # Parent matches can expose the public subcategory choices, too.
    categories = (
        get_public_categories()
        .filter(Q(name__icontains=query) | Q(parent__name__icontains=query))
        .annotate(suggestion_rank=_rank(query))
        .order_by("suggestion_rank", "sort_order", "name", "pk")
        .values("name", "slug", "parent__name")[:CATEGORY_LIMIT]
    )
    shop_url = reverse("storefront:shop")
    for category in categories:
        result["categories"].append({
            "name": category["name"],
            "parent": category["parent__name"] or "",
            "url": f"{shop_url}?{urlencode({'category': category['slug']})}",
        })
    response = JsonResponse(result)
    response["X-Robots-Tag"] = "noindex"
    return response
