from django import forms
from django.core.exceptions import ValidationError

import json

from apps.catalog.constants import ProductStatus
from apps.catalog.forms.product_form import StyledModelForm
from apps.catalog.models import Category, Product
from core.banner_layout import sanitize_layout_config
from core.images import validate_uploaded_image

from .constants import (
    ALLOWED_BANNER_IMAGE_FORMATS,
    BannerCtaStyle,
    BannerGradientDirection,
    BannerLocation,
    BannerOverlayMode,
    BannerPresentationMode,
    BannerTextAlignment,
    DiscountType,
    EligibilityScope,
    MAX_BANNER_IMAGE_BYTES,
)
from .models import Coupon, PromotionalBanner
from .validators import (
    normalize_coupon_code,
    validate_coupon_code,
    validate_hex_color,
    validate_safe_destination,
)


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
            "location",
            "presentation_mode",
            "image",
            "mobile_image",
            "alt_text",
            "show_text_content",
            "show_eyebrow",
            "show_heading",
            "show_description",
            "show_cta",
            "make_banner_clickable",
            "eyebrow",
            "heading",
            "description",
            "cta_text",
            "cta_url",
            "cta_style",
            "destination_url",
            "linked_product",
            "linked_category",
            "text_alignment",
            "text_color",
            "overlay_enabled",
            "overlay_mode",
            "overlay_gradient_direction",
            "overlay_color",
            "overlay_opacity",
            "layout_config",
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
            "mobile_image": forms.ClearableFileInput(
                attrs={"accept": "image/jpeg,image/png,image/webp"}
            ),
            "text_color": forms.TextInput(attrs={"type": "color"}),
            "overlay_color": forms.TextInput(attrs={"type": "color"}),
            "overlay_opacity": forms.NumberInput(attrs={"min": 0, "max": 100, "step": 1}),
            "layout_config": forms.HiddenInput(),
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
        self.fields["linked_product"].queryset = (
            Product.objects.filter(status=ProductStatus.ACTIVE).order_by("name")
        )
        self.fields["linked_product"].required = False
        self.fields["linked_product"].empty_label = "None (optional)"
        self.fields["linked_category"].queryset = (
            Category.objects.filter(is_active=True).order_by("name")
        )
        self.fields["linked_category"].required = False
        self.fields["linked_category"].empty_label = "None (optional)"

        for opt_field in (
            "presentation_mode",
            "cta_style",
            "text_alignment",
            "text_color",
            "overlay_mode",
            "overlay_gradient_direction",
            "overlay_color",
            "overlay_opacity",
            "layout_config",
        ):
            self.fields[opt_field].required = False

        self.fields["title"].label = "Banner name"
        self.fields["title"].help_text = "Internal Studio name and accessible title."
        self.fields["image"].label = "Desktop banner image"
        self.fields["image"].help_text = (
            "Recommended for full-width hero: 1920 × 720 px (JPEG, PNG, or WebP, max 5 MB). "
            "Original master is preserved; optimized WebP is served automatically."
        )
        self.fields["mobile_image"].label = "Mobile banner image (optional)"
        self.fields["mobile_image"].help_text = (
            "Recommended for mobile portrait: 1080 × 1200 px. Falls back cleanly to desktop image if omitted."
        )
        self.fields["alt_text"].help_text = "Accessible description of the banner artwork for screen readers."
        self.fields["show_text_content"].label = "Show Text Content"
        self.fields["show_eyebrow"].label = "Show Eyebrow"
        self.fields["show_heading"].label = "Show Heading"
        self.fields["show_description"].label = "Show Description"
        self.fields["show_cta"].label = "Show CTA Button"
        self.fields["make_banner_clickable"].label = "Make Entire Banner Clickable"
        self.fields["overlay_enabled"].label = "Enable Background Overlay"
        self.fields["cta_text"].label = "CTA button label"
        self.fields["cta_url"].label = "CTA destination URL (optional)"
        self.fields["cta_url"].help_text = "Leave blank to reuse the banner destination URL/target below, or set an independent URL for the CTA button."
        self.fields["overlay_opacity"].help_text = "0–100% tint behind text & CTA (0% keeps original brightness untouched)."
        self.fields["destination_url"].label = "Banner destination URL"
        self.fields["destination_url"].help_text = (
            "Internal path (e.g. /shop/) or an https:// URL, or pick a product/category below."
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

    def clean_cta_url(self):
        url = (self.cleaned_data.get("cta_url") or "").strip()
        validate_safe_destination(url)
        return url

    def clean_text_color(self):
        val = (self.cleaned_data.get("text_color") or "").strip().upper()
        if not val:
            return "#FFFFFF"
        validate_hex_color(val)
        return val

    def clean_overlay_color(self):
        val = (self.cleaned_data.get("overlay_color") or "").strip().upper()
        if not val:
            return "#171717"
        validate_hex_color(val)
        return val

    def clean_presentation_mode(self):
        return self.cleaned_data.get("presentation_mode") or BannerPresentationMode.CONTENT_OVERLAY

    def clean_cta_style(self):
        return self.cleaned_data.get("cta_style") or BannerCtaStyle.ACCENT

    def clean_text_alignment(self):
        return self.cleaned_data.get("text_alignment") or BannerTextAlignment.LEFT

    def clean_overlay_mode(self):
        return self.cleaned_data.get("overlay_mode") or BannerOverlayMode.SOLID

    def clean_overlay_gradient_direction(self):
        return self.cleaned_data.get("overlay_gradient_direction") or BannerGradientDirection.TO_RIGHT

    def clean_overlay_opacity(self):
        val = self.cleaned_data.get("overlay_opacity")
        return 0 if val is None else val

    def clean_layout_config(self):
        raw = self.cleaned_data.get("layout_config")
        if isinstance(raw, str):
            raw = raw.strip()
            if not raw:
                return sanitize_layout_config(None, banner=self.instance if self.instance.pk else None)
            try:
                raw = json.loads(raw)
            except (ValueError, TypeError) as exc:
                raise ValidationError("Invalid banner layout data.") from exc
        return sanitize_layout_config(raw, banner=self.instance if self.instance.pk else None)

    def clean_image(self):
        image = self.cleaned_data.get("image")
        return validate_uploaded_image(
            image,
            allowed_formats=ALLOWED_BANNER_IMAGE_FORMATS,
            max_bytes=MAX_BANNER_IMAGE_BYTES,
            label="Desktop banner image",
        )

    def clean_mobile_image(self):
        image = self.cleaned_data.get("mobile_image")
        return validate_uploaded_image(
            image,
            allowed_formats=ALLOWED_BANNER_IMAGE_FORMATS,
            max_bytes=MAX_BANNER_IMAGE_BYTES,
            label="Mobile banner image",
        )

    def clean(self):
        cleaned = super().clean()
        location = cleaned.get("location")
        image = cleaned.get("image")
        starts_at = cleaned.get("starts_at")
        ends_at = cleaned.get("ends_at")
        cta_text = (cleaned.get("cta_text") or "").strip()
        cta_url = (cleaned.get("cta_url") or "").strip()
        destination_url = (cleaned.get("destination_url") or "").strip()
        linked_product = cleaned.get("linked_product")
        linked_category = cleaned.get("linked_category")

        from_editor = str(self.data.get("_hero_editor_submitted") or "") == "1"
        if from_editor:
            show_text = bool(cleaned.get("show_text_content"))
            show_cta = bool(cleaned.get("show_cta"))
            cleaned["presentation_mode"] = (
                BannerPresentationMode.IMAGE_ONLY
                if (not show_text and not show_cta)
                else BannerPresentationMode.CONTENT_OVERLAY
            )
        else:
            mode = cleaned.get("presentation_mode") or BannerPresentationMode.CONTENT_OVERLAY
            if mode == BannerPresentationMode.IMAGE_ONLY:
                if "show_text_content" not in self.data:
                    cleaned["show_text_content"] = False
                if "show_cta" not in self.data:
                    cleaned["show_cta"] = False
                if "make_banner_clickable" not in self.data and (destination_url or linked_product or linked_category):
                    cleaned["make_banner_clickable"] = True
            else:
                for flag in ("show_text_content", "show_eyebrow", "show_heading", "show_description", "show_cta"):
                    if flag not in self.data:
                        cleaned[flag] = True

        if location == BannerLocation.HOMEPAGE_HERO and not image:
            self.add_error(
                "image",
                "Upload a desktop banner image for Homepage full-width hero placement.",
            )
        if linked_product and linked_category:
            self.add_error(
                "linked_category",
                "Select either a linked product or a linked category, not both.",
            )
        if starts_at and ends_at and ends_at <= starts_at:
            self.add_error(
                "ends_at",
                "End date must be later than start date.",
            )
        has_cta_destination = bool(cta_url or destination_url or linked_product or linked_category)
        if cleaned.get("show_cta") and cta_text and not has_cta_destination:
            self.add_error(
                "cta_url",
                "Provide a CTA URL or banner destination when CTA button is enabled.",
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
