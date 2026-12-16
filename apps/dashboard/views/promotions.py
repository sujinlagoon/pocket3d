import json
import logging

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.promotions.constants import BannerLocation
from core.banner_layout import DEFAULT_LAYOUT_CONFIG, sanitize_layout_config
from core.images import get_image_optimization_summary
from apps.promotions.exceptions import CouponInUseError
from apps.promotions.forms import CouponForm, PromotionalBannerForm
from apps.promotions.models import Coupon, PromotionalBanner
from apps.promotions.selectors import (
    get_banner_statistics,
    get_coupon_redemptions,
    get_coupon_statistics,
    get_studio_banners,
    get_studio_coupons,
)
from apps.promotions.services import (
    delete_banner,
    delete_coupon,
    save_banner,
    save_coupon,
    toggle_banner_status,
    toggle_coupon_status,
)

from ..decorators import studio_required


@never_cache
@studio_required
@permission_required("promotions.view_coupon", raise_exception=True)
@require_safe
def coupon_list(request):
    search = request.GET.get("search", "").strip()
    status = request.GET.get("status", "")
    coupons = get_studio_coupons(search=search, status=status)
    page_obj = Paginator(coupons, 10).get_page(request.GET.get("page"))
    return render(
        request,
        "dashboard/promotions/coupon_list.html",
        {
            "page_title": "Coupons",
            "page_obj": page_obj,
            "search": search,
            "status": status,
            "stats": get_coupon_statistics(),
        },
    )


def _coupon_form(request, coupon=None):
    if request.method == "POST":
        form = CouponForm(request.POST, instance=coupon)
        if form.is_valid():
            try:
                saved = save_coupon(form)
            except ValidationError as exc:
                form.add_error(None, exc)
            except IntegrityError:
                form.add_error(None, "A coupon with this code already exists.")
            else:
                messages.success(request, f"Coupon {saved.code} saved.")
                return redirect("dashboard:coupon_detail", pk=saved.pk)
    else:
        form = CouponForm(instance=coupon)

    return render(
        request,
        "dashboard/promotions/coupon_form.html",
        {
            "page_title": f"Edit Coupon {coupon.code}" if coupon else "Create Coupon",
            "form": form,
            "coupon": coupon,
        },
    )


@never_cache
@studio_required
@permission_required("promotions.add_coupon", raise_exception=True)
@require_http_methods(["GET", "POST"])
def coupon_create(request):
    return _coupon_form(request)


@never_cache
@studio_required
@permission_required("promotions.change_coupon", raise_exception=True)
@require_http_methods(["GET", "POST"])
def coupon_update(request, pk):
    coupon = get_object_or_404(Coupon, pk=pk)
    return _coupon_form(request, coupon=coupon)


@never_cache
@studio_required
@permission_required("promotions.view_coupon", raise_exception=True)
@require_safe
def coupon_detail(request, pk):
    coupon = get_object_or_404(
        Coupon.objects.prefetch_related("eligible_products", "eligible_categories"),
        pk=pk,
    )
    redemptions = get_coupon_redemptions(coupon)
    page_obj = Paginator(redemptions, 15).get_page(request.GET.get("page"))
    redeemed_count = coupon.redemptions.filter(status="redeemed").count()
    reserved_count = coupon.redemptions.filter(status="reserved").count()
    released_count = coupon.redemptions.filter(status="released").count()
    return render(
        request,
        "dashboard/promotions/coupon_detail.html",
        {
            "page_title": f"Coupon {coupon.code}",
            "coupon": coupon,
            "page_obj": page_obj,
            "redeemed_count": redeemed_count,
            "reserved_count": reserved_count,
            "released_count": released_count,
            "can_delete": not coupon.has_orders,
        },
    )


@never_cache
@studio_required
@permission_required("promotions.change_coupon", raise_exception=True)
@require_POST
def coupon_toggle(request, pk):
    coupon = get_object_or_404(Coupon, pk=pk)
    action = request.POST.get("action")
    active = action == "activate" if action in ("activate", "deactivate") else not coupon.is_active
    toggle_coupon_status(coupon, active)
    messages.success(
        request,
        f"Coupon {coupon.code} {'activated' if active else 'deactivated'}.",
    )
    next_url = request.POST.get("next")
    if next_url == "detail":
        return redirect("dashboard:coupon_detail", pk=coupon.pk)
    return redirect("dashboard:coupon_list")


@never_cache
@studio_required
@permission_required("promotions.delete_coupon", raise_exception=True)
@require_http_methods(["GET", "POST"])
def coupon_delete(request, pk):
    coupon = get_object_or_404(Coupon, pk=pk)
    in_use = coupon.has_orders
    if request.method == "POST":
        if in_use:
            messages.error(
                request,
                "Coupons referenced by orders cannot be deleted. Deactivate it instead.",
            )
            return redirect("dashboard:coupon_detail", pk=coupon.pk)
        try:
            delete_coupon(coupon)
        except (CouponInUseError, ProtectedError):
            messages.error(
                request,
                "Coupons referenced by orders cannot be deleted. Deactivate it instead.",
            )
            return redirect("dashboard:coupon_detail", pk=coupon.pk)
        messages.success(request, f"Coupon {coupon.code} deleted.")
        return redirect("dashboard:coupon_list")
    return render(
        request,
        "dashboard/promotions/coupon_delete.html",
        {
            "page_title": f"Delete Coupon {coupon.code}",
            "coupon": coupon,
            "in_use": in_use,
        },
    )


@never_cache
@studio_required
@permission_required("promotions.view_promotionalbanner", raise_exception=True)
@require_safe
def banner_list(request):
    search = request.GET.get("search", "").strip()
    location = request.GET.get("location", "")
    status = request.GET.get("status", "")
    banners = get_studio_banners(search=search, location=location, status=status)
    page_obj = Paginator(banners, 10).get_page(request.GET.get("page"))
    return render(
        request,
        "dashboard/promotions/banner_list.html",
        {
            "page_title": "Promotional Banners",
            "page_obj": page_obj,
            "search": search,
            "location": location,
            "status": status,
            "locations": BannerLocation.choices,
            "stats": get_banner_statistics(),
        },
    )


def _banner_form(request, banner=None):
    logger = logging.getLogger("pocket3d.audit")
    if request.method == "POST":
        form = PromotionalBannerForm(request.POST, request.FILES, instance=banner)
        if form.is_valid():
            try:
                saved = save_banner(form)
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                logger.info(
                    "banner_saved actor_id=%s banner_id=%s location=%s mode=%s active=%s",
                    request.user.pk,
                    saved.pk,
                    saved.location,
                    saved.presentation_mode,
                    saved.is_active,
                )
                messages.success(request, f"Banner '{saved.title}' saved.")
                return redirect("dashboard:banner_list")
    else:
        initial = {}
        if banner is None:
            requested_loc = request.GET.get("location", "")
            if requested_loc in BannerLocation.values:
                initial["location"] = requested_loc
        form = PromotionalBannerForm(instance=banner, initial=initial)

    desktop_stats = (
        get_image_optimization_summary(banner.image, preset_name="hero_desktop")
        if banner and banner.image
        else None
    )
    mobile_stats = (
        get_image_optimization_summary(banner.mobile_image, preset_name="hero_mobile")
        if banner and banner.mobile_image
        else None
    )

    initial_layout = banner.resolved_layout if banner else sanitize_layout_config(None)
    if request.method == "POST":
        raw_posted = request.POST.get("layout_config")
        if raw_posted:
            try:
                initial_layout = sanitize_layout_config(json.loads(raw_posted), banner=banner)
            except (ValueError, TypeError):
                pass

    return render(
        request,
        "dashboard/promotions/banner_form.html",
        {
            "page_title": "Edit Banner" if banner else "Create Banner",
            "form": form,
            "banner": banner,
            "desktop_stats": desktop_stats,
            "mobile_stats": mobile_stats,
            "initial_layout_config": initial_layout,
            "default_layout_config": DEFAULT_LAYOUT_CONFIG,
        },
    )


@never_cache
@studio_required
@permission_required("promotions.add_promotionalbanner", raise_exception=True)
@require_http_methods(["GET", "POST"])
def banner_create(request):
    return _banner_form(request)


@never_cache
@studio_required
@permission_required("promotions.change_promotionalbanner", raise_exception=True)
@require_http_methods(["GET", "POST"])
def banner_update(request, pk):
    banner = get_object_or_404(PromotionalBanner, pk=pk)
    return _banner_form(request, banner=banner)


@never_cache
@studio_required
@permission_required("promotions.change_promotionalbanner", raise_exception=True)
@require_POST
def banner_toggle(request, pk):
    banner = get_object_or_404(PromotionalBanner, pk=pk)
    action = request.POST.get("action")
    active = action == "activate" if action in ("activate", "deactivate") else not banner.is_active
    toggle_banner_status(banner, active)
    logging.getLogger("pocket3d.audit").info(
        "banner_toggled actor_id=%s banner_id=%s active=%s",
        request.user.pk,
        banner.pk,
        active,
    )
    messages.success(
        request,
        f"Banner '{banner.title}' {'activated' if active else 'deactivated'}.",
    )
    return redirect("dashboard:banner_list")


@never_cache
@studio_required
@permission_required("promotions.delete_promotionalbanner", raise_exception=True)
@require_http_methods(["GET", "POST"])
def banner_delete(request, pk):
    banner = get_object_or_404(PromotionalBanner, pk=pk)
    if request.method == "POST":
        title = banner.title
        delete_banner(banner)
        logging.getLogger("pocket3d.audit").info(
            "banner_deleted actor_id=%s banner_id=%s",
            request.user.pk,
            pk,
        )
        messages.success(request, f"Banner '{title}' deleted.")
        return redirect("dashboard:banner_list")
    return render(
        request,
        "dashboard/promotions/banner_delete.html",
        {
            "page_title": "Delete Banner",
            "banner": banner,
        },
    )
