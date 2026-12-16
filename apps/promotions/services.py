from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.cart.session import is_customer_user
from apps.orders.constants import OrderStatus, PaymentStatus
from apps.orders.models import Order

from .constants import (
    DiscountType,
    EligibilityScope,
    MONEY_PRECISION,
    RedemptionStatus,
    ZERO,
)
from .exceptions import CouponInUseError, CouponValidationError
from .models import Coupon, CouponRedemption
from .selectors import get_coupon_by_code


@dataclass(frozen=True)
class CouponEvaluation:
    coupon: Coupon
    coupon_code: str
    discount_amount: Decimal
    eligible_merchandise: Decimal


def has_prior_customer_order(user):
    if not is_customer_user(user):
        return False
    return (
        Order.objects.filter(user=user)
        .filter(
            Q(
                status__in=[
                    OrderStatus.PENDING_PAYMENT,
                    OrderStatus.CONFIRMED,
                    OrderStatus.PROCESSING,
                    OrderStatus.SHIPPED,
                    OrderStatus.DELIVERED,
                ]
            )
            | Q(payment_status__in=[PaymentStatus.PAID, PaymentStatus.REFUNDED])
        )
        .exists()
    )


def _line_values(line):
    if hasattr(line, "product"):
        product = line.product
        unit_price = line.unit_price
        quantity = line.quantity
    elif hasattr(line, "item"):
        product = line.item.product
        unit_price = line.unit_price
        quantity = line.item.quantity
    else:
        raise TypeError("Unsupported line object for coupon evaluation.")
    return product, Decimal(unit_price), int(quantity)


def evaluate_coupon(
    coupon,
    lines,
    *,
    user=None,
    now=None,
    enforce_customer=True,
):
    if coupon is None:
        raise CouponValidationError("Coupon not found.")

    now = now or timezone.now()

    if not coupon.is_active:
        raise CouponValidationError("This coupon is currently inactive.")

    if coupon.starts_at is not None and coupon.starts_at > now:
        raise CouponValidationError("This coupon is not active yet.")

    if coupon.expires_at is not None and coupon.expires_at <= now:
        raise CouponValidationError("This coupon has expired.")

    if coupon.global_usage_limit is not None:
        used = CouponRedemption.objects.filter(
            coupon=coupon,
            status__in=[RedemptionStatus.RESERVED, RedemptionStatus.REDEEMED],
        ).count()
        if used >= coupon.global_usage_limit:
            raise CouponValidationError("This coupon has reached its usage limit.")

    if enforce_customer and user is not None and is_customer_user(user):
        if coupon.per_customer_usage_limit is not None:
            user_used = CouponRedemption.objects.filter(
                coupon=coupon,
                user=user,
                status__in=[RedemptionStatus.RESERVED, RedemptionStatus.REDEEMED],
            ).count()
            if user_used >= coupon.per_customer_usage_limit:
                raise CouponValidationError(
                    "You have already reached the usage limit for this coupon."
                )

        if coupon.first_order_only and has_prior_customer_order(user):
            raise CouponValidationError(
                "This coupon is valid for first-time orders only."
            )

    if not lines:
        raise CouponValidationError("Your shopping bag is empty.")

    eligible_product_ids = None
    eligible_category_ids = None

    if coupon.eligibility_scope == EligibilityScope.PRODUCTS:
        eligible_product_ids = set(
            coupon.eligible_products.values_list("pk", flat=True)
        )
    elif coupon.eligibility_scope == EligibilityScope.CATEGORIES:
        eligible_category_ids = set(
            coupon.eligible_categories.values_list("pk", flat=True)
        )

    eligible_merchandise = ZERO
    for line in lines:
        product, unit_price, quantity = _line_values(line)
        if quantity <= 0 or unit_price <= ZERO:
            continue
        if coupon.eligibility_scope == EligibilityScope.ALL:
            eligible = True
        elif coupon.eligibility_scope == EligibilityScope.PRODUCTS:
            eligible = product.pk in eligible_product_ids
        elif coupon.eligibility_scope == EligibilityScope.CATEGORIES:
            eligible = (
                product.category_id in eligible_category_ids
                or product.category.parent_id in eligible_category_ids
            )
        else:
            eligible = False
        if eligible:
            eligible_merchandise += unit_price * quantity

    eligible_merchandise = eligible_merchandise.quantize(MONEY_PRECISION)

    if eligible_merchandise <= ZERO:
        raise CouponValidationError(
            "This coupon does not apply to any items in your shopping bag."
        )

    if eligible_merchandise < coupon.minimum_purchase_amount:
        raise CouponValidationError(
            f"Minimum eligible purchase of ₹{coupon.minimum_purchase_amount:.2f} is required."
        )

    if coupon.discount_type == DiscountType.PERCENTAGE:
        raw_discount = (
            eligible_merchandise * coupon.discount_value / Decimal("100")
        ).quantize(MONEY_PRECISION, rounding=ROUND_HALF_UP)
    else:
        raw_discount = coupon.discount_value.quantize(MONEY_PRECISION)

    if coupon.maximum_discount_amount is not None:
        raw_discount = min(raw_discount, coupon.maximum_discount_amount)

    discount_amount = max(ZERO, min(raw_discount, eligible_merchandise)).quantize(
        MONEY_PRECISION
    )

    return CouponEvaluation(
        coupon=coupon,
        coupon_code=coupon.code,
        discount_amount=discount_amount,
        eligible_merchandise=eligible_merchandise,
    )


def create_coupon_redemption(*, order, coupon, discount_amount, redeemed=False):
    now = timezone.now()
    return CouponRedemption.objects.create(
        coupon=coupon,
        order=order,
        user=order.user,
        coupon_code=coupon.code,
        discount_amount=discount_amount,
        status=RedemptionStatus.REDEEMED if redeemed else RedemptionStatus.RESERVED,
        redeemed_at=now if redeemed else None,
    )


@transaction.atomic
def finalize_coupon_redemption(order):
    redemption = (
        CouponRedemption.objects.select_for_update()
        .filter(order=order)
        .first()
    )
    if redemption is None:
        return None
    if redemption.status == RedemptionStatus.RESERVED:
        redemption.status = RedemptionStatus.REDEEMED
        redemption.redeemed_at = timezone.now()
        redemption.save(update_fields=["status", "redeemed_at", "updated_at"])
    return redemption


@transaction.atomic
def release_coupon_redemption(order):
    redemption = (
        CouponRedemption.objects.select_for_update()
        .filter(order=order)
        .first()
    )
    if redemption is None:
        return None
    if redemption.status == RedemptionStatus.RESERVED:
        redemption.status = RedemptionStatus.RELEASED
        redemption.released_at = timezone.now()
        redemption.save(update_fields=["status", "released_at", "updated_at"])
    return redemption


@transaction.atomic
def apply_coupon_to_cart(cart, code, user=None):
    from apps.cart.services import lock_cart

    cart = lock_cart(cart)
    coupon = get_coupon_by_code(code)
    if coupon is None:
        raise CouponValidationError("Invalid coupon code.")

    items = list(
        cart.items.select_related(
            "product",
            "product__category",
            "product__category__parent",
            "variant",
        ).order_by("created_at", "pk")
    )

    effective_user = user or (cart.user if cart.user_id else None)
    evaluation = evaluate_coupon(
        coupon,
        items,
        user=effective_user,
        enforce_customer=is_customer_user(effective_user) if effective_user else False,
    )

    cart.applied_coupon = coupon
    cart.save(update_fields=["applied_coupon", "updated_at"])
    return evaluation


@transaction.atomic
def remove_coupon_from_cart(cart):
    from apps.cart.services import lock_cart

    cart = lock_cart(cart)
    if cart.applied_coupon_id is not None:
        cart.applied_coupon = None
        cart.save(update_fields=["applied_coupon", "updated_at"])


def revalidate_cart_coupon(cart, user=None, items=None):
    if cart is None or not cart.applied_coupon_id:
        return None, ""

    coupon = cart.applied_coupon
    if items is None:
        items = list(
            cart.items.select_related(
                "product",
                "product__category",
                "product__category__parent",
                "variant",
            ).order_by("created_at", "pk")
        )

    if not items:
        cart.applied_coupon = None
        cart.save(update_fields=["applied_coupon", "updated_at"])
        return None, ""

    effective_user = user or (cart.user if cart.user_id else None)
    enforce_customer = (
        is_customer_user(effective_user) if effective_user else False
    )

    try:
        evaluation = evaluate_coupon(
            coupon,
            items,
            user=effective_user,
            enforce_customer=enforce_customer,
        )
        return evaluation, ""
    except CouponValidationError as exc:
        code = coupon.code
        cart.applied_coupon = None
        cart.save(update_fields=["applied_coupon", "updated_at"])
        return None, f"Coupon {code} was removed: {exc}"


@transaction.atomic
def save_coupon(form):
    coupon = form.save(commit=False)
    coupon.full_clean()
    coupon.save()
    form.save_m2m()
    if coupon.eligibility_scope == EligibilityScope.ALL:
        coupon.eligible_products.clear()
        coupon.eligible_categories.clear()
    elif coupon.eligibility_scope == EligibilityScope.PRODUCTS:
        coupon.eligible_categories.clear()
    elif coupon.eligibility_scope == EligibilityScope.CATEGORIES:
        coupon.eligible_products.clear()
    return coupon


@transaction.atomic
def toggle_coupon_status(coupon, active):
    coupon = Coupon.objects.select_for_update().get(pk=coupon.pk)
    coupon.is_active = bool(active)
    coupon.save(update_fields=["is_active", "updated_at"])
    return coupon


@transaction.atomic
def delete_coupon(coupon):
    coupon = Coupon.objects.select_for_update().get(pk=coupon.pk)
    if coupon.has_orders:
        raise CouponInUseError(
            "Coupons referenced by orders cannot be deleted. Deactivate it instead."
        )
    coupon.delete()


@transaction.atomic
def save_banner(form):
    from core.images import optimize_field_for_context, schedule_media_cleanup
    from .models import PromotionalBanner

    prev_desktop = ("", None)
    prev_mobile = ("", None)
    if form.instance and form.instance.pk:
        prev = PromotionalBanner.objects.filter(pk=form.instance.pk).first()
        if prev is not None:
            if prev.image:
                prev_desktop = (prev.image.name, prev.image.storage)
            if prev.mobile_image:
                prev_mobile = (prev.mobile_image.name, prev.mobile_image.storage)

    banner = form.save(commit=False)
    banner.full_clean()
    banner.save()

    new_desktop = banner.image.name if banner.image else ""
    new_mobile = banner.mobile_image.name if banner.mobile_image else ""
    if prev_desktop[0] and prev_desktop[0] != new_desktop:
        schedule_media_cleanup(prev_desktop[0], storage=prev_desktop[1], delete_master=True)
    if prev_mobile[0] and prev_mobile[0] != new_mobile:
        schedule_media_cleanup(prev_mobile[0], storage=prev_mobile[1], delete_master=True)

    if banner.image:
        transaction.on_commit(
            lambda f=banner.image: optimize_field_for_context(f, "banner"),
            robust=True,
        )
    if banner.mobile_image:
        transaction.on_commit(
            lambda f=banner.mobile_image: optimize_field_for_context(f, "hero_mobile"),
            robust=True,
        )
    return banner


@transaction.atomic
def toggle_banner_status(banner, active):
    from .models import PromotionalBanner

    banner = PromotionalBanner.objects.select_for_update().get(pk=banner.pk)
    banner.is_active = bool(active)
    banner.save(update_fields=["is_active", "updated_at"])
    return banner


@transaction.atomic
def delete_banner(banner):
    from core.images import schedule_media_cleanup
    from .models import PromotionalBanner

    banner = PromotionalBanner.objects.select_for_update().get(pk=banner.pk)
    desktop = (banner.image.name, banner.image.storage) if banner.image else ("", None)
    mobile = (banner.mobile_image.name, banner.mobile_image.storage) if banner.mobile_image else ("", None)
    banner.delete()
    if desktop[0]:
        schedule_media_cleanup(desktop[0], storage=desktop[1], delete_master=True)
    if mobile[0]:
        schedule_media_cleanup(mobile[0], storage=mobile[1], delete_master=True)
