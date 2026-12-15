from PIL import Image
from django import forms
from django.core.exceptions import ValidationError

from .models import BusinessSettings, CmsPage


class StyledModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if not isinstance(field.widget, (forms.CheckboxInput, forms.ClearableFileInput)):
                field.widget.attrs["class"] = "form-control"


def _validate_brand_image(file_obj, *, allowed_formats, max_bytes=2 * 1024 * 1024, label="Image"):
    if not file_obj or isinstance(file_obj, bool):
        return file_obj
    if getattr(file_obj, "size", 0) > max_bytes:
        raise ValidationError(f"{label} must be under 2 MB.")
    img = getattr(file_obj, "image", None)
    fmt = getattr(img, "format", None) if img is not None else None
    if not fmt:
        try:
            pos = file_obj.tell()
            with Image.open(file_obj) as opened:
                fmt = opened.format
            file_obj.seek(pos)
        except Exception as exc:
            raise ValidationError(f"Upload a valid image for {label.lower()}.") from exc
    if fmt not in allowed_formats:
        raise ValidationError(
            f"{label} format {fmt or 'unknown'} is not supported. Allowed: {', '.join(sorted(allowed_formats))}."
        )
    return file_obj


class BusinessSettingsForm(StyledModelForm):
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
            "logo": "PNG, JPEG, or WebP up to 2 MB.",
            "favicon": "PNG, ICO, or WebP up to 2 MB.",
            "require_legal_consent": "Require customer acknowledgement of published Terms & Privacy Policy at registration and checkout.",
        }

    def clean_logo(self):
        return _validate_brand_image(
            self.cleaned_data.get("logo"),
            allowed_formats={"PNG", "JPEG", "WEBP"},
            label="Logo",
        )

    def clean_favicon(self):
        return _validate_brand_image(
            self.cleaned_data.get("favicon"),
            allowed_formats={"PNG", "ICO", "WEBP"},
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
