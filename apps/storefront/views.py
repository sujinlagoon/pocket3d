from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_safe
from django.views.decorators.cache import never_cache

from apps.catalog.constants import FulfillmentType

from .selectors import (
    get_home_categories,
    get_public_categories,
    get_public_products,
    get_featured_products,
    get_latest_products,
    get_shop_products,
    get_related_products,
)


@never_cache
@require_safe
def home(request):

    featured_products = list(
        get_featured_products()
    )

    latest_products = list(
        get_latest_products()
    )

    hero_product = (
        featured_products[0]
        if featured_products
        else latest_products[0]
        if latest_products
        else None
    )

    return render(
        request,
        "storefront/pages/home.html",
        {
            "categories": get_home_categories(),
            "featured_products": featured_products,
            "latest_products": latest_products,
            "hero_product": hero_product,
        },
    )


@never_cache
@require_safe
def shop(request):

    search = request.GET.get("search", "").strip()[:200]
    category = request.GET.get("category", "")[:180]
    min_price = request.GET.get("min_price", "")[:30]
    max_price = request.GET.get("max_price", "")[:30]
    sort = request.GET.get("sort", "newest")

    products = get_shop_products(
        search=search,
        category=category,
        min_price=min_price,
        max_price=max_price,
        sort=sort,
    )

    paginator = Paginator(products, 12)

    page_obj = paginator.get_page(
        request.GET.get("page")
    )

    filters = request.GET.copy()
    filters.pop("page", None)

    return render(
        request,
        "storefront/pages/shop.html",
        {
            "page_obj": page_obj,
            "categories": get_public_categories(),
            "search": search,
            "selected_category": category,
            "min_price": min_price,
            "max_price": max_price,
            "sort": sort,
            "filter_query": filters.urlencode(),
            "product_count": paginator.count,
        },
    )


@never_cache
@require_safe
def product_detail(request, slug):

    product = get_object_or_404(
        get_public_products(),
        slug=slug,
    )

    variants = product.public_variants

    made_to_order = (
        product.fulfillment_type
        == FulfillmentType.MADE_TO_ORDER
    )

    variant_data = []

    for variant in variants:

        variant_data.append(
            {
                "id": variant.pk,
                "color": variant.color,
                "color_hex": variant.color_hex,
                "size": variant.size,
                "material": variant.get_material_display(),
                "price": str(variant.effective_price),
                "original_price": str(product.price) if variant.price_override is None and product.offer_price is not None else None,
                "discount": product.discount_percentage if variant.price_override is None else 0,
                "available": (
                    made_to_order
                    or variant.stock_quantity > 0
                ),
            }
        )

    if variants:

        available = any(
            item["available"]
            for item in variant_data
        )

    elif product.variants.exists():

        available = False

    else:

        available = product.is_in_stock

    return render(
        request,
        "storefront/pages/product_detail.html",
        {
            "product": product,
            "variants": variants,
            "variant_data": variant_data,
            "available": available,
            "related_products": get_related_products(
                product
            ),
        },
    )