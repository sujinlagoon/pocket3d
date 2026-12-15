from django import forms
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile

from apps.catalog.forms.product_form import StyledModelForm
from apps.catalog.models import Category, Product

from .constants import (
    ALLOWED_BANNER_IMAGE_FORMATS,
    DiscountType,
    EligibilityScope,
    MAX_BANNER_IMAGE_BYTES,
)
from .models import Coupon, PromotionalBanner
from .validators import normalize_coupon_code, validate_coupon_code, validate_safe_destination


class CouponForm(StyledModelForm):
    class Meta:
        model = Coupon
        fields = [
            "code",
            "name",
            "description",
            "discount_type",
            "discount_value",
            "minimum_purchase_amount",
            "maximum_discount_amount",
            "starts_at",
            "expires_at",
            "global_usage_limit",
            "per_customer_usage_limit",
            "first_order_only",
            "eligibility_scope",
            "eligible_products",
            "eligible_categories",
            "is_active",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "starts_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "expires_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "eligible_products": forms.SelectMultiple(attrs={"size": 6}),
            "eligible_categories": forms.SelectMultiple(attrs={"size": 6}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for dt_field in ("starts_at", "expires_at"):
            self.fields[dt_field].input_formats = [
                "%Y-%m-%dT%H:%M",
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M",
                "%Y-%m-%d",
            ]
        self.fields["eligible_products"].queryset = (
            Product.objects.select_related("category").order_by("name")
        )
        self.fields["eligible_categories"].queryset = (
            Category.objects.select_related("parent").order_by("name")
        )
        self.fields["code"].help_text = "2–40 characters (letters, numbers, -, _). Automatically uppercased."
        self.fields["maximum_discount_amount"].help_text = "Optional cap for discounts (recommended for percentage coupons)."

    def clean_code(self):
        code = normalize_coupon_code(self.cleaned_data.get("code"))
        validate_coupon_code(code)
        qs = Coupon.objects.filter(code__iexact=code)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError("A coupon with this code already exists.")
        return code

    def clean_name(self):
        name = (self.cleaned_data.get("name") or "").strip()
        if not name:
            raise ValidationError("Coupon name is required.")
        return name

    def clean(self):
        cleaned = super().clean()
        discount_type = cleaned.get("discount_type")
        discount_value = cleaned.get("discount_value")
        starts_at = cleaned.get("starts_at")
        expires_at = cleaned.get("expires_at")
        scope = cleaned.get("eligibility_scope")
        products = cleaned.get("eligible_products")
        categories = cleaned.get("eligible_categories")

        if (
            discount_type == DiscountType.PERCENTAGE
            and discount_value is not None
            and discount_value > 100
        ):
            self.add_error(
                "discount_value",
                "Percentage discount cannot exceed 100%.",
            )

        if starts_at and expires_at and expires_at <= starts_at:
            self.add_error(
                "expires_at",
                "Expiry date must be later than start date.",
            )

        if scope == EligibilityScope.PRODUCTS and not products:
            self.add_error(
                "eligible_products",
                "Select at least one eligible product.",
            )

        if scope == EligibilityScope.CATEGORIES and not categories:
            self.add_error(
                "eligible_categories",
                "Select at least one eligible category.",
            )

        return cleaned


class PromotionalBannerForm(StyledModelForm):
    class Meta:
        model = PromotionalBanner
        fields = [
            "title",
            "description",
            "image",
            "cta_text",
            "destination_url",
            "location",
            "starts_at",
            "ends_at",
            "display_priority",
            "is_active",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "image": forms.ClearableFileInput(
                attrs={"accept": "image/jpeg,image/png,image/webp"}
            ),
            "starts_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "ends_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for dt_field in ("starts_at", "ends_at"):
            self.fields[dt_field].input_formats = [
                "%Y-%m-%dT%H:%M",
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M",
                "%Y-%m-%d",
            ]
        self.fields["destination_url"].help_text = (
            "Internal path (e.g. /shop/) or an https:// URL."
        )

    def clean_title(self):
        title = (self.cleaned_data.get("title") or "").strip()
        if not title:
            raise ValidationError("Banner title is required.")
        return title

    def clean_destination_url(self):
        url = (self.cleaned_data.get("destination_url") or "").strip()
        validate_safe_destination(url)
        return url

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if not image or not isinstance(image, UploadedFile):
            return image
        if image.size > MAX_BANNER_IMAGE_BYTES:
            raise ValidationError("Banner image must be 5 MB or smaller.")
        img_obj = getattr(image, "image", None)
        if img_obj is None or img_obj.format not in ALLOWED_BANNER_IMAGE_FORMATS:
            raise ValidationError("Only JPEG, PNG, and WebP images are supported.")
        return image

    def clean(self):
        cleaned = super().clean()
        starts_at = cleaned.get("starts_at")
        ends_at = cleaned.get("ends_at")
        cta_text = (cleaned.get("cta_text") or "").strip()
        destination_url = (cleaned.get("destination_url") or "").strip()

        if starts_at and ends_at and ends_at <= starts_at:
            self.add_error(
                "ends_at",
                "End date must be later than start date.",
            )
        if cta_text and not destination_url:
            self.add_error(
                "destination_url",
                "Provide a destination URL when call-to-action text is set.",
            )
        return cleaned


class ApplyCouponForm(forms.Form):
    code = forms.CharField(
        max_length=40,
        required=True,
        strip=True,
        error_messages={"required": "Enter a coupon code."},
    )

    def clean_code(self):
        return normalize_coupon_code(self.cleaned_data["code"])
