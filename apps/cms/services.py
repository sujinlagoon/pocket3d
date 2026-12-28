from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone

from .constants import CmsPageStatus, CmsPageType, ConsentSource
from .contact_fields import PUBLIC_CONTACT_FIELDS
from .models import BusinessSettings, BusinessSettingsAudit, CmsPage, PolicyAcceptance
from .sanitizer import sanitize_cms_html
from core.images import optimize_field_for_context, schedule_media_cleanup

ZERO = Decimal("0.00")
MONEY_PRECISION = Decimal("0.01")


def _settings_money(name):
    try:
        value = Decimal(str(getattr(settings, name)))
        if not value.is_finite() or value < ZERO:
            raise ValueError("Invalid monetary configuration.")
        return value.quantize(MONEY_PRECISION)
    except (AttributeError, InvalidOperation, ValueError, TypeError) as error:
        raise ImproperlyConfigured(f"Invalid checkout setting: {name}") from error


def get_default_business_settings():
    raw_email = getattr(settings, "DEFAULT_FROM_EMAIL", "") or ""
    if "<" in raw_email and ">" in raw_email:
        raw_email = raw_email.split("<", 1)[1].split(">", 1)[0].strip()
    return BusinessSettings(
        store_name=getattr(settings, "APP_NAME", "Pocket3D") or "Pocket3D",
        currency=getattr(settings, "CHECKOUT_CURRENCY", "INR") or "INR",
        support_email=raw_email,
    )


def get_business_settings():
    obj = BusinessSettings.objects.order_by("pk").first()
    if obj is not None:
        return obj
    return get_default_business_settings()


def get_public_site_settings(request=None):
    """Fresh committed DB settings each request; share only within that request."""
    if request is None:
        return get_business_settings()
    obj = getattr(request, "_site_settings", None)
    if obj is None:
        obj = get_business_settings()
        request._site_settings = obj
    return obj


def get_effective_currency(biz=None):
    biz = biz or get_business_settings()
    if biz.pk and biz.currency:
        return biz.currency
    return getattr(settings, "CHECKOUT_CURRENCY", "INR")


def get_effective_shipping_values(biz=None):
    biz = biz or get_business_settings()
    fallback_ship = _settings_money("CHECKOUT_STANDARD_SHIPPING")
    fallback_threshold = _settings_money("CHECKOUT_FREE_SHIPPING_THRESHOLD")
    ship = (
        biz.standard_shipping.quantize(MONEY_PRECISION)
        if biz.pk and biz.standard_shipping is not None
        else fallback_ship
    )
    threshold = (
        biz.free_shipping_threshold.quantize(MONEY_PRECISION)
        if biz.pk and biz.free_shipping_threshold is not None
        else fallback_threshold
    )
    return ship, threshold


def _settings_snapshot(obj):
    if obj is None or not obj.pk:
        return {}
    return {
        "store_name": obj.store_name,
        "legal_name": obj.legal_name,
        "support_email": obj.support_email,
        "support_phone": obj.support_phone,
        "contact_note": obj.contact_note,
        "whatsapp_number": obj.whatsapp_number,
        "business_hours": obj.business_hours,
        "grievance_name": obj.grievance_name,
        "grievance_designation": obj.grievance_designation,
        "grievance_email": obj.grievance_email,
        "grievance_phone": obj.grievance_phone,
        "business_address_line_1": obj.business_address_line_1,
        "business_address_line_2": obj.business_address_line_2,
        "business_city": obj.business_city,
        "business_state": obj.business_state,
        "business_postal_code": obj.business_postal_code,
        "currency": obj.currency,
        "standard_shipping": str(obj.standard_shipping) if obj.standard_shipping is not None else None,
        "free_shipping_threshold": str(obj.free_shipping_threshold) if obj.free_shipping_threshold is not None else None,
        "allow_guest_cart": obj.allow_guest_cart,
        "require_legal_consent": obj.require_legal_consent,
        "gst_registration_status": obj.gst_registration_status,
        "gstin": obj.gstin,
        "tax_rules_confirmed": obj.tax_rules_confirmed,
        "tax_enabled": obj.tax_enabled,
        "tax_pricing_mode": obj.tax_pricing_mode,
        "tax_shipping_mode": obj.tax_shipping_mode,
        "tax_rounding_mode": obj.tax_rounding_mode,
        "invoice_prefix": obj.invoice_prefix,
        "credit_note_enabled": obj.credit_note_enabled,
        "credit_note_prefix": obj.credit_note_prefix,
        "logo": obj.logo.name if obj.logo else "",
        "mobile_logo": obj.mobile_logo.name if obj.mobile_logo else "",
        "footer_logo": obj.footer_logo.name if obj.footer_logo else "",
        "favicon": obj.favicon.name if obj.favicon else "",
        "logo_alt_text": obj.logo_alt_text,
        "logo_desktop_height": obj.logo_desktop_height,
        "logo_mobile_height": obj.logo_mobile_height,
        "logo_footer_height": obj.logo_footer_height,
        "show_brand_text_with_logo": obj.show_brand_text_with_logo,
    }


@transaction.atomic
def get_or_create_business_settings_locked():
    obj = BusinessSettings.objects.select_for_update().order_by("pk").first()
    if obj is None:
        defaults = get_default_business_settings()
        obj = BusinessSettings.objects.create(
            store_name=defaults.store_name,
            support_email=defaults.support_email,
            currency=defaults.currency,
        )
    return obj


@transaction.atomic
def save_business_settings(form, actor, *, summary):
    instance = form.save(commit=False)
    existing = BusinessSettings.objects.filter(pk=instance.pk).first() if instance.pk else None
    before = _settings_snapshot(existing)
    branding_fields = ("logo", "mobile_logo", "footer_logo", "favicon")
    prev_files = {
        field_name: (
            (getattr(existing, field_name).name, getattr(existing, field_name).storage)
            if existing and getattr(existing, field_name)
            else ("", None)
        )
        for field_name in branding_fields
    }
    instance.full_clean()
    instance.save()
    after = _settings_snapshot(instance)
    if before != after:
        BusinessSettingsAudit.objects.create(
            actor=actor,
            summary=summary[:255],
            before_state=before,
            after_state=after,
        )
    for field_name in branding_fields:
        current_file = getattr(instance, field_name)
        new_name = current_file.name if current_file else ""
        old_name, old_storage = prev_files[field_name]
        if old_name and old_name != new_name:
            schedule_media_cleanup(old_name, storage=old_storage, delete_master=True)
        if field_name != "favicon" and current_file:
            transaction.on_commit(lambda f=current_file: optimize_field_for_context(f, "logo"), robust=True)
    return instance


@transaction.atomic
def save_public_contact_details(cleaned_data, actor):
    """Lock the current settings and update public fields only."""
    instance = get_or_create_business_settings_locked()
    before = _settings_snapshot(instance)
    for field in PUBLIC_CONTACT_FIELDS:
        setattr(instance, field, cleaned_data[field])
    # Preserve tax validation: legal identity/address are shared with invoices.
    instance.full_clean()
    after = _settings_snapshot(instance)
    if before != after:
        instance.save(update_fields=[*PUBLIC_CONTACT_FIELDS, "updated_at"])
        BusinessSettingsAudit.objects.create(
            actor=actor,
            summary="Updated public contact details",
            before_state=before,
            after_state=after,
        )
    return instance


@transaction.atomic
def save_cms_page(form, actor):
    page = form.save(commit=False)
    old_content = None
    old_status = None
    if page.pk:
        prev = CmsPage.objects.filter(pk=page.pk).only("content", "status", "published_at", "policy_version").first()
        if prev is not None:
            old_content = prev.content
            old_status = prev.status

    page.content = sanitize_cms_html(page.content)
    page.updated_by = actor

    if page.status == CmsPageStatus.PUBLISHED:
        if page.published_at is None or old_status != CmsPageStatus.PUBLISHED:
            page.published_at = timezone.now()
        if (
            old_content is not None
            and old_status == CmsPageStatus.PUBLISHED
            and old_content != page.content
            and page.page_type == CmsPageType.LEGAL
        ):
            page.policy_version = (page.policy_version or 1) + 1

    page.full_clean()
    page.save()
    return page


@transaction.atomic
def record_policy_acceptances(*, user, pages, source, order=None):
    if not pages or user is None or not user.pk:
        return []
    now = timezone.now()
    rows = []
    for page in pages:
        rows.append(
            PolicyAcceptance(
                user=user,
                page=page,
                order=order,
                page_slug=page.slug,
                policy_title=page.title,
                policy_version=page.policy_version,
                source=source,
                accepted_at=now,
            )
        )
    return PolicyAcceptance.objects.bulk_create(rows)
