from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from apps.addresses.selectors import (
    get_customer_address,
    get_default_address,
    is_address_customer,
)

from apps.cart.selectors import (
    CartSummary,
    get_cart_summary,
)

from apps.cart.session import get_request_cart

from .constants import (
    ZERO,
    MONEY_PRECISION,
    CHECKOUT_ADDRESS_SESSION_KEY,
)

from .exceptions import (
    EmptyCartError,
    UnavailableCartError,
    InvalidShippingAddressError,
)


@dataclass(frozen=True)
class CheckoutSummary:

    cart_summary: CartSummary

    subtotal: Decimal

    discount: Decimal

    merchandise_total: Decimal

    shipping_charge: Decimal

    total: Decimal

    free_shipping_threshold: Decimal

    remaining_for_free_shipping: Decimal

    currency: str

    @property
    def has_free_shipping(self):

        return (
            self.merchandise_total > ZERO
            and self.shipping_charge == ZERO
        )

    @property
    def item_count(self):

        return self.cart_summary.item_count


def get_money_setting(name):

    try:

        value = Decimal(
            str(getattr(settings, name))
        )

        if not value.is_finite() or value < ZERO:

            raise ValueError(
                "Invalid monetary configuration."
            )

        return value.quantize(MONEY_PRECISION)

    except (
        AttributeError,
        InvalidOperation,
        ValueError,
        TypeError,
    ) as error:

        raise ImproperlyConfigured(
            f"Invalid checkout setting: {name}"
        ) from error


def calculate_shipping(merchandise_total):

    standard_shipping = get_money_setting(
        "CHECKOUT_STANDARD_SHIPPING"
    )

    free_shipping_threshold = get_money_setting(
        "CHECKOUT_FREE_SHIPPING_THRESHOLD"
    )

    if merchandise_total <= ZERO:

        return ZERO

    if merchandise_total >= free_shipping_threshold:

        return ZERO

    return standard_shipping


def validate_checkout_cart(cart_summary):

    if not cart_summary.lines:

        raise EmptyCartError(
            "Your shopping bag is empty."
        )

    if cart_summary.has_unavailable_items:

        raise UnavailableCartError(
            "Some items in your bag are unavailable. "
            "Please update your bag before checkout."
        )

    if cart_summary.total <= ZERO:

        raise UnavailableCartError(
            "Your bag contains an invalid total."
        )


def build_checkout_summary(request):

    cart = get_request_cart(
        request,
        create=False,
    )

    cart_summary = get_cart_summary(cart)

    validate_checkout_cart(cart_summary)

    merchandise_total = (
        cart_summary.total.quantize(MONEY_PRECISION)
    )

    shipping_charge = calculate_shipping(
        merchandise_total
    )

    threshold = get_money_setting(
        "CHECKOUT_FREE_SHIPPING_THRESHOLD"
    )

    remaining = max(
        ZERO,
        threshold - merchandise_total,
    )

    return CheckoutSummary(
        cart_summary=cart_summary,
        subtotal=cart_summary.subtotal,
        discount=cart_summary.discount,
        merchandise_total=merchandise_total,
        shipping_charge=shipping_charge,
        total=(
            merchandise_total + shipping_charge
        ).quantize(MONEY_PRECISION),
        free_shipping_threshold=threshold,
        remaining_for_free_shipping=remaining,
        currency=settings.CHECKOUT_CURRENCY,
    )


def get_selected_address(request):

    if not is_address_customer(request.user):

        return None

    selected_id = request.session.get(
        CHECKOUT_ADDRESS_SESSION_KEY
    )

    if (
        isinstance(selected_id, int)
        and not isinstance(selected_id, bool)
        and selected_id > 0
    ):

        address = get_customer_address(
            request.user,
            selected_id,
        )

        if address is not None:

            return address

    request.session.pop(
        CHECKOUT_ADDRESS_SESSION_KEY,
        None,
    )

    return get_default_address(request.user)


def select_shipping_address(request, address_id):

    if not is_address_customer(request.user):

        raise InvalidShippingAddressError(
            "A customer account is required."
        )

    address = get_customer_address(
        request.user,
        address_id,
    )

    if address is None:

        raise InvalidShippingAddressError(
            "Please select a valid shipping address."
        )

    request.session[
        CHECKOUT_ADDRESS_SESSION_KEY
    ] = address.pk

    return address


def clear_checkout_selection(request):

    request.session.pop(
        CHECKOUT_ADDRESS_SESSION_KEY,
        None,
    )