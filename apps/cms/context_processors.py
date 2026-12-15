from .selectors import get_nav_cms_pages
from .services import get_public_site_settings

STOREFRONT_NAMESPACES = (
    "storefront",
    "customer",
    "cart",
    "wishlist",
    "addresses",
    "checkout",
    "orders",
    "reviews",
    "notifications",
)


def site_context(request):
    match = request.resolver_match
    site_settings = getattr(request, "_site_settings", None)
    if site_settings is None:
        site_settings = get_public_site_settings()
        request._site_settings = site_settings

    if match and match.namespace and match.namespace not in STOREFRONT_NAMESPACES:
        return {
            "site_settings": site_settings,
            "cms_about_page": None,
            "cms_header_pages": [],
            "cms_footer_pages": [],
        }

    about_page, header_pages, footer_pages = get_nav_cms_pages()
    return {
        "site_settings": site_settings,
        "cms_about_page": about_page,
        "cms_header_pages": header_pages,
        "cms_footer_pages": footer_pages,
    }
