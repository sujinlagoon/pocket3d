from apps.storefront.selectors import get_public_products

from .models import WishlistItem


def is_wishlist_customer(user):

    return (
        user.is_authenticated
        and user.is_active
        and not user.is_staff
        and not user.is_superuser
        and user.role == "customer"
    )


def get_wishlist_items(user):

    if not is_wishlist_customer(user):

        return WishlistItem.objects.none()

    return (
        WishlistItem.objects
        .filter(user=user)
        .select_related(
            "product",
            "product__category",
            "product__category__parent",
        )
        .prefetch_related("product__images")
        .order_by("-created_at", "-pk")
    )


def get_wishlist_product_ids(user):

    if not is_wishlist_customer(user):

        return set()

    return set(
        WishlistItem.objects
        .filter(user=user)
        .values_list("product_id", flat=True)
    )


def get_wishlist_count(user):

    if not is_wishlist_customer(user):

        return 0

    return WishlistItem.objects.filter(
        user=user
    ).count()


def get_wishlist_page_items(user):

    if not is_wishlist_customer(user):

        return []

    items = list(
        WishlistItem.objects
        .filter(user=user)
        .select_related("product", "product__category")
        .order_by("-created_at", "-pk")
    )

    product_ids = [
        item.product_id
        for item in items
    ]

    if not product_ids:

        return items

    public_products = {
        product.pk: product
        for product in get_public_products().filter(
            pk__in=product_ids
        )
    }

    for item in items:

        product = public_products.get(
            item.product_id
        )

        item.is_public = product is not None

        item.requires_variant = (
            bool(getattr(product, "pricing_has_variants", False))
            if product is not None
            else False
        )

        item.has_active_variants = False

        item.can_move_to_cart = False

        if product is not None:

            item.product = product

            item.has_active_variants = bool(
                product.public_variants
            )

            item.can_move_to_cart = (
                not item.requires_variant
                and product.is_in_stock
            )

    return items