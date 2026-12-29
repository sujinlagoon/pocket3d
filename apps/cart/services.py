from dataclasses import dataclass

from django.db import transaction

from apps.catalog.constants import (
    ProductStatus,
    FulfillmentType,
)

from apps.catalog.models import (
    Product,
    ProductVariant,
)

from .constants import (
    MAX_ITEM_QUANTITY,
    MAX_CART_LINES,
)

from .exceptions import (
    CartError,
    CartOwnershipError,
    ProductUnavailableError,
    InvalidVariantError,
    InvalidQuantityError,
    InsufficientStockError,
    CartLimitError,
    CartItemNotFoundError,
)

from .models import Cart, CartItem
from .session import is_customer_user


@dataclass
class MergeResult:
    merged_quantity: int = 0
    skipped_quantity: int = 0
    coupon_notice: str = ""


def validate_quantity(quantity):

    if (
        isinstance(quantity, bool)
        or not isinstance(quantity, int)
    ):

        raise InvalidQuantityError(
            "Quantity must be a whole number."
        )

    if not 1 <= quantity <= MAX_ITEM_QUANTITY:

        raise InvalidQuantityError(
            f"Quantity must be between "
            f"1 and {MAX_ITEM_QUANTITY}."
        )

    return quantity


def validate_product_availability(product):

    if product.status != ProductStatus.ACTIVE:

        raise ProductUnavailableError(
            "This product is currently unavailable."
        )

    category = product.category

    if not category.is_active:

        raise ProductUnavailableError(
            "This product is currently unavailable."
        )

    if category.parent_id:

        if not category.parent.is_active:

            raise ProductUnavailableError(
                "This product is currently unavailable."
            )


def validate_variant(product, variant):

    if variant is None:

        if product.variants.exists():

            raise InvalidVariantError(
                "Please select an available product option."
            )

        return

    if variant.product_id != product.pk:

        raise InvalidVariantError(
            "Invalid product option."
        )

    if not variant.is_active:

        raise InvalidVariantError(
            "This product option is unavailable."
        )


def get_available_quantity(product, variant=None):

    validate_product_availability(product)
    validate_variant(product, variant)

    if product.fulfillment_type == (
        FulfillmentType.MADE_TO_ORDER
    ):

        return MAX_ITEM_QUANTITY

    if variant is not None:

        return min(
            variant.stock_quantity,
            MAX_ITEM_QUANTITY,
        )

    return min(
        product.stock_quantity,
        MAX_ITEM_QUANTITY,
    )


def validate_stock(product, variant, quantity):

    validate_quantity(quantity)

    available = get_available_quantity(
        product,
        variant,
    )

    if quantity > available:

        raise InsufficientStockError(
            f"Only {available} unit(s) available."
        )


def get_product(product_id):

    product = Product.objects.select_related(
        "category",
        "category__parent",
    ).filter(
        pk=product_id,
    ).first()

    if product is None:

        raise ProductUnavailableError(
            "Product not found."
        )

    return product


def get_variant(product, variant_id):

    if variant_id is None:
        return None

    variant = ProductVariant.objects.filter(
        pk=variant_id,
        product=product,
    ).first()

    if variant is None:

        raise InvalidVariantError(
            "Invalid product option."
        )

    return variant


def lock_cart(cart):

    locked = Cart.objects.select_for_update().filter(
        pk=cart.pk,
    ).first()

    if locked is None:

        raise CartOwnershipError(
            "Shopping cart is no longer available."
        )

    if (
        locked.user_id != cart.user_id
        or locked.guest_token != cart.guest_token
    ):

        raise CartOwnershipError(
            "Shopping cart ownership has changed."
        )

    return locked


@transaction.atomic
def add_to_cart(
    cart,
    product_id,
    quantity=1,
    variant_id=None,
):

    validate_quantity(quantity)

    original_cart = cart
    cart = lock_cart(cart)

    # Serialize adding a cart line with first-variant conversion. Acquire the
    # parent product lock before reading its availability and variant state.
    if not Product.objects.select_for_update().filter(pk=product_id).exists():
        raise ProductUnavailableError("Product not found.")
    product = get_product(product_id)

    variant = get_variant(
        product,
        variant_id,
    )

    validate_product_availability(product)
    validate_variant(product, variant)

    variant_key = variant.pk if variant else 0

    item = CartItem.objects.filter(
        cart=cart,
        product=product,
        variant_key=variant_key,
    ).first()

    if item is not None:

        new_quantity = item.quantity + quantity

        validate_stock(
            product,
            variant,
            new_quantity,
        )

        item.quantity = new_quantity

        item.save(
            update_fields=[
                "quantity",
                "updated_at",
            ],
        )

        _revalidate_cart_after_change(cart, original_cart)

        return item

    if cart.items.count() >= MAX_CART_LINES:

        raise CartLimitError(
            "Your cart has reached its maximum size."
        )

    validate_stock(
        product,
        variant,
        quantity,
    )

    item = CartItem(
        cart=cart,
        product=product,
        variant=variant,
        variant_key=variant_key,
        quantity=quantity,
    )

    item.full_clean()
    item.save()

    _revalidate_cart_after_change(cart, original_cart)

    return item


@transaction.atomic
def update_cart_item(cart, item_id, quantity):

    validate_quantity(quantity)

    original_cart = cart
    cart = lock_cart(cart)

    item = CartItem.objects.select_related(
        "product",
        "product__category",
        "product__category__parent",
        "variant",
    ).filter(
        cart=cart,
        pk=item_id,
    ).first()

    if item is None:

        raise CartItemNotFoundError(
            "Cart item not found."
        )

    validate_stock(
        item.product,
        item.variant,
        quantity,
    )

    item.quantity = quantity

    item.save(
        update_fields=[
            "quantity",
            "updated_at",
        ],
    )

    _revalidate_cart_after_change(cart, original_cart)

    return item


@transaction.atomic
def remove_cart_item(cart, item_id):

    original_cart = cart
    cart = lock_cart(cart)

    deleted, _ = CartItem.objects.filter(
        cart=cart,
        pk=item_id,
    ).delete()

    if not deleted:

        raise CartItemNotFoundError(
            "Cart item not found."
        )

    _revalidate_cart_after_change(cart, original_cart)


@transaction.atomic
def clear_cart(cart):

    cart = lock_cart(cart)

    cart.items.all().delete()

    if cart.applied_coupon_id is not None:
        cart.applied_coupon = None
        cart.save(update_fields=["applied_coupon", "updated_at"])


@transaction.atomic
def merge_guest_cart(user, guest_token):

    result = MergeResult()

    if not is_customer_user(user):

        raise CartOwnershipError(
            "Invalid customer account."
        )

    if not guest_token:
        return result

    customer_cart, _ = Cart.objects.get_or_create(
        user=user,
    )

    guest_cart = Cart.objects.filter(
        guest_token=guest_token,
        user__isnull=True,
    ).first()

    if guest_cart is None:
        return result

    # Lock both carts in consistent primary-key order.

    locked_carts = {
        cart.pk: cart
        for cart in Cart.objects.select_for_update()
        .filter(
            pk__in=[
                customer_cart.pk,
                guest_cart.pk,
            ],
        )
        .order_by("pk")
    }

    customer_cart = locked_carts.get(
        customer_cart.pk,
    )

    guest_cart = locked_carts.get(
        guest_cart.pk,
    )

    if customer_cart is None:

        raise CartOwnershipError(
            "Customer cart is unavailable."
        )

    if guest_cart is None:
        return result

    if (
        customer_cart.user_id != user.pk
        or guest_cart.user_id is not None
        or guest_cart.guest_token != guest_token
    ):

        raise CartOwnershipError(
            "Invalid cart ownership."
        )

    guest_items = list(
        guest_cart.items.select_related(
            "product",
            "product__category",
            "product__category__parent",
            "variant",
        ),
    )

    for guest_item in guest_items:

        try:

            available = get_available_quantity(
                guest_item.product,
                guest_item.variant,
            )

        except CartError:

            result.skipped_quantity += (
                guest_item.quantity
            )

            continue

        existing = customer_cart.items.filter(
            product_id=guest_item.product_id,
            variant_key=guest_item.variant_key,
        ).first()

        existing_quantity = (
            existing.quantity if existing else 0
        )

        remaining = max(
            0,
            available - existing_quantity,
        )

        merge_quantity = min(
            remaining,
            guest_item.quantity,
        )

        if merge_quantity:

            try:

                add_to_cart(
                    cart=customer_cart,
                    product_id=guest_item.product_id,
                    variant_id=guest_item.variant_id,
                    quantity=merge_quantity,
                )

            except CartError:

                merge_quantity = 0

        result.merged_quantity += merge_quantity

        result.skipped_quantity += (
            guest_item.quantity - merge_quantity
        )

    if (
        customer_cart.applied_coupon_id is None
        and guest_cart.applied_coupon_id is not None
    ):
        customer_cart.applied_coupon = guest_cart.applied_coupon
        customer_cart.save(update_fields=["applied_coupon", "updated_at"])

    if customer_cart.applied_coupon_id is not None:
        from apps.promotions.services import revalidate_cart_coupon

        _, notice = revalidate_cart_coupon(customer_cart, user=user)
        if notice:
            result.coupon_notice = notice

    guest_cart.delete()

    return result


def _revalidate_cart_after_change(cart, target_cart=None):
    if cart.applied_coupon_id is None:
        return
    from apps.promotions.services import revalidate_cart_coupon

    _, notice = revalidate_cart_coupon(cart)
    if notice:
        cart._last_coupon_notice = notice
        if target_cart is not None:
            target_cart._last_coupon_notice = notice