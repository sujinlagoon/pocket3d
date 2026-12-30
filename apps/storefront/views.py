from django.core.paginator import Paginator
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.template.loader import render_to_string
from django.views.decorators.vary import vary_on_headers
from django.views.decorators.http import require_safe
from django.views.decorators.cache import never_cache

from apps.catalog.constants import FulfillmentType
from apps.cart.session import is_customer_user
from apps.cms.constants import CmsPageStatus
from apps.cms.models import CmsPage
from apps.cms.sanitizer import get_cached_sanitized_cms_html
from apps.cms.services import get_public_site_settings
from .seo import (
    build_breadcrumb_schema,
    build_canonical_url,
    build_organization_schema,
    build_product_schema,
    safe_json_ld,
)
from apps.promotions.constants import BannerLocation
from apps.promotions.selectors import get_active_banners
from apps.reviews.forms import ProductReviewForm
from apps.reviews.selectors import (
    get_approved_product_reviews,
    get_customer_product_review,
    get_product_rating_summary,
    get_qualifying_order_item,
)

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

    biz = get_public_site_settings(request)
    all_banners = list(get_active_banners())
    request._all_active_banners = all_banners
    hero_banners = [
        b for b in all_banners
        if b.location == BannerLocation.HOMEPAGE_HERO and b.has_usable_desktop_image
    ]
    promo_banners = [b for b in all_banners if b.location == BannerLocation.HOMEPAGE]
    canonical_url = build_canonical_url(request)
    hero_image = None
    if hero_banners:
        hero_image = request.build_absolute_uri(hero_banners[0].image.url)
    elif hero_product is not None:
        imgs = list(hero_product.images.all())
        if imgs:
            hero_image = request.build_absolute_uri(imgs[0].image.url)
    if not hero_image and biz.logo:
        hero_image = request.build_absolute_uri(biz.logo.url)

    return render(
        request,
        "storefront/pages/home.html",
        {
            "categories": get_home_categories(),
            "featured_products": featured_products,
            "latest_products": latest_products,
            "hero_product": hero_product,
            "hero_banners": hero_banners,
            "promo_banners": promo_banners,
            "canonical_url": canonical_url,
            "meta_robots": "index,follow",
            "og_type": "website",
            "og_image": hero_image,
            "structured_data_json": [safe_json_ld(build_organization_schema(request, business=biz))],
        },
    )


@never_cache
@vary_on_headers("X-Pocket3D-Shop-Page")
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

    def page_url(number):
        params = filters.copy()
        params["page"] = number
        return f"{request.path}?{params.urlencode()}"

    next_page_url = page_url(page_obj.next_page_number()) if page_obj.has_next() else ""
    previous_page_url = page_url(page_obj.previous_page_number()) if page_obj.has_previous() else ""

    # Same filtered, ordered queryset and templates as the regular page.
    # Keep full pagination URLs crawlable and the lightweight response private.
    if request.headers.get("X-Pocket3D-Shop-Page") == "1":
        html = render_to_string(
            "storefront/components/shop_product_batch.html",
            {"page_obj": page_obj},
            request=request,
        )
        return JsonResponse({
            "html": html,
            "page": page_obj.number,
            "next_url": next_page_url,
            "total": paginator.count,
        })

    categories_list = list(get_public_categories())
    selected_cat_obj = next((c for c in categories_list if c.slug == category), None) if category else None

    has_non_category_filters = bool(search or min_price or max_price or (sort and sort != "newest"))
    canonical_params = {}
    if selected_cat_obj is not None:
        canonical_params["category"] = selected_cat_obj.slug
    if not has_non_category_filters and page_obj.number > 1:
        canonical_params["page"] = page_obj.number
    canonical_url = build_canonical_url(
        request,
        path=request.path,
        query_params=canonical_params,
    )
    meta_robots = "noindex,follow" if has_non_category_filters else "index,follow"

    crumbs = [("Home", request.build_absolute_uri("/")), ("Shop", request.build_absolute_uri(request.path))]
    if selected_cat_obj is not None:
        crumbs.append((selected_cat_obj.name, build_canonical_url(request, query_params={"category": selected_cat_obj.slug})))

    return render(
        request,
        "storefront/pages/shop.html",
        {
            "page_obj": page_obj,
            "categories": categories_list,
            "selected_category_obj": selected_cat_obj,
            "search": search,
            "selected_category": category,
            "min_price": min_price,
            "max_price": max_price,
            "sort": sort,
            "filter_query": filters.urlencode(),
            "next_page_url": next_page_url,
            "previous_page_url": previous_page_url,
            "product_count": paginator.count,
            "canonical_url": canonical_url,
            "meta_robots": meta_robots,
            "structured_data_json": [safe_json_ld(build_breadcrumb_schema(request, crumbs))],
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
                "original_price": str(product.price) if variant.price_override is None and product.is_offer_active else None,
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

    rating_summary = get_product_rating_summary(product)
    approved_reviews = get_approved_product_reviews(product)
    reviews_page = Paginator(approved_reviews, 5).get_page(
        request.GET.get("review_page")
    )

    customer_review = None
    can_review = False
    review_form = None
    if is_customer_user(request.user):
        customer_review = get_customer_product_review(request.user, product)
        if customer_review is not None:
            if customer_review.can_customer_edit:
                review_form = ProductReviewForm(
                    initial={
                        "rating": customer_review.rating,
                        "title": customer_review.title,
                        "description": customer_review.description,
                    }
                )
        elif get_qualifying_order_item(request.user, product) is not None:
            can_review = True
            review_form = ProductReviewForm()

    product_images = list(product.images.all())
    og_image = request.build_absolute_uri(product_images[0].image.url) if product_images else None
    crumbs = [
        ("Home", "/"),
        ("Shop", "/shop/"),
    ]
    if product.category_id:
        crumbs.append((product.category.name, f"/shop/?category={product.category.slug}"))
    crumbs.append((product.name, None))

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
            "rating_summary": rating_summary,
            "reviews_page": reviews_page,
            "customer_review": customer_review,
            "can_review": can_review,
            "review_form": review_form,
            "canonical_url": build_canonical_url(request),
            "meta_robots": "index,follow",
            "og_type": "product",
            "og_image": og_image,
            "structured_data_json": [
                safe_json_ld(
                    build_product_schema(
                        request,
                        product=product,
                        available=available,
                        rating_summary=rating_summary,
                    )
                ),
                safe_json_ld(build_breadcrumb_schema(request, crumbs)),
            ],
        },
    )


@never_cache
@require_safe
def cms_page(request, slug):
    # Always check current publication state before rendering a page.
    # Never cache a rendered response that contains session/cart/CSRF context.
    page = get_object_or_404(CmsPage, slug=slug.strip().lower())
    is_staff_preview = (
        request.GET.get("preview") == "1"
        and request.user.is_authenticated
        and request.user.is_active
        and request.user.is_staff
        and request.user.has_perm("cms.view_cmspage")
    )
    if page.status != CmsPageStatus.PUBLISHED and not is_staff_preview:
        raise Http404

    crumbs = [("Home", "/"), (page.title, None)]
    biz = get_public_site_settings(request)
    return render(
        request, "storefront/pages/cms_page.html",
        {
            "cms_page": page,
            "sanitized_content": get_cached_sanitized_cms_html(page.content),
            "is_preview": is_staff_preview and page.status != CmsPageStatus.PUBLISHED,
            "business": biz,
            "canonical_url": build_canonical_url(request),
            "meta_robots": "noindex,nofollow" if page.status != CmsPageStatus.PUBLISHED else "index,follow",
            "structured_data_json": [safe_json_ld(build_breadcrumb_schema(request, crumbs))],
        },
    )
