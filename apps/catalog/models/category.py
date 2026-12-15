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

    seo_title = models.CharField(max_length=70, blank=True, default="")
    seo_description = models.CharField(max_length=160, blank=True, default="")

    class Meta:
        db_table = "categories"
        ordering = ["sort_order", "name"]
        verbose_name_plural = "Categories"
        indexes = [
            models.Index(
                fields=["is_active", "sort_order"],
                name="category_active_sort_idx",
            ),
        ]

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

    @property
    def effective_seo_title(self):
        return (self.seo_title or "").strip() or self.name

    @property
    def effective_seo_description(self):
        if (self.seo_description or "").strip():
            return self.seo_description.strip()
        if (self.description or "").strip():
            return self.description.strip()[:160]
        return f"Explore {self.name} 3D printed products."

    def __str__(self):
        return self.name