from uuid import uuid4

from django.db import transaction
from django.utils.text import slugify

from apps.catalog.models import Category
from core.images import optimize_field_for_context, schedule_media_cleanup


def generate_category_slug(name):

    base_slug = slugify(name)[:160] or "category"
    slug = base_slug

    while Category.objects.filter(slug=slug).exists():
        slug = f"{base_slug}-{uuid4().hex[:8]}"

    return slug


@transaction.atomic
def save_category(form):

    previous_name = ""
    previous_storage = None
    if form.instance and form.instance.pk:
        prev = Category.objects.filter(pk=form.instance.pk).first()
        if prev and prev.image:
            previous_name = prev.image.name
            previous_storage = prev.image.storage

    category = form.save(commit=False)

    if not category.slug:
        category.slug = generate_category_slug(
            category.name
        )

    category.full_clean()
    category.save()

    new_name = category.image.name if category.image else ""
    if previous_name and previous_name != new_name:
        schedule_media_cleanup(previous_name, storage=previous_storage, delete_master=True)
    if category.image:
        transaction.on_commit(
            lambda f=category.image: optimize_field_for_context(f, "category"),
            robust=True,
        )

    return category


@transaction.atomic
def delete_category(category):

    filename = category.image.name if category.image else ""
    storage = category.image.storage if category.image else None
    category.delete()
    if filename:
        schedule_media_cleanup(filename, storage=storage, delete_master=True)