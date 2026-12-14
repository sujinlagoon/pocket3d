from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from core.models import TimeStampedModel

from .constants import (
    AddressType,
    IndianState,
    DEFAULT_COUNTRY,
)

from .validators import (
    validate_indian_mobile,
    validate_indian_pincode,
    validate_non_blank,
)


class CustomerAddress(TimeStampedModel):

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="addresses",
    )

    full_name = models.CharField(
        max_length=150,
        validators=[validate_non_blank],
    )

    phone_number = models.CharField(
        max_length=10,
        validators=[validate_indian_mobile],
    )

    address_line_1 = models.CharField(
        max_length=255,
        validators=[validate_non_blank],
    )

    address_line_2 = models.CharField(
        max_length=255,
        blank=True,
    )

    landmark = models.CharField(
        max_length=150,
        blank=True,
    )

    city = models.CharField(
        max_length=100,
        validators=[validate_non_blank],
    )

    district = models.CharField(
        max_length=100,
        blank=True,
    )

    state = models.CharField(
        max_length=2,
        choices=IndianState.choices,
    )

    postal_code = models.CharField(
        max_length=6,
        validators=[validate_indian_pincode],
    )

    country = models.CharField(
        max_length=2,
        choices=[("IN", "India")],
        default=DEFAULT_COUNTRY,
        editable=False,
    )

    address_type = models.CharField(
        max_length=10,
        choices=AddressType.choices,
        default=AddressType.HOME,
    )

    default_owner = models.PositiveBigIntegerField(
        null=True,
        blank=True,
        unique=True,
        editable=False,
    )

    class Meta:

        db_table = "customer_addresses"

        ordering = [
            "-created_at",
            "-pk",
        ]

        indexes = [
            models.Index(
                fields=["user", "-created_at"],
                name="address_user_created_idx",
            ),
        ]

        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(default_owner__isnull=True)
                    | models.Q(
                        default_owner=models.F("user")
                    )
                ),
                name="address_valid_default_owner",
            ),
        ]

    @property
    def is_default(self):

        return (
            self.default_owner is not None
            and self.default_owner == self.user_id
        )

    def clean(self):

        super().clean()

        if (
            self.default_owner is not None
            and self.default_owner != self.user_id
        ):

            raise ValidationError(
                "Invalid default address owner."
            )

    def __str__(self):

        return (
            f"{self.full_name} - "
            f"{self.city} - "
            f"{self.postal_code}"
        )