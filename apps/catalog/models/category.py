from django.core.exceptions import ValidationError
from django.db import models

from core.models import TimeStampedModel


class Category(TimeStampedModel):

    name = models.CharField(max_length=150)

    slug = models.SlugField(
        max_length=180,
        unique=True,
    )

    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        related_name="children",
        null=True,
        blank=True,
    )

    description = models.TextField(blank=True)

    image = models.ImageField(
        upload_to="catalog/categories/%Y/%m/",
        blank=True,
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
    )

    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "categories"
        ordering = ["sort_order", "name"]
        verbose_name_plural = "Categories"

    def clean(self):
        super().clean()

        if self.parent_id:
            if self.parent_id == self.pk:
                raise ValidationError({
                    "parent": "A category cannot be its own parent."
                })

            if self.parent.parent_id:
                raise ValidationError({
                    "parent": "Select a main category."
                })

            if self.pk and self.children.exists():
                raise ValidationError({
                    "parent": "A category with children cannot become a subcategory."
                })

    @property
    def is_subcategory(self):
        return self.parent_id is not None

    def __str__(self):
        return self.name