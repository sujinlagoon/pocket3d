from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone

from .constants import CmsPageStatus, CmsPageType, ConsentSource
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


def get_public_site_settings():
    from .signals import PUBLIC_SETTINGS_CACHE_KEY

    cached = cache.get(PUBLIC_SETTINGS_CACHE_KEY)
    if cached is not None:
        return cached
    obj = get_business_settings()
    cache.set(PUBLIC_SETTINGS_CACHE_KEY, obj, 300)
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
        "favicon": obj.favicon.name if obj.favicon else "",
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
    prev_logo = (existing.logo.name, existing.logo.storage) if existing and existing.logo else ("", None)
    prev_favicon = (existing.favicon.name, existing.favicon.storage) if existing and existing.favicon else ("", None)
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
    new_logo = instance.logo.name if instance.logo else ""
    new_favicon = instance.favicon.name if instance.favicon else ""
    if prev_logo[0] and prev_logo[0] != new_logo:
        schedule_media_cleanup(prev_logo[0], storage=prev_logo[1], delete_master=True)
    if prev_favicon[0] and prev_favicon[0] != new_favicon:
        schedule_media_cleanup(prev_favicon[0], storage=prev_favicon[1], delete_master=True)
    if instance.logo:
        transaction.on_commit(lambda f=instance.logo: optimize_field_for_context(f, "logo"), robust=True)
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
