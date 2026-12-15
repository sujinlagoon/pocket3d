from .selectors import get_wishlist_product_ids


def wishlist_context(request):

    match = request.resolver_match

    if match and match.namespace not in (
        "storefront", "customer", "cart", "wishlist",
        "addresses", "checkout", "orders", "reviews", "notifications",
    ):

        return {
            "wishlist_product_ids": set(),
            "wishlist_count": 0,
        }

    product_ids = get_wishlist_product_ids(
        request.user
    )

    return {
        "wishlist_product_ids": product_ids,
        "wishlist_count": len(product_ids),
    }
