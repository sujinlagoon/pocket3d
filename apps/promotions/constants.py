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
    HOMEPAGE_HERO = "homepage_hero", "Homepage full-width hero"
    ANNOUNCEMENT = "announcement", "Announcement bar"
    HOMEPAGE = "homepage", "Homepage promo"


class BannerPresentationMode(models.TextChoices):
    IMAGE_ONLY = "image_only", "Image Only"
    CONTENT_OVERLAY = "content_overlay", "Image with Content Overlay"


class BannerTextAlignment(models.TextChoices):
    LEFT = "left", "Left"
    CENTER = "center", "Center"
    RIGHT = "right", "Right"


class BannerCtaStyle(models.TextChoices):
    ACCENT = "accent", "Brand Accent"
    DARK = "dark", "Dark Charcoal"
    LIGHT = "light", "Crisp White"
    OUTLINE = "outline", "Light Outline"


class BannerOverlayMode(models.TextChoices):
    SOLID = "solid", "Solid tint"
    GRADIENT = "gradient", "Directional gradient"


class BannerGradientDirection(models.TextChoices):
    TO_RIGHT = "to right", "Left to right"
    TO_LEFT = "to left", "Right to left"
    TO_BOTTOM = "to bottom", "Top to bottom"
    TO_TOP = "to top", "Bottom to top"
    DIAGONAL = "135deg", "Diagonal (top-left to bottom-right)"
