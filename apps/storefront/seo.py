import json
from urllib.parse import urlencode
from xml.sax.saxutils import escape as xml_escape

from django.core.cache import cache
from django.utils.safestring import mark_safe
from django.db.models import Max, Q
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.catalog.constants import ProductStatus
from apps.catalog.models import Category, Product
from apps.cms.constants import CmsPageStatus
from apps.cms.models import CmsPage
from apps.cms.services import get_business_settings

SITEMAP_CACHE_KEY = "pocket3d:seo:sitemap_urls"
SITEMAP_CACHE_TTL = 300


def safe_json_ld(data):
    encoded = (
        json.dumps(data, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    return mark_safe(encoded)


def build_canonical_url(request, path=None, query_params=None):
    target_path = path if path is not None else request.path
    if query_params:
        clean_params = [(k, v) for k, v in query_params.items() if v not in ("", None)]
        if clean_params:
            target_path = f"{target_path}?{urlencode(clean_params)}"
    return request.build_absolute_uri(target_path)


def build_organization_schema(request, business=None):
    biz = business or get_business_settings()
    data = {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": biz.store_name or "Pocket3D",
        "url": request.build_absolute_uri(reverse("storefront:home")),
    }
    if biz.legal_name:
        data["legalName"] = biz.legal_name
    if biz.logo:
        data["logo"] = request.build_absolute_uri(biz.logo.url)

    contact = {}
    if biz.effective_support_email:
        contact["email"] = biz.effective_support_email
    if biz.support_phone:
        contact["telephone"] = biz.support_phone
    if contact:
        data["contactPoint"] = {
            "@type": "ContactPoint",
            "contactType": "customer support",
            **contact,
        }

    same_as = [
        url
        for url in (biz.instagram_url, biz.facebook_url, biz.youtube_url, biz.x_url)
        if url
    ]
    if same_as:
        data["sameAs"] = same_as
    return data


def build_breadcrumb_schema(request, crumbs):
    items = []
    for idx, (label, path) in enumerate(crumbs, start=1):
        entry = {
            "@type": "ListItem",
            "position": idx,
            "name": str(label),
        }
        if path:
            entry["item"] = request.build_absolute_uri(path)
        items.append(entry)
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": items,
    }


def build_product_schema(request, *, product, available, rating_summary=None, business=None):
    biz = business or get_business_settings()
    canonical = build_canonical_url(request, reverse("storefront:product_detail", kwargs={"slug": product.slug}))
    images = [request.build_absolute_uri(img.image.url) for img in product.images.all() if img.image]

    low_price = getattr(product, "display_price", None) or product.effective_price
    high_price = getattr(product, "display_max_price", None) or low_price
    availability_url = (
        "https://schema.org/InStock" if available else "https://schema.org/OutOfStock"
    )

    if low_price is not None and high_price is not None and high_price > low_price:
        offer = {
            "@type": "AggregateOffer",
            "priceCurrency": biz.currency or "INR",
            "lowPrice": f"{low_price:.2f}",
            "highPrice": f"{high_price:.2f}",
            "offerCount": len(getattr(product, "public_variants", [])) or 1,
            "availability": availability_url,
            "url": canonical,
        }
    else:
        price_val = low_price if low_price is not None else product.effective_price
        offer = {
            "@type": "Offer",
            "priceCurrency": biz.currency or "INR",
            "price": f"{price_val:.2f}",
            "availability": availability_url,
            "url": canonical,
        }

    schema = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": product.name,
        "sku": product.sku,
        "description": product.effective_seo_description,
        "url": canonical,
        "brand": {
            "@type": "Brand",
            "name": biz.store_name or "Pocket3D",
        },
        "offers": offer,
    }
    if images:
        schema["image"] = images
    if product.category_id:
        schema["category"] = product.category.name
    if rating_summary and rating_summary.get("total_count", 0) > 0:
        schema["aggregateRating"] = {
            "@type": "AggregateRating",
            "ratingValue": str(rating_summary["average_rating"]),
            "reviewCount": int(rating_summary["total_count"]),
        }
    return schema


def get_sitemap_entries(request):
    items = cache.get(SITEMAP_CACHE_KEY)
    if items is None:
        items = [
            {"path": reverse("storefront:home"), "lastmod": None, "priority": "1.0"},
            {"path": reverse("storefront:shop"), "lastmod": None, "priority": "0.9"},
        ]

        active_categories = (
            Category.objects.filter(is_active=True)
            .filter(Q(parent__isnull=True) | Q(parent__is_active=True))
            .order_by("sort_order", "name")
            .only("slug", "updated_at")
        )
        for cat in active_categories:
            items.append(
                {
                    "path": f"{reverse('storefront:shop')}?{urlencode({'category': cat.slug})}",
                    "lastmod": cat.updated_at.date().isoformat() if cat.updated_at else None,
                    "priority": "0.8",
                }
            )

        active_products = (
            Product.objects.filter(status=ProductStatus.ACTIVE, category__is_active=True)
            .filter(Q(category__parent__isnull=True) | Q(category__parent__is_active=True))
            .order_by("-updated_at", "-pk")
            .only("slug", "updated_at")
        )
        for prod in active_products:
            items.append(
                {
                    "path": reverse("storefront:product_detail", kwargs={"slug": prod.slug}),
                    "lastmod": prod.updated_at.date().isoformat() if prod.updated_at else None,
                    "priority": "0.8",
                }
            )

        published_pages = (
            CmsPage.objects.filter(status=CmsPageStatus.PUBLISHED)
            .order_by("display_order", "title")
            .only("slug", "updated_at")
        )
        for page in published_pages:
            items.append(
                {
                    "path": reverse("storefront:cms_page", kwargs={"slug": page.slug}),
                    "lastmod": page.updated_at.date().isoformat() if page.updated_at else None,
                    "priority": "0.6",
                }
            )

        cache.set(SITEMAP_CACHE_KEY, items, SITEMAP_CACHE_TTL)

    return [
        {
            "loc": request.build_absolute_uri(item["path"]),
            "lastmod": item["lastmod"],
            "priority": item["priority"],
        }
        for item in items
    ]


@require_safe
def sitemap_xml(request):
    entries = get_sitemap_entries(request)
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for entry in entries:
        lines.append("  <url>")
        lines.append(f"    <loc>{xml_escape(entry['loc'])}</loc>")
        if entry["lastmod"]:
            lines.append(f"    <lastmod>{xml_escape(entry['lastmod'])}</lastmod>")
        lines.append(f"    <priority>{entry['priority']}</priority>")
        lines.append("  </url>")
    lines.append("</urlset>")
    response = HttpResponse("\n".join(lines), content_type="application/xml; charset=utf-8")
    response["Cache-Control"] = "public, max-age=300"
    return response


@require_safe
def robots_txt(request):
    sitemap_url = request.build_absolute_uri(reverse("storefront:sitemap_xml"))
    content = "\n".join(
        [
            "User-agent: *",
            "Disallow: /studio/",
            "Disallow: /account/",
            "Disallow: /cart/",
            "Disallow: /wishlist/",
            "Disallow: /checkout/",
            "Disallow: /notifications/",
            "Disallow: /reviews/",
            f"Sitemap: {sitemap_url}",
        ]
    )
    response = HttpResponse(content + "\n", content_type="text/plain; charset=utf-8")
    response["Cache-Control"] = "public, max-age=300"
    return response
