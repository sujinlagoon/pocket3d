from uuid import uuid4

from django.db import transaction
from django.db.models import Max
from django.utils.text import slugify

from apps.catalog.constants import ProductStatus
from apps.catalog.models import Product, ProductImage


def generate_product_slug(name):

    base_slug = slugify(name)[:200] or "product"
    slug = base_slug

    while Product.objects.filter(slug=slug).exists():
        slug = f"{base_slug}-{uuid4().hex[:8]}"

    return slug


@transaction.atomic
def save_product(form):

    product = form.save(commit=False)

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
        transaction.on_commit(
            lambda: storage.delete(filename),
            robust=True,
        )


@transaction.atomic
def save_product_variant(form, product):

    variant = form.save(commit=False)
    variant.product = product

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