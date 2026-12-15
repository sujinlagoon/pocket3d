from decimal import Decimal
from django.db import models


ZERO = Decimal("0.00")
MONEY_PRECISION = Decimal("0.01")
MAX_BANNER_IMAGE_BYTES = 5 * 1024 * 1024
ALLOWED_BANNER_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


class DiscountType(models.TextChoices):
    PERCENTAGE = "percentage", "Percentage"
    FIXED = "fixed", "Fixed amount"


class EligibilityScope(models.TextChoices):
    ALL = "all", "All products"
    PRODUCTS = "products", "Selected products"
    CATEGORIES = "categories", "Selected categories"


class RedemptionStatus(models.TextChoices):
    RESERVED = "reserved", "Reserved"
    REDEEMED = "redeemed", "Redeemed"
    RELEASED = "released", "Released"


class BannerLocation(models.TextChoices):
    ANNOUNCEMENT = "announcement", "Announcement bar"
    HOMEPAGE = "homepage", "Homepage promo"
