import re

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator


validate_indian_mobile = RegexValidator(
    regex=r"\A[6-9][0-9]{9}\Z",
    message="Enter a valid 10-digit Indian mobile number.",
    code="invalid_mobile",
)


validate_indian_pincode = RegexValidator(
    regex=r"\A[1-9][0-9]{5}\Z",
    message="Enter a valid 6-digit Indian PIN code.",
    code="invalid_pincode",
)


def normalize_mobile(value):

    value = re.sub(
        r"[\s()-]",
        "",
        str(value or ""),
    )

    if value.startswith("+91"):
        value = value[3:]

    elif len(value) == 12 and value.startswith("91"):
        value = value[2:]

    elif len(value) == 11 and value.startswith("0"):
        value = value[1:]

    validate_indian_mobile(value)

    return value


def validate_non_blank(value):

    if not str(value or "").strip():

        raise ValidationError(
            "This field cannot be empty."
        )