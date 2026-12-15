from .constants import BannerLocation
from .selectors import get_active_banners


def promotions_context(request):
    match = request.resolver_match
    if match and match.namespace not in (
        "storefront",
        "customer",
        "cart",
        "wishlist",
        "addresses",
        "checkout",
        "orders",
        "reviews",
        "notifications",
    ):
        return {"announcement_banner": None}

    banners = getattr(request, "_all_active_banners", None)
    if banners is None:
        banners = list(get_active_banners())
        request._all_active_banners = banners

    announcement = next(
        (b for b in banners if b.location == BannerLocation.ANNOUNCEMENT),
        None,
    )
    return {
        "announcement_banner": announcement,
    }
