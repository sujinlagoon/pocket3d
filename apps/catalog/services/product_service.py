from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils.text import slugify

from apps.catalog.constants import ProductStatus
from apps.catalog.models import Product, ProductImage, ProductVariant
from core.images import optimize_field_for_context, schedule_media_cleanup


def generate_product_slug(name):

    base_slug = slugify(name)[:200] or "product"
    slug = base_slug

    while Product.objects.filter(slug=slug).exists():
        slug = f"{base_slug}-{uuid4().hex[:8]}"

    return slug


@transaction.atomic
def save_product(form):

    product = form.save(commit=False)

    if product.pk:
        locked = Product.objects.select_for_update().get(pk=product.pk)
        if "stock_quantity" not in form.changed_data or locked.variants.exists():
            product.stock_quantity = locked.stock_quantity
        else:
            expected = form.cleaned_data.get("expected_stock_quantity")
            if expected is None:
                expected = form.initial.get("stock_quantity")
            if expected is not None and locked.stock_quantity != expected:
                raise ValidationError({
                    "stock_quantity": (
                        f"Stock changed concurrently (database has {locked.stock_quantity}, "
                        f"form loaded {expected}). Refresh and review current inventory before saving."
                    )
                })

    if not product.slug:
        product.slug = generate_product_slug(
            product.name
        )

    product.full_clean()
    product.save()

    return product


@transaction.atomic
def archive_product(product):

    product.status = ProductStatus.ARCHIVED

    product.save(
        update_fields=["status", "updated_at"]
    )

    return product


@transaction.atomic
def delete_product(product):
    """Permanently delete a product when no protected records (e.g. orders) reference it."""

    locked = Product.objects.select_for_update().get(pk=product.pk)

    media_to_cleanup = [
        (img.image.name, img.image.storage)
        for img in locked.images.all()
        if img.image
    ]

    if hasattr(locked, "reviews"):
        for review in locked.reviews.prefetch_related("images"):
            for review_image in review.images.all():
                if review_image.image:
                    media_to_cleanup.append(
                        (review_image.image.name, review_image.image.storage)
                    )

    locked.delete()

    for filename, storage in media_to_cleanup:
        schedule_media_cleanup(filename, storage=storage, delete_master=True)


@transaction.atomic
def upload_product_images(product, images):

    product = (
        Product.objects
        .select_for_update()
        .get(pk=product.pk)
    )

    last_order = product.images.aggregate(
        last=Max("sort_order")
    )["last"]

    start_order = (
        last_order + 1
        if last_order is not None
        else 0
    )

    created = []
    stored_files = []

    try:
        for index, image in enumerate(images):

            instance = ProductImage(
                product=product,
                alt_text=product.name,
                sort_order=start_order + index,
            )

            instance.image.save(
                image.name,
                image,
                save=False,
            )

            stored_files.append(
                (
                    instance.image.storage,
                    instance.image.name,
                )
            )

            instance.save()
            created.append(instance)
            rel_name = instance.image.name
            transaction.on_commit(
                lambda f=instance.image: optimize_field_for_context(f, "product"),
                robust=True,
            )

    except Exception:
        for storage, name in stored_files:
            storage.delete(name)

        raise

    return created


@transaction.atomic
def delete_product_image(image):

    storage = image.image.storage
    filename = image.image.name

    image.delete()

    if filename:
        schedule_media_cleanup(filename, storage=storage, delete_master=True)


@transaction.atomic
def save_product_variant(form, product):

    variant = form.save(commit=False)
    variant.product = product

    if variant.pk:
        locked = ProductVariant.objects.select_for_update().get(pk=variant.pk)
        if "stock_quantity" not in form.changed_data:
            variant.stock_quantity = locked.stock_quantity
        else:
            expected = form.cleaned_data.get("expected_stock_quantity")
            if expected is None:
                expected = form.initial.get("stock_quantity")
            if expected is not None and locked.stock_quantity != expected:
                raise ValidationError({
                    "stock_quantity": (
                        f"Variant stock changed concurrently (database has {locked.stock_quantity}, "
                        f"form loaded {expected}). Refresh and review current inventory before saving."
                    )
                })

    variant.full_clean()
    variant.save()

    return variant


@transaction.atomic
def save_print_specification(form, product):

    specification = form.save(commit=False)
    specification.product = product

    specification.full_clean()
    specification.save()

    return specification