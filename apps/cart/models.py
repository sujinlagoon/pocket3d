from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import (
    MinValueValidator,
    MaxValueValidator,
)
from django.db import models
from django.db.models import Q

from core.models import TimeStampedModel

from .constants import MAX_ITEM_QUANTITY


class Cart(TimeStampedModel):

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="shopping_cart",
        null=True,
        blank=True,
    )

    guest_token = models.UUIDField(
        unique=True,
        null=True,
        blank=True,
        editable=False,
    )

    applied_coupon = models.ForeignKey(
        "promotions.Coupon",
        on_delete=models.SET_NULL,
        related_name="carts",
        null=True,
        blank=True,
    )

    class Meta:
        db_table = "carts"

        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(
                        user__isnull=False,
                        guest_token__isnull=True,
                    )
                    |
                    Q(
                        user__isnull=True,
                        guest_token__isnull=False,
                    )
                ),
                name="cart_exactly_one_owner",
            ),
        ]

    def __str__(self):

        if self.user_id:
            return f"Customer cart #{self.pk}"

        return f"Guest cart #{self.pk}"

    @property
    def is_guest(self):
        return self.user_id is None


class CartItem(TimeStampedModel):

    cart = models.ForeignKey(
        Cart,
        on_delete=models.CASCADE,
        related_name="items",
    )

    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.CASCADE,
        related_name="cart_items",
    )

    variant = models.ForeignKey(
        "catalog.ProductVariant",
        on_delete=models.CASCADE,
        related_name="cart_items",
        null=True,
        blank=True,
    )

    variant_key = models.PositiveBigIntegerField(
        default=0,
        editable=False,
    )

    quantity = models.PositiveIntegerField(
        default=1,
        validators=[
            MinValueValidator(1),
            MaxValueValidator(MAX_ITEM_QUANTITY),
        ],
    )

    class Meta:
        db_table = "cart_items"

        ordering = ["created_at", "pk"]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "cart",
                    "product",
                    "variant_key",
                ],
                name="unique_cart_product_variant",
            ),

            models.CheckConstraint(
                condition=Q(
                    quantity__gte=1,
                    quantity__lte=MAX_ITEM_QUANTITY,
                ),
                name="cart_item_valid_quantity",
            ),

            models.CheckConstraint(
                condition=(
                    Q(
                        variant__isnull=True,
                        variant_key=0,
                    )
                    |
                    Q(
                        variant__isnull=False,
                        variant_key=models.F("variant"),
                    )
                ),
                name="cart_item_valid_variant_key",
            ),
        ]

    def __str__(self):
        return f"{self.product.name} x {self.quantity}"

    def clean(self):

        super().clean()

        self.variant_key = self.variant_id or 0

        if self.variant_id and self.product_id:

            if self.variant.product_id != self.product_id:

                raise ValidationError({
                    "variant": (
                        "Variant does not belong "
                        "to this product."
                    ),
                })

    def save(self, *args, **kwargs):

        self.variant_key = self.variant_id or 0

        update_fields = kwargs.get("update_fields")

        if update_fields is not None:

            if (
                "variant" in update_fields
                or "variant_id" in update_fields
            ):

                kwargs["update_fields"] = (
                    set(update_fields) | {"variant_key"}
                )

        super().save(*args, **kwargs)

    @property
    def unit_price(self):

        if self.variant_id:
            return self.variant.effective_price

        return self.product.effective_price

    @property
    def line_total(self):
        return self.unit_price * self.quantity