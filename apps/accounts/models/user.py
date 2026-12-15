from django.contrib.auth.models import AbstractUser
from django.db import models

from core.models import TimeStampedModel

from ..constants import UserRole
from ..managers import UserManager


class User(AbstractUser, TimeStampedModel):
    username = None

    email = models.EmailField(
        unique=True
    )

    phone_number = models.CharField(
        max_length=20,
        blank=True,
    )

    role = models.CharField(
        max_length=20,
        choices=UserRole.choices,
        default=UserRole.CUSTOMER,
        db_index=True,
    )

    profile_image = models.ImageField(
        upload_to="users/profiles/",
        blank=True,
    )

    is_email_verified = models.BooleanField(
        default=False
    )

    is_phone_verified = models.BooleanField(
        default=False
    )

    email_marketing_consent = models.BooleanField(
        default=False
    )

    USERNAME_FIELD = "email"

    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        db_table = "users"
        ordering = ["-created_at"]
        permissions = [
            ("view_customer_account", "Can view customer accounts"),
            ("manage_customer_account", "Can activate or deactivate customer accounts"),
            ("view_staff_account", "Can view staff accounts"),
            ("manage_staff_account", "Can create and manage staff accounts and permissions"),
        ]

    def __str__(self):
        return self.email