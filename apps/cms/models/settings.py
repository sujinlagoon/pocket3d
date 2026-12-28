import re
from decimal import Decimal
from urllib.parse import urlparse

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models

from apps.addresses.constants import IndianState
from core.models import TimeStampedModel

from ..constants import (
    GST_STATE_CODES,
    GstRegistrationStatus,
    ShippingTaxMode,
    TaxPricingMode,
    TaxRoundingMode,
)

GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")
POSTAL_CODE_RE = re.compile(r"^[1-9][0-9]{5}$")


class BusinessSettings(TimeStampedModel):
    # Store & contact
    store_name = models.CharField(max_length=120, default="Pocket3D")
    legal_name = models.CharField(max_length=200, blank=True, default="")
    tagline = models.CharField(
        max_length=200,
        blank=True,
        default="Thoughtfully designed. Beautifully 3D printed.",
    )
    support_email = models.EmailField(blank=True, default="")
    support_phone = models.CharField(max_length=30, blank=True, default="")
    contact_note = models.CharField(max_length=255, blank=True, default="")
    whatsapp_number = models.CharField(
        max_length=16, blank=True, default="",
        validators=[RegexValidator(r"^\+[1-9][0-9]{6,14}$", "Use an international number with country code.")],
    )
    business_hours = models.CharField(max_length=160, blank=True, default="")
    grievance_name = models.CharField(max_length=120, blank=True, default="")
    grievance_designation = models.CharField(max_length=120, blank=True, default="")
    grievance_email = models.EmailField(blank=True, default="")
    grievance_phone = models.CharField(max_length=30, blank=True, default="")

    business_address_line_1 = models.CharField(max_length=255, blank=True, default="")
    business_address_line_2 = models.CharField(max_length=255, blank=True, default="")
    business_city = models.CharField(max_length=100, blank=True, default="")
    business_state = models.CharField(
        max_length=2,
        choices=IndianState.choices,
        blank=True,
        default="",
    )
    business_postal_code = models.CharField(max_length=10, blank=True, default="")
    business_country = models.CharField(max_length=2, default="IN")

    # Branding assets
    logo = models.ImageField(upload_to="site/branding/", null=True, blank=True)
    mobile_logo = models.ImageField(upload_to="site/branding/", null=True, blank=True)
    footer_logo = models.ImageField(upload_to="site/branding/", null=True, blank=True)
    favicon = models.ImageField(upload_to="site/branding/", null=True, blank=True)
    logo_alt_text = models.CharField(max_length=160, blank=True, default="")
    logo_desktop_height = models.PositiveSmallIntegerField(
        default=34,
        validators=[MinValueValidator(20), MaxValueValidator(96)],
    )
    logo_mobile_height = models.PositiveSmallIntegerField(
        default=28,
        validators=[MinValueValidator(18), MaxValueValidator(64)],
    )
    logo_footer_height = models.PositiveSmallIntegerField(
        default=36,
        validators=[MinValueValidator(20), MaxValueValidator(96)],
    )
    show_brand_text_with_logo = models.BooleanField(default=False)

    # Social URLs (HTTPS)
    instagram_url = models.URLField(max_length=300, blank=True, default="")
    facebook_url = models.URLField(max_length=300, blank=True, default="")
    youtube_url = models.URLField(max_length=300, blank=True, default="")
    x_url = models.URLField(max_length=300, blank=True, default="")

    # Checkout & shipping
    currency = models.CharField(
        max_length=3,
        choices=[("INR", "INR (₹)")],
        default="INR",
    )
    standard_shipping = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    free_shipping_threshold = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    allow_guest_cart = models.BooleanField(default=True)
    require_legal_consent = models.BooleanField(default=True)

    # GST and tax configuration (disabled until valid details & tax rules are confirmed)
    gst_registration_status = models.CharField(
        max_length=20,
        choices=GstRegistrationStatus.choices,
        default=GstRegistrationStatus.UNREGISTERED,
    )
    gstin = models.CharField(max_length=15, blank=True, default="")
    tax_rules_confirmed = models.BooleanField(default=False)
    tax_enabled = models.BooleanField(default=False)
    tax_pricing_mode = models.CharField(
        max_length=20,
        choices=TaxPricingMode.choices,
        default=TaxPricingMode.EXCLUSIVE,
    )
    tax_shipping_mode = models.CharField(
        max_length=20,
        choices=ShippingTaxMode.choices,
        default=ShippingTaxMode.EXEMPT,
    )
    tax_rounding_mode = models.CharField(
        max_length=20,
        choices=TaxRoundingMode.choices,
        default=TaxRoundingMode.PER_LINE,
    )
    invoice_prefix = models.CharField(max_length=16, default="INV")
    credit_note_enabled = models.BooleanField(default=False)
    credit_note_prefix = models.CharField(max_length=16, default="CN")

    class Meta:
        db_table = "cms_business_settings"
        verbose_name = "Business settings"
        verbose_name_plural = "Business settings"

    def clean(self):
        super().clean()
        errors = {}

        if not self.store_name or not self.store_name.strip():
            errors["store_name"] = "Store name is required."
        else:
            self.store_name = self.store_name.strip()

        for social_field in ("instagram_url", "facebook_url", "youtube_url", "x_url"):
            val = (getattr(self, social_field) or "").strip()
            if val:
                parsed = urlparse(val)
                if parsed.scheme != "https" or not parsed.netloc:
                    errors[social_field] = "Social URLs must use HTTPS."
            setattr(self, social_field, val)

        if self.business_postal_code:
            code = self.business_postal_code.strip()
            if not POSTAL_CODE_RE.fullmatch(code):
                errors["business_postal_code"] = "Enter a valid 6-digit Indian PIN code."
            self.business_postal_code = code

        self.gstin = (self.gstin or "").strip().upper()
        if self.gstin:
            if not GSTIN_RE.fullmatch(self.gstin):
                errors["gstin"] = "Enter a valid 15-character GSTIN."
            elif self.business_state:
                expected_code = GST_STATE_CODES.get(self.business_state)
                if expected_code and self.gstin[:2] != expected_code:
                    errors["gstin"] = (
                        f"GSTIN state prefix {self.gstin[:2]} does not match "
                        f"selected state ({expected_code})."
                    )

        if self.invoice_prefix:
            self.invoice_prefix = re.sub(r"[^A-Za-z0-9-]", "", self.invoice_prefix.strip().upper()) or "INV"
        else:
            self.invoice_prefix = "INV"

        if self.credit_note_prefix:
            self.credit_note_prefix = re.sub(r"[^A-Za-z0-9-]", "", self.credit_note_prefix.strip().upper()) or "CN"
        else:
            self.credit_note_prefix = "CN"

        if self.tax_enabled:
            if not self.tax_rules_confirmed:
                errors["tax_rules_confirmed"] = (
                    "Confirm business GST tax treatment rules before enabling tax."
                )
            if self.gst_registration_status != GstRegistrationStatus.REGULAR:
                errors["gst_registration_status"] = (
                    "Regular GST registration status is required before enabling tax calculations."
                )
            if not self.gstin:
                errors["gstin"] = "A validated GSTIN is required before enabling tax."
            if not (self.legal_name or "").strip():
                errors["legal_name"] = "Legal business name is required before enabling tax."
            if not (self.business_address_line_1 or "").strip() or not (self.business_city or "").strip():
                errors["business_address_line_1"] = "Registered business address and city are required before enabling tax."
            if not self.business_state:
                errors["business_state"] = "Registered business state is required to determine CGST/SGST vs IGST."
            if not self.business_postal_code:
                errors["business_postal_code"] = "Registered postal code is required before enabling tax."

        if self.credit_note_enabled and not self.tax_enabled:
            errors["credit_note_enabled"] = (
                "Enable and confirm GST tax billing before enabling GST credit notes."
            )

        if errors:
            raise ValidationError(errors)

    @property
    def effective_mobile_logo(self):
        return self.mobile_logo if self.mobile_logo else self.logo

    @property
    def effective_footer_logo(self):
        return self.footer_logo if self.footer_logo else self.logo

    @property
    def effective_logo_alt(self):
        return (self.logo_alt_text or "").strip() or self.store_name or "Pocket3D"

    @property
    def branding_cache_version(self):
        if getattr(self, "updated_at", None):
            return str(int(self.updated_at.timestamp()))
        return ""

    @property
    def is_gst_active(self):
        return (
            bool(self.pk)
            and self.tax_enabled
            and self.tax_rules_confirmed
            and self.gst_registration_status == GstRegistrationStatus.REGULAR
            and bool(self.gstin)
            and bool(self.legal_name.strip())
            and bool(self.business_state)
        )

    @property
    def effective_support_email(self):
        if self.support_email:
            return self.support_email
        raw = getattr(settings, "DEFAULT_FROM_EMAIL", "") or ""
        if "<" in raw and ">" in raw:
            return raw.split("<", 1)[1].split(">", 1)[0].strip()
        return raw.strip()

    @property
    def formatted_address(self):
        parts = [
            self.business_address_line_1,
            self.business_address_line_2,
            ", ".join(filter(None, [self.business_city, self.get_business_state_display() if self.business_state else "", self.business_postal_code])),
        ]
        return ", ".join(p for p in parts if p)

    @property
    def public_whatsapp_url(self):
        number = self.whatsapp_number or ""
        if re.fullmatch(r"\+[1-9][0-9]{6,14}", number):
            return "https://wa.me/" + number[1:]
        return ""

    @property
    def has_public_support_details(self):
        return bool(self.support_email or self.support_phone or self.public_whatsapp_url)

    @property
    def has_public_contact_details(self):
        return bool(
            self.legal_name or self.support_email or self.support_phone
            or self.public_whatsapp_url or self.formatted_address
            or self.business_hours or self.contact_note
        )

    @property
    def has_grievance_details(self):
        return bool(self.grievance_name or self.grievance_designation or self.grievance_email or self.grievance_phone)

    def __str__(self):
        return self.store_name


class BusinessSettingsAudit(TimeStampedModel):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="business_settings_audits",
    )
    summary = models.CharField(max_length=255)
    before_state = models.JSONField(default=dict)
    after_state = models.JSONField(default=dict)

    class Meta:
        db_table = "cms_business_settings_audit"
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.summary} ({self.created_at:%Y-%m-%d %H:%M})"
