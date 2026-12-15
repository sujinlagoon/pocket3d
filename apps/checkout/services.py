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
from apps.cms.services import (
    get_business_settings,
    get_effective_currency,
    get_effective_shipping_values,
)
from apps.cms.tax import calculate_order_tax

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

    product_discount: Decimal = ZERO

    coupon_discount: Decimal = ZERO

    coupon_code: str = ""

    coupon_name: str = ""

    coupon_notice: str = ""

    zero_payable_error: str = ""

    tax_enabled: bool = False

    tax_pricing_mode: str = ""

    taxable_value: Decimal = ZERO

    cgst_amount: Decimal = ZERO

    sgst_amount: Decimal = ZERO

    igst_amount: Decimal = ZERO

    tax_amount: Decimal = ZERO

    place_of_supply: str = ""

    is_interstate: bool | None = None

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

    standard_shipping, free_shipping_threshold = get_effective_shipping_values()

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

    if cart_summary.merchandise_before_coupon <= ZERO:

        raise UnavailableCartError(
            "Your bag contains an invalid total."
        )


def build_checkout_summary(request):

    cart = get_request_cart(
        request,
        create=False,
    )

    user = request.user if request.user.is_authenticated else None

    cart_summary = get_cart_summary(cart, user=user)

    validate_checkout_cart(cart_summary)

    merchandise_total = (
        cart_summary.total.quantize(MONEY_PRECISION)
    )

    biz = get_business_settings()

    standard_shipping, threshold = get_effective_shipping_values(biz)

    shipping_charge = (
        ZERO
        if merchandise_total <= ZERO or merchandise_total >= threshold
        else standard_shipping
    )

    selected_address = get_selected_address(request)

    tax_result = calculate_order_tax(
        business_settings=biz,
        items=cart_summary.lines,
        coupon_discount=cart_summary.coupon_discount,
        shipping_charge=shipping_charge,
        place_of_supply=selected_address.state if selected_address else "",
    )

    remaining = max(
        ZERO,
        threshold - merchandise_total,
    )

    total = (
        merchandise_total + shipping_charge + tax_result.tax_added_to_total
    ).quantize(MONEY_PRECISION)

    zero_payable_error = ""
    if total <= ZERO:
        zero_payable_error = (
            "Payable order total must exceed ₹0.00. "
            "Remove the coupon or add more items to continue."
        )

    return CheckoutSummary(
        cart_summary=cart_summary,
        subtotal=cart_summary.subtotal,
        discount=cart_summary.discount,
        merchandise_total=merchandise_total,
        shipping_charge=shipping_charge,
        total=total,
        free_shipping_threshold=threshold,
        remaining_for_free_shipping=remaining,
        currency=get_effective_currency(biz),
        product_discount=cart_summary.product_discount,
        coupon_discount=cart_summary.coupon_discount,
        coupon_code=cart_summary.coupon_code,
        coupon_name=cart_summary.applied_coupon.name if cart_summary.applied_coupon else "",
        coupon_notice=cart_summary.coupon_notice,
        zero_payable_error=zero_payable_error,
        tax_enabled=tax_result.tax_enabled,
        tax_pricing_mode=tax_result.tax_pricing_mode,
        taxable_value=tax_result.taxable_value,
        cgst_amount=tax_result.cgst_amount,
        sgst_amount=tax_result.sgst_amount,
        igst_amount=tax_result.igst_amount,
        tax_amount=tax_result.tax_amount,
        place_of_supply=tax_result.place_of_supply,
        is_interstate=tax_result.is_interstate,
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