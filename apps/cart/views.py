from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.template.loader import render_to_string
from django.views.decorators.http import (
    require_safe,
    require_POST,
)
from django.views.decorators.cache import never_cache

from .exceptions import (
    CartError,
    CartOwnershipError,
    CartItemNotFoundError,
)

from .forms import (
    AddToCartForm,
    UpdateCartItemForm,
)

from .session import get_request_cart

from .selectors import get_cart_summary

from .services import (
    add_to_cart,
    update_cart_item,
    remove_cart_item,
    clear_cart,
)


def resolve_cart(request, create=False):

    try:

        return get_request_cart(
            request,
            create=create,
        )

    except CartOwnershipError as error:

        raise PermissionDenied(str(error))


def is_ajax(request):

    return (
        request.headers.get("X-Requested-With")
        == "XMLHttpRequest"
    )


def get_cart_context(request):

    cart = resolve_cart(request)

    return {
        "summary": get_cart_summary(cart),
    }


def cart_response(
    request,
    message,
    success=True,
    status=200,
):

    if is_ajax(request):

        context = get_cart_context(request)

        summary = context["summary"]

        html = render_to_string(
            "storefront/cart/content.html",
            context,
            request=request,
        )

        return JsonResponse(
            {
                "success": success,
                "message": message,
                "cart_count": summary.item_count,
                "subtotal": str(summary.subtotal),
                "discount": str(summary.discount),
                "total": str(summary.total),
                "html": html,
            },
            status=status,
        )

    if success:

        messages.success(request, message)

    else:

        messages.error(request, message)

    return redirect("cart:detail")


def form_error_response(request, form):

    errors = []

    for field_errors in form.errors.values():

        errors.extend(
            str(error)
            for error in field_errors
        )

    return cart_response(
        request,
        message=" ".join(errors),
        success=False,
        status=400,
    )


def service_error_response(request, error):

    status = 400

    if isinstance(error, CartItemNotFoundError):

        status = 404

    if isinstance(error, CartOwnershipError):

        status = 403

    return cart_response(
        request,
        message=str(error),
        success=False,
        status=status,
    )


@never_cache
@require_safe
def cart_detail(request):

    return render(
        request,
        "storefront/cart/page.html",
        get_cart_context(request),
    )


@never_cache
@require_POST
def cart_add(request):

    resolve_cart(request)

    form = AddToCartForm(request.POST)

    if not form.is_valid():

        return form_error_response(
            request,
            form,
        )

    cart = resolve_cart(
        request,
        create=True,
    )

    try:

        add_to_cart(
            cart=cart,
            product_id=form.cleaned_data["product_id"],
            variant_id=form.cleaned_data["variant_id"],
            quantity=form.cleaned_data["quantity"],
        )

    except CartError as error:

        return service_error_response(
            request,
            error,
        )

    return cart_response(
        request,
        message="Product added to your bag.",
    )


@never_cache
@require_POST
def cart_update(request, item_id):

    cart = resolve_cart(request)

    if cart is None:

        return service_error_response(
            request,
            CartItemNotFoundError(
                "Cart item not found."
            ),
        )

    form = UpdateCartItemForm(request.POST)

    if not form.is_valid():

        return form_error_response(
            request,
            form,
        )

    try:

        update_cart_item(
            cart=cart,
            item_id=item_id,
            quantity=form.cleaned_data["quantity"],
        )

    except CartError as error:

        return service_error_response(
            request,
            error,
        )

    return cart_response(
        request,
        message="Shopping bag updated.",
    )


@never_cache
@require_POST
def cart_remove(request, item_id):

    cart = resolve_cart(request)

    if cart is None:

        return service_error_response(
            request,
            CartItemNotFoundError(
                "Cart item not found."
            ),
        )

    try:

        remove_cart_item(
            cart=cart,
            item_id=item_id,
        )

    except CartError as error:

        return service_error_response(
            request,
            error,
        )

    return cart_response(
        request,
        message="Product removed from your bag.",
    )


@never_cache
@require_POST
def cart_clear(request):

    cart = resolve_cart(request)

    if cart is not None:

        try:

            clear_cart(cart)

        except CartError as error:

            return service_error_response(
                request,
                error,
            )

    return cart_response(
        request,
        message="Your shopping bag is empty.",
    )