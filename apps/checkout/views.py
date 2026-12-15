from django.contrib import messages
from django.shortcuts import redirect, render

from django.views.decorators.cache import never_cache

from django.views.decorators.http import (
    require_http_methods,
)

from apps.accounts.customer_decorators import (
    customer_required,
)

from apps.addresses.constants import (
    MAX_ADDRESSES_PER_CUSTOMER,
)

from apps.addresses.selectors import (
    get_customer_addresses,
)

from apps.payments.checkout_options import checkout_options
from apps.payments.cod_service import make_cod_token
from apps.cart.exceptions import CartError
from apps.cart.session import get_request_cart
from apps.cms.selectors import get_checkout_legal_pages
from apps.cms.services import get_business_settings
from apps.promotions.exceptions import CouponValidationError
from apps.promotions.forms import ApplyCouponForm
from apps.promotions.services import (
    apply_coupon_to_cart,
    remove_coupon_from_cart,
)

from .exceptions import CheckoutError

from .forms import CheckoutAddressForm

from .services import (
    build_checkout_summary,
    get_selected_address,
    select_shipping_address,
)


@never_cache
@customer_required
@require_http_methods(["GET", "POST"])
def checkout_detail(request):

    try:

        summary = build_checkout_summary(request)

    except CheckoutError as error:

        messages.error(
            request,
            str(error),
        )

        return redirect("cart:detail")

    if summary.coupon_notice:
        messages.warning(
            request,
            summary.coupon_notice,
        )

    addresses = list(
        get_customer_addresses(request.user)
    )

    selected_address = get_selected_address(
        request
    )

    form = CheckoutAddressForm(
        request.POST if request.method == "POST" else None,
        user=request.user,
        initial={
            "address": (
                selected_address.pk
                if selected_address
                else None
            ),
        },
    )

    if request.method == "POST" and form.is_valid():

        try:

            select_shipping_address(
                request,
                form.cleaned_data["address"].pk,
            )

        except CheckoutError as error:

            form.add_error(
                "address",
                str(error),
            )

        else:

            messages.success(
                request,
                "Delivery address selected.",
            )

            return redirect("checkout:detail")

    from .cashfree_views import token
    options = checkout_options(summary, selected_address)
    biz = get_business_settings()
    checkout_legal_pages = get_checkout_legal_pages()
    return render(
        request,
        "storefront/checkout/page.html",
        {
            "summary": summary,
            "payment_options": options,
            "cashfree_token": token(request, selected_address, summary),
            "pending_cashfree": Order.objects.filter(user=request.user, payment_method="cashfree", status="pending_payment").first(),
            "cod_token": make_cod_token(request.user, selected_address, summary, options),
            "addresses": addresses,
            "selected_address": selected_address,
            "form": form,
            "can_add_address": (
                len(addresses)
                < MAX_ADDRESSES_PER_CUSTOMER
            ),
            "checkout_legal_pages": checkout_legal_pages,
            "require_legal_consent": bool(biz.require_legal_consent and checkout_legal_pages),
        },
    )


from django.core import signing
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST, require_safe
from apps.orders.models import Order
from apps.orders.services import create_order
from apps.orders.exceptions import OrderError

@never_cache
@customer_required
@require_POST
def place_cod(request):
    try:
        biz = get_business_settings()
        if biz.require_legal_consent and get_checkout_legal_pages():
            if request.POST.get("accept_policies") != "on":
                messages.error(request, "Please accept the published legal policies to place your order.")
                return redirect("checkout:detail")
        data = signing.loads(request.POST.get('cod_token', ''), salt='pocket3d.cod', max_age=900)
        if data['user'] != request.user.pk or request.POST.get('payment_preview') != 'cod':
            raise signing.BadSignature('Invalid checkout')
        order = create_order(user=request.user, address_id=data['quote'][0], idempotency_key=data['key'], cod=True, quote=data['quote'])
    except (signing.BadSignature, OrderError) as error:
        messages.error(request, 'Checkout expired or invalid. Review your order.' if isinstance(error, signing.BadSignature) else str(error))
        return redirect('checkout:detail')
    return redirect('checkout:success', number=order.order_number)

@never_cache
@customer_required
@require_safe
def order_success(request, number):
    order = get_object_or_404(Order, user=request.user, order_number=number, payment_method='cod')
    return render(request, 'storefront/checkout/success.html', {'order': order})


@never_cache
@customer_required
@require_POST
def checkout_apply_coupon(request):
    cart = get_request_cart(request, create=False)
    if cart is None or not cart.items.exists():
        messages.error(request, "Your shopping bag is empty.")
        return redirect("cart:detail")
    form = ApplyCouponForm(request.POST)
    if not form.is_valid():
        messages.error(request, " ".join(str(e) for errs in form.errors.values() for e in errs))
        return redirect("checkout:detail")
    try:
        evaluation = apply_coupon_to_cart(
            cart=cart,
            code=form.cleaned_data["code"],
            user=request.user,
        )
    except (CouponValidationError, CartError) as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Coupon {evaluation.coupon_code} applied.")
    return redirect("checkout:detail")


@never_cache
@customer_required
@require_POST
def checkout_remove_coupon(request):
    cart = get_request_cart(request, create=False)
    if cart is not None:
        try:
            remove_coupon_from_cart(cart)
        except CartError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "Coupon removed.")
    return redirect("checkout:detail")
