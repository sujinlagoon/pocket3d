from django.db import models

from core.models import TimeStampedModel


class ProductImage(TimeStampedModel):

    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.CASCADE,
        related_name="images",
    )

    image = models.ImageField(
        upload_to="catalog/products/%Y/%m/",
    )

    alt_text = models.CharField(
        max_length=200,
        blank=True,
    )

    sort_order = models.PositiveIntegerField(
        default=0,
    )

    class Meta:
        db_table = "product_images"
        ordering = ["sort_order", "pk"]

    def __str__(self):
        return f"{self.product.name} - Image {self.pk}"