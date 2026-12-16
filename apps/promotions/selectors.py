from django.db.models import Count, Q
from django.utils import timezone

from .constants import BannerLocation, RedemptionStatus
from .models import Coupon, CouponRedemption, PromotionalBanner
from .validators import normalize_coupon_code


def get_coupon_by_code(code):
    normalized = normalize_coupon_code(code)
    if not normalized:
        return None
    return (
        Coupon.objects.prefetch_related(
            "eligible_products",
            "eligible_categories",
        )
        .filter(code=normalized)
        .first()
    )


def get_studio_coupons(search="", status=""):
    now = timezone.now()
    qs = Coupon.objects.annotate(
        redeemed_count=Count(
            "redemptions",
            filter=Q(redemptions__status=RedemptionStatus.REDEEMED),
            distinct=True,
        ),
        reserved_count=Count(
            "redemptions",
            filter=Q(redemptions__status=RedemptionStatus.RESERVED),
            distinct=True,
        ),
    )
    if search:
        qs = qs.filter(Q(code__icontains=search) | Q(name__icontains=search))
    if status == "active":
        qs = qs.filter(is_active=True).filter(
            Q(starts_at__isnull=True) | Q(starts_at__lte=now)
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)
        )
    elif status == "scheduled":
        qs = qs.filter(is_active=True, starts_at__gt=now).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)
        )
    elif status == "expired":
        qs = qs.filter(expires_at__lte=now)
    elif status == "inactive":
        qs = qs.filter(is_active=False)
    return qs.order_by("-created_at", "-pk")


def get_coupon_statistics():
    now = timezone.now()
    total = Coupon.objects.count()
    active = (
        Coupon.objects.filter(is_active=True)
        .filter(Q(starts_at__isnull=True) | Q(starts_at__lte=now))
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
        .count()
    )
    redemptions = CouponRedemption.objects.filter(
        status=RedemptionStatus.REDEEMED
    ).count()
    return {
        "total": total,
        "active": active,
        "redemptions": redemptions,
    }


def get_coupon_redemptions(coupon):
    return (
        CouponRedemption.objects.filter(coupon=coupon)
        .select_related("order", "user")
        .order_by("-created_at", "-pk")
    )


def get_active_banners(location=None, now=None):
    now = now or timezone.now()
    qs = (
        PromotionalBanner.objects.select_related("linked_product", "linked_category")
        .filter(is_active=True)
        .filter(Q(starts_at__isnull=True) | Q(starts_at__lte=now))
        .filter(Q(ends_at__isnull=True) | Q(ends_at__gt=now))
    )
    if location:
        qs = qs.filter(location=location)
    return qs.order_by("-display_priority", "-created_at", "-pk")


def get_homepage_hero_banners(now=None):
    banners = get_active_banners(location=BannerLocation.HOMEPAGE_HERO, now=now)
    return [banner for banner in banners if banner.has_usable_desktop_image]


def get_announcement_banner(now=None):
    return get_active_banners(location=BannerLocation.ANNOUNCEMENT, now=now).first()


def get_studio_banners(search="", location="", status=""):
    now = timezone.now()
    qs = PromotionalBanner.objects.select_related("linked_product", "linked_category")
    if search:
        qs = qs.filter(Q(title__icontains=search) | Q(description__icontains=search))
    if location in BannerLocation.values:
        qs = qs.filter(location=location)
    if status == "active":
        qs = qs.filter(is_active=True).filter(
            Q(starts_at__isnull=True) | Q(starts_at__lte=now)
        ).filter(
            Q(ends_at__isnull=True) | Q(ends_at__gt=now)
        )
    elif status == "scheduled":
        qs = qs.filter(is_active=True, starts_at__gt=now).filter(
            Q(ends_at__isnull=True) | Q(ends_at__gt=now)
        )
    elif status == "expired":
        qs = qs.filter(ends_at__lte=now)
    elif status == "inactive":
        qs = qs.filter(is_active=False)
    return qs.order_by("-display_priority", "-created_at", "-pk")


def get_banner_statistics():
    now = timezone.now()
    total = PromotionalBanner.objects.count()
    active = (
        PromotionalBanner.objects.filter(is_active=True)
        .filter(Q(starts_at__isnull=True) | Q(starts_at__lte=now))
        .filter(Q(ends_at__isnull=True) | Q(ends_at__gt=now))
        .count()
    )
    scheduled = (
        PromotionalBanner.objects.filter(is_active=True, starts_at__gt=now)
        .filter(Q(ends_at__isnull=True) | Q(ends_at__gt=now))
        .count()
    )
    return {
        "total": total,
        "active": active,
        "scheduled": scheduled,
    }
