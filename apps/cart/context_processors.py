from .exceptions import CartOwnershipError
from .session import get_request_cart
from .selectors import get_cart_count


def cart_context(request):

    match = request.resolver_match

    if match and match.namespace not in (
        "storefront", "customer", "cart", "wishlist",
        "addresses", "checkout", "orders", "reviews", "notifications",
    ):

        return {
            "cart_count": 0,
        }

    try:

        cart = get_request_cart(
            request,
            create=False,
        )

    except CartOwnershipError:

        cart = None

    return {
        "cart_count": get_cart_count(cart),
    }
