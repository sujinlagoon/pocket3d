from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Sum

from .exceptions import CartError
from .services import get_available_quantity


ZERO = Decimal("0.00")


@dataclass
class CartLine:

    item: object
    unit_price: Decimal
    line_total: Decimal
    available_quantity: int
    is_available: bool
    error_message: str = ""


@dataclass
class CartSummary:

    lines: list
    item_count: int
    subtotal: Decimal
    discount: Decimal
    total: Decimal
    has_unavailable_items: bool
    product_discount: Decimal = ZERO
    coupon_discount: Decimal = ZERO
    applied_coupon: object = None
    coupon_code: str = ""
    coupon_notice: str = ""

    @property
    def merchandise_before_coupon(self):
        return max(ZERO, self.subtotal - self.product_discount)


def get_cart_items(cart):

    if cart is None:
        return []

    return cart.items.select_related(
        "product",
        "product__category",
        "product__category__parent",
        "variant",
    ).prefetch_related(
        "product__images",
    ).order_by(
        "created_at",
        "pk",
    )


def get_cart_count(cart):

    if cart is None:
        return 0

    result = cart.items.aggregate(
        total=Sum("quantity"),
    )

    return result["total"] or 0


def get_cart_summary(cart, user=None):

    lines = []

    subtotal = ZERO
    product_discount = ZERO
    merchandise_before_coupon = ZERO

    item_count = 0

    has_unavailable_items = False

    for item in get_cart_items(cart):

        unit_price = item.unit_price

        line_total = unit_price * item.quantity

        original_price = item.product.price

        if (
            item.variant_id
            and item.variant.price_override is not None
        ):

            original_price = item.variant.price_override

        original_price = max(
            original_price,
            unit_price,
        )

        available_quantity = 0

        is_available = True

        error_message = ""

        try:

            available_quantity = get_available_quantity(
                item.product,
                item.variant,
            )

            if item.quantity > available_quantity:

                is_available = False

                error_message = (
                    f"Only {available_quantity} "
                    f"unit(s) available."
                )

        except CartError as error:

            is_available = False

            error_message = str(error)

        if not is_available:

            has_unavailable_items = True

        lines.append(
            CartLine(
                item=item,
                unit_price=unit_price,
                line_total=line_total,
                available_quantity=available_quantity,
                is_available=is_available,
                error_message=error_message,
            ),
        )

        item_count += item.quantity

        subtotal += (
            original_price * item.quantity
        )

        product_discount += (
            (original_price - unit_price)
            * item.quantity
        )

        merchandise_before_coupon += line_total

    coupon_discount = ZERO
    applied_coupon = None
    coupon_code = ""
    coupon_notice = getattr(cart, "_last_coupon_notice", "") if cart is not None else ""

    if cart is not None and cart.applied_coupon_id is not None:
        from apps.promotions.services import revalidate_cart_coupon

        evaluation, notice = revalidate_cart_coupon(
            cart,
            user=user,
            items=lines,
        )
        if notice:
            coupon_notice = notice
        if evaluation is not None:
            coupon_discount = evaluation.discount_amount
            applied_coupon = evaluation.coupon
            coupon_code = evaluation.coupon_code

    total_discount = product_discount + coupon_discount
    total = max(ZERO, merchandise_before_coupon - coupon_discount)

    return CartSummary(
        lines=lines,
        item_count=item_count,
        subtotal=subtotal,
        discount=total_discount,
        total=total,
        has_unavailable_items=has_unavailable_items,
        product_discount=product_discount,
        coupon_discount=coupon_discount,
        applied_coupon=applied_coupon,
        coupon_code=coupon_code,
        coupon_notice=coupon_notice,
    )
