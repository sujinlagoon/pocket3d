import re
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator


COUPON_CODE_RE = re.compile(r"^[A-Z0-9_-]{2,40}$")
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def normalize_coupon_code(code):
    return (code or "").strip().upper()


def validate_coupon_code(value):
    code = normalize_coupon_code(value)
    if not COUPON_CODE_RE.fullmatch(code):
        raise ValidationError(
            "Coupon code must be 2–40 characters using letters, numbers, hyphens, or underscores."
        )


def validate_safe_destination(value):
    url = (value or "").strip()
    if not url:
        return
    if any(ch in url for ch in ("\r", "\n", "\x00", "\\")):
        raise ValidationError("Destination URL contains invalid characters.")
    if url.startswith("/"):
        if url.startswith("//") or url.startswith("/\\"):
            raise ValidationError("Internal paths must start with a single slash.")
        return
    validator = URLValidator(schemes=["https"])
    try:
        validator(url)
    except ValidationError as exc:
        raise ValidationError(
            "Enter an internal path (starting with /) or a valid HTTPS URL."
        ) from exc


def validate_hex_color(value):
    val = (value or "").strip()
    if not val:
        return
    if not HEX_COLOR_RE.fullmatch(val):
        raise ValidationError("Enter a valid 6-digit hex color such as #FFFFFF or #171717.")
