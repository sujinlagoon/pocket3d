from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction

from apps.catalog.models import Product
from apps.catalog.constants import ProductStatus

from apps.cart.services import add_to_cart

from .models import WishlistItem

from .selectors import is_wishlist_customer

from .exceptions import (
    WishlistProductUnavailableError,
    WishlistItemNotFoundError,
    WishlistVariantRequiredError,
    WishlistLimitError,
)


User = get_user_model()

MAX_WISHLIST_ITEMS = 200


def validate_customer(user):

    if not is_wishlist_customer(user):

        raise PermissionDenied(
            "A customer account is required."
        )


def lock_customer(user):

    validate_customer(user)

    locked_user = (
        User.objects
        .select_for_update()
        .get(pk=user.pk)
    )

    validate_customer(locked_user)

    return locked_user


def get_available_product(product_id):

    product = (
        Product.objects
        .select_related(
            "category",
            "category__parent",
        )
        .filter(pk=product_id)
        .first()
    )

    if product is None:

        raise WishlistProductUnavailableError(
            "This product is unavailable."
        )

    if product.status != ProductStatus.ACTIVE:

        raise WishlistProductUnavailableError(
            "This product is unavailable."
        )

    if not product.category.is_active:

        raise WishlistProductUnavailableError(
            "This product is unavailable."
        )

    parent = product.category.parent

    if parent and not parent.is_active:

        raise WishlistProductUnavailableError(
            "This product is unavailable."
        )

    return product


@transaction.atomic
def add_to_wishlist(user, product_id):

    user = lock_customer(user)

    product = get_available_product(product_id)

    existing = WishlistItem.objects.filter(
        user=user,
        product=product,
    ).first()

    if existing is not None:

        return existing, False

    if (
        WishlistItem.objects.filter(user=user).count()
        >= MAX_WISHLIST_ITEMS
    ):

        raise WishlistLimitError(
            "Your wishlist is full."
        )

    item = WishlistItem.objects.create(
        user=user,
        product=product,
    )

    return item, True


@transaction.atomic
def remove_from_wishlist(user, product_id):

    user = lock_customer(user)

    deleted, _ = WishlistItem.objects.filter(
        user=user,
        product_id=product_id,
    ).delete()

    return deleted > 0


@transaction.atomic
def move_to_cart(user, cart, product_id):

    user = lock_customer(user)

    if cart is None or cart.user_id != user.pk:

        raise PermissionDenied(
            "Invalid shopping bag."
        )

    item = (
        WishlistItem.objects
        .select_for_update()
        .filter(
            user=user,
            product_id=product_id,
        )
        .first()
    )

    if item is None:

        raise WishlistItemNotFoundError(
            "Wishlist item not found."
        )

    product = get_available_product(product_id)

    if product.variants.exists():

        raise WishlistVariantRequiredError(
            "Please select a product option first."
        )

    cart_item = add_to_cart(
        cart=cart,
        product_id=product.pk,
        variant_id=None,
        quantity=1,
    )

    item.delete()

    return cart_item