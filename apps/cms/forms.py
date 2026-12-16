from django import forms
from django.core.exceptions import ValidationError

from core.images import (
    ALLOWED_FORMATS_BRANDING,
    ALLOWED_FORMATS_FAVICON,
    BRANDING_MAX_IMAGE_BYTES,
    is_svg_upload,
    validate_uploaded_image,
)

from .models import BusinessSettings, CmsPage


class BrandingImageField(forms.ImageField):
    """ImageField permitting safe sanitized SVGs alongside raster images."""

    default_validators = []

    def to_python(self, data):
        if data and is_svg_upload(data):
            return data
        return super().to_python(data)


class StyledModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if not isinstance(field.widget, (forms.CheckboxInput, forms.ClearableFileInput)):
                field.widget.attrs["class"] = "form-control"


def _validate_brand_image(file_obj, *, allowed_formats, max_bytes=BRANDING_MAX_IMAGE_BYTES, label="Image"):
    return validate_uploaded_image(
        file_obj,
        allowed_formats=allowed_formats,
        max_bytes=max_bytes,
        label=label,
        allow_svg="SVG" in allowed_formats,
    )


class BusinessSettingsForm(StyledModelForm):
    logo = BrandingImageField(required=False)
    favicon = BrandingImageField(required=False)

    class Meta:
        model = BusinessSettings
        fields = [
            "store_name",
            "tagline",
            "support_email",
            "support_phone",
            "contact_note",
            "business_address_line_1",
            "business_address_line_2",
            "business_city",
            "business_state",
            "business_postal_code",
            "logo",
            "favicon",
            "instagram_url",
            "facebook_url",
            "youtube_url",
            "x_url",
            "currency",
            "standard_shipping",
            "free_shipping_threshold",
            "allow_guest_cart",
            "require_legal_consent",
        ]
        widgets = {
            "standard_shipping": forms.NumberInput(attrs={"step": "0.01", "min": "0", "placeholder": "49.00 (system default)"}),
            "free_shipping_threshold": forms.NumberInput(attrs={"step": "0.01", "min": "0", "placeholder": "999.00 (system default)"}),
        }
        help_texts = {
            "standard_shipping": "Leave blank to use system fallback (₹49.00).",
            "free_shipping_threshold": "Leave blank to use system fallback (₹999.00).",
            "logo": "SVG, PNG, JPEG, or WebP up to 2 MB.",
            "favicon": "SVG, PNG, ICO, or WebP up to 2 MB.",
            "require_legal_consent": "Require customer acknowledgement of published Terms & Privacy Policy at registration and checkout.",
        }

    def clean_logo(self):
        return _validate_brand_image(
            self.cleaned_data.get("logo"),
            allowed_formats=ALLOWED_FORMATS_BRANDING,
            label="Logo",
        )

    def clean_favicon(self):
        return _validate_brand_image(
            self.cleaned_data.get("favicon"),
            allowed_formats=ALLOWED_FORMATS_FAVICON,
            label="Favicon",
        )


class TaxSettingsForm(StyledModelForm):
    class Meta:
        model = BusinessSettings
        fields = [
            "gst_registration_status",
            "legal_name",
            "gstin",
            "business_address_line_1",
            "business_address_line_2",
            "business_city",
            "business_state",
            "business_postal_code",
            "tax_pricing_mode",
            "tax_shipping_mode",
            "tax_rounding_mode",
            "invoice_prefix",
            "credit_note_prefix",
            "tax_rules_confirmed",
            "tax_enabled",
            "credit_note_enabled",
        ]
        help_texts = {
            "gstin": "15-character Indian GSTIN. Leave blank if unregistered or awaiting confirmation.",
            "tax_rules_confirmed": "Check only after business & CA confirmation of pricing mode, shipping taxability, rounding, and interstate IGST treatment.",
            "tax_enabled": "Keep disabled until valid GST registration details and tax treatment rules are confirmed.",
            "credit_note_enabled": "Issue GST credit notes for verified full refunds on tax-invoiced orders (requires GST enabled).",
        }

    def clean_gstin(self):
        return (self.cleaned_data.get("gstin") or "").strip().upper()


class BrandingLogoForm(StyledModelForm):
    logo = BrandingImageField(required=False)
    mobile_logo = BrandingImageField(required=False)
    footer_logo = BrandingImageField(required=False)
    favicon = BrandingImageField(required=False)

    class Meta:
        model = BusinessSettings
        fields = [
            "logo",
            "mobile_logo",
            "footer_logo",
            "favicon",
            "logo_alt_text",
            "logo_desktop_height",
            "logo_mobile_height",
            "logo_footer_height",
            "show_brand_text_with_logo",
        ]
        widgets = {
            "logo_desktop_height": forms.NumberInput(attrs={"min": 20, "max": 96}),
            "logo_mobile_height": forms.NumberInput(attrs={"min": 18, "max": 64}),
            "logo_footer_height": forms.NumberInput(attrs={"min": 20, "max": 96}),
        }
        labels = {
            "logo": "Primary storefront logo",
            "mobile_logo": "Mobile logo (optional)",
            "footer_logo": "Footer logo (optional)",
            "favicon": "Browser favicon",
            "logo_alt_text": "Logo alternative text",
            "logo_desktop_height": "Desktop logo height (px)",
            "logo_mobile_height": "Mobile logo height (px)",
            "logo_footer_height": "Footer logo height (px)",
            "show_brand_text_with_logo": "Show brand-name text beside uploaded logo",
        }
        help_texts = {
            "logo": "SVG, PNG, JPEG, or WebP up to 2 MB. Preserves original proportions with object-fit: contain.",
            "mobile_logo": "Optional compact logo for mobile headers. Falls back to primary logo if omitted.",
            "footer_logo": "Optional footer logo (e.g. light wordmark on dark footer). Falls back to primary logo if omitted.",
            "favicon": "SVG, PNG, ICO, or WebP up to 2 MB.",
            "logo_alt_text": "Accessible alt text (defaults to Store Name when blank).",
            "logo_desktop_height": "Recommended 28–44 px so header height stays balanced.",
            "logo_mobile_height": "Recommended 24–36 px.",
            "logo_footer_height": "Recommended 28–48 px.",
            "show_brand_text_with_logo": "Keep unchecked when your uploaded logo already includes the Pocket3D wordmark.",
        }

    def clean_logo(self):
        return _validate_brand_image(
            self.cleaned_data.get("logo"),
            allowed_formats=ALLOWED_FORMATS_BRANDING,
            label="Primary logo",
        )

    def clean_mobile_logo(self):
        return _validate_brand_image(
            self.cleaned_data.get("mobile_logo"),
            allowed_formats=ALLOWED_FORMATS_BRANDING,
            label="Mobile logo",
        )

    def clean_footer_logo(self):
        return _validate_brand_image(
            self.cleaned_data.get("footer_logo"),
            allowed_formats=ALLOWED_FORMATS_BRANDING,
            label="Footer logo",
        )

    def clean_favicon(self):
        return _validate_brand_image(
            self.cleaned_data.get("favicon"),
            allowed_formats=ALLOWED_FORMATS_FAVICON,
            label="Favicon",
        )


class CmsPageForm(StyledModelForm):
    class Meta:
        model = CmsPage
        fields = [
            "title",
            "slug",
            "page_type",
            "status",
            "summary",
            "content",
            "seo_title",
            "seo_description",
            "is_legal_required",
            "requires_business_review",
            "show_in_header",
            "show_in_footer",
            "display_order",
        ]
        widgets = {
            "content": forms.Textarea(attrs={"rows": 14}),
        }
        help_texts = {
            "slug": "URL identifier, e.g. about-us, privacy-policy, terms-and-conditions.",
            "content": "Safe HTML tags allowed (<p>, <h2>, <h3>, <ul>, <li>, <strong>, <em>, <a href=...>). Scripts and unsafe attributes are automatically removed.",
            "requires_business_review": "Mark drafts that need business or legal review before publishing.",
            "seo_title": "Optional search engine title (max 70 chars). Uses page title if blank.",
            "seo_description": "Optional meta description (max 160 chars). Uses summary if blank.",
        }

    def clean_slug(self):
        return (self.cleaned_data.get("slug") or "").strip().lower()
