from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from django.views.decorators.http import (
    require_safe,
    require_POST,
)

from django.views.decorators.cache import never_cache

from apps.accounts.customer_decorators import (
    customer_required,
)

from apps.cart.exceptions import CartError

from apps.cart.session import get_request_cart

from apps.cart.selectors import get_cart_count

from .exceptions import (
    WishlistError,
    WishlistItemNotFoundError,
)

from .selectors import (
    is_wishlist_customer,
    get_wishlist_count,
    get_wishlist_page_items,
)

from .services import (
    add_to_wishlist,
    remove_from_wishlist,
    move_to_cart,
)


def is_ajax(request):

    return (
        request.headers.get("X-Requested-With")
        == "XMLHttpRequest"
    )


def get_return_url(request):

    url = request.POST.get("next", "")

    if (
        url.startswith("/")
        and not url.startswith("//")
        and url_has_allowed_host_and_scheme(
            url=url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        )
    ):

        return url

    return reverse("wishlist:detail")


def check_customer(request):

    if is_wishlist_customer(request.user):

        return None

    if request.user.is_authenticated:

        raise PermissionDenied(
            "A customer account is required."
        )

    from urllib.parse import urlencode

    login_url = (
        reverse("customer:login")
        + "?"
        + urlencode({
            "next": get_return_url(request),
        })
    )

    if is_ajax(request):

        return JsonResponse(
            {
                "success": False,
                "message": "Sign in to save products.",
                "login_url": login_url,
            },
            status=401,
        )

    return redirect(login_url)


def wishlist_response(
    request,
    message,
    success=True,
    status=200,
    **extra,
):

    if is_ajax(request):

        return JsonResponse(
            {
                "success": success,
                "message": message,
                "wishlist_count": get_wishlist_count(
                    request.user
                ),
                **extra,
            },
            status=status,
        )

    if success:

        messages.success(request, message)

    else:

        messages.error(request, message)

    return redirect(get_return_url(request))


def error_response(request, error):

    status = 400

    if isinstance(
        error,
        WishlistItemNotFoundError,
    ):

        status = 404

    return wishlist_response(
        request,
        str(error),
        success=False,
        status=status,
    )


@never_cache
@customer_required
@require_safe
def wishlist_detail(request):

    items = get_wishlist_page_items(request.user)
    # Reuse the authenticated customer's complete wishlist for this request.
    # The header and heart controls need the IDs already loaded by the view.
    request._wishlist_product_ids = {item.product_id for item in items}

    return render(
        request,
        "storefront/wishlist/page.html",
        {"items": items},
    )


@never_cache
@require_POST
def wishlist_add(request, product_id):

    denied = check_customer(request)

    if denied is not None:

        return denied

    try:

        item, created = add_to_wishlist(
            request.user,
            product_id,
        )

    except WishlistError as error:

        return error_response(request, error)

    return wishlist_response(
        request,
        (
            "Saved to your wishlist."
            if created
            else "Already saved to your wishlist."
        ),
        product_id=item.product_id,
        saved=True,
    )


@never_cache
@require_POST
def wishlist_remove(request, product_id):

    denied = check_customer(request)

    if denied is not None:

        return denied

    remove_from_wishlist(
        request.user,
        product_id,
    )

    return wishlist_response(
        request,
        "Removed from your wishlist.",
        product_id=product_id,
        saved=False,
    )


@never_cache
@require_POST
def wishlist_move(request, product_id):

    denied = check_customer(request)

    if denied is not None:

        return denied

    try:

        cart = get_request_cart(
            request,
            create=True,
        )

        move_to_cart(
            request.user,
            cart,
            product_id,
        )

    except (WishlistError, CartError) as error:

        return error_response(request, error)

    return wishlist_response(
        request,
        "Product moved to your shopping bag.",
        product_id=product_id,
        saved=False,
        cart_count=get_cart_count(cart),
    )