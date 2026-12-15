from django.core.cache import cache
from django.db.models import Q

from .constants import (
    CHECKOUT_LEGAL_SLUGS,
    CmsPageStatus,
    CmsPageType,
    LEGAL_REQUIRED_SLUGS,
)
from .models import CmsPage, PolicyAcceptance


def get_nav_cms_pages():
    from .signals import CMS_NAV_CACHE_KEY

    cached = cache.get(CMS_NAV_CACHE_KEY)
    if cached is not None:
        return cached
    pages = list(
        CmsPage.objects.filter(status=CmsPageStatus.PUBLISHED)
        .filter(
            Q(slug="about-us")
            | Q(show_in_header=True)
            | Q(show_in_footer=True)
        )
        .order_by("display_order", "title")
        .only("title", "slug", "show_in_header", "show_in_footer", "display_order")
    )
    about_page = next((p for p in pages if p.slug == "about-us"), None)
    header_pages = [p for p in pages if p.show_in_header]
    footer_pages = [p for p in pages if p.show_in_footer]
    result = (about_page, header_pages, footer_pages)
    cache.set(CMS_NAV_CACHE_KEY, result, 300)
    return result


def get_published_pages():
    return CmsPage.objects.filter(status=CmsPageStatus.PUBLISHED).order_by("display_order", "title")


def get_header_cms_pages():
    return list(get_published_pages().filter(show_in_header=True))


def get_footer_cms_pages():
    return list(get_published_pages().filter(show_in_footer=True))


def get_published_about_page():
    return CmsPage.objects.filter(
        slug="about-us",
        status=CmsPageStatus.PUBLISHED,
    ).first()


def get_published_legal_pages(slugs=None):
    qs = get_published_pages().filter(
        Q(page_type=CmsPageType.LEGAL) | Q(is_legal_required=True)
    )
    if slugs:
        qs = qs.filter(slug__in=list(slugs))
    return list(qs)


def get_required_registration_legal_pages():
    return get_published_legal_pages(slugs=LEGAL_REQUIRED_SLUGS)


def get_checkout_legal_pages():
    return get_published_legal_pages(slugs=CHECKOUT_LEGAL_SLUGS)


def get_studio_cms_pages(status="", page_type="", q=""):
    qs = CmsPage.objects.select_related("updated_by").order_by("display_order", "title")
    if status in CmsPageStatus.values:
        qs = qs.filter(status=status)
    if page_type in CmsPageType.values:
        qs = qs.filter(page_type=page_type)
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(slug__icontains=q))
    return qs


def get_policy_acceptances(user_id=None, source=""):
    qs = PolicyAcceptance.objects.select_related("user", "page", "order").order_by("-accepted_at", "-pk")
    if user_id:
        qs = qs.filter(user_id=user_id)
    if source:
        qs = qs.filter(source=source)
    return qs
