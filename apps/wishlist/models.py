from django.conf import settings
from django.db import models

from core.models import TimeStampedModel


class WishlistItem(TimeStampedModel):

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="wishlist_items",
    )

    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.CASCADE,
        related_name="wishlist_items",
    )

    class Meta:

        db_table = "wishlist_items"

        ordering = ["-created_at", "-pk"]

        constraints = [
            models.UniqueConstraint(
                fields=["user", "product"],
                name="unique_user_wishlist_product",
            ),
        ]

        indexes = [
            models.Index(
                fields=["user", "-created_at"],
                name="wishlist_user_created_idx",
            ),
        ]

    def __str__(self):

        return f"{self.user_id} - {self.product_id}"