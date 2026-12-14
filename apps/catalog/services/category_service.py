from uuid import uuid4

from django.db import transaction
from django.utils.text import slugify

from apps.catalog.models import Category


def generate_category_slug(name):

    base_slug = slugify(name)[:160] or "category"
    slug = base_slug

    while Category.objects.filter(slug=slug).exists():
        slug = f"{base_slug}-{uuid4().hex[:8]}"

    return slug


@transaction.atomic
def save_category(form):

    category = form.save(commit=False)

    if not category.slug:
        category.slug = generate_category_slug(
            category.name
        )

    category.full_clean()
    category.save()

    return category


@transaction.atomic
def delete_category(category):

    category.delete()