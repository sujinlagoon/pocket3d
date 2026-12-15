from django.db import models


class GstRegistrationStatus(models.TextChoices):
    UNREGISTERED = "unregistered", "Unregistered / Tax disabled"
    REGULAR = "regular", "Regular GST Registered"
    COMPOSITION = "composition", "Composition Scheme"


class TaxPricingMode(models.TextChoices):
    EXCLUSIVE = "exclusive", "Tax-exclusive (added on top of price)"
    INCLUSIVE = "inclusive", "Tax-inclusive (extracted from price)"


class ShippingTaxMode(models.TextChoices):
    EXEMPT = "exempt", "Shipping not taxed"
    STANDARD_18 = "standard_18", "Tax shipping at 18% GST"
    HIGHEST_ITEM = "highest_item_rate", "Tax shipping at highest item GST rate"


class TaxRoundingMode(models.TextChoices):
    PER_LINE = "per_line", "Round per line item (2 decimal places)"
    COMPONENT = "component", "Round per tax component total"


class CmsPageStatus(models.TextChoices):
    DRAFT = "draft", "Draft (internal review)"
    PUBLISHED = "published", "Published"


class CmsPageType(models.TextChoices):
    STANDARD = "standard", "Informational page"
    FAQ = "faq", "Frequently asked questions"
    LEGAL = "legal", "Legal / policy page"


class ConsentSource(models.TextChoices):
    REGISTRATION = "registration", "Account registration"
    CHECKOUT = "checkout", "Order checkout"


GST_STATE_CODES = {
    "JK": "01",
    "HP": "02",
    "PB": "03",
    "CH": "04",
    "UK": "05",
    "HR": "06",
    "DL": "07",
    "RJ": "08",
    "UP": "09",
    "BR": "10",
    "SK": "11",
    "AR": "12",
    "NL": "13",
    "MN": "14",
    "MZ": "15",
    "TR": "16",
    "ML": "17",
    "AS": "18",
    "WB": "19",
    "JH": "20",
    "OD": "21",
    "CG": "22",
    "MP": "23",
    "GJ": "24",
    "DH": "26",
    "MH": "27",
    "KA": "29",
    "GA": "30",
    "LD": "31",
    "KL": "32",
    "TN": "33",
    "PY": "34",
    "AN": "35",
    "TS": "36",
    "AP": "37",
    "LA": "38",
}

LEGAL_REQUIRED_SLUGS = (
    "terms-and-conditions",
    "privacy-policy",
)

CHECKOUT_LEGAL_SLUGS = (
    "terms-and-conditions",
    "privacy-policy",
    "shipping-policy",
    "return-and-refund-policy",
)
