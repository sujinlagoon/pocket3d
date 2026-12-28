from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.cms.constants import CmsPageStatus, CmsPageType
from apps.cms.contact_fields import CONTACT_SECTIONS
from apps.cms.forms import BrandingLogoForm, BusinessSettingsForm, CmsPageForm, PublicContactForm, TaxSettingsForm
from apps.cms.page_defaults import PAGE_DEFAULTS
from apps.cms.page_suggestions import PAGE_SUGGESTIONS
from apps.cms.models import BusinessSettingsAudit, CmsPage
from core.images import get_image_optimization_summary
from apps.cms.selectors import get_policy_acceptances, get_studio_cms_pages
from apps.cms.services import (
    get_or_create_business_settings_locked,
    save_business_settings,
    save_cms_page,
    save_public_contact_details,
)
from apps.dashboard.decorators import studio_required


@never_cache
@studio_required
@permission_required("cms.view_businesssettings", raise_exception=True)
@require_http_methods(["GET", "POST"])
def business_settings_view(request):
    instance = get_or_create_business_settings_locked()
    can_edit = request.user.has_perm("cms.change_businesssettings")

    if request.method == "POST":
        if not can_edit:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        form = BusinessSettingsForm(request.POST, request.FILES, instance=instance)
        if form.is_valid():
            save_business_settings(form, request.user, summary="Updated business & checkout settings")
            messages.success(request, "Business settings updated.")
            return redirect("dashboard:business_settings")
    else:
        form = BusinessSettingsForm(instance=instance)

    audits = BusinessSettingsAudit.objects.select_related("actor")[:20]
    return render(
        request,
        "dashboard/cms/business_settings.html",
        {
            "page_title": "Business Settings",
            "settings_obj": instance,
            "form": form,
            "can_edit": can_edit,
            "audits": audits,
        },
        status=400 if request.method == "POST" and form.errors else 200,
    )


@never_cache
@studio_required
@permission_required("cms.view_businesssettings", raise_exception=True)
@require_http_methods(["GET", "POST"])
def public_contact_view(request):
    can_edit = request.user.has_perm("cms.change_businesssettings")
    if request.method == "POST" and not can_edit:
        raise PermissionDenied
    instance = get_or_create_business_settings_locked()
    form = PublicContactForm(request.POST if request.method == "POST" else None, instance=instance)
    if request.method == "POST" and form.is_valid():
        try:
            save_public_contact_details(form.cleaned_data, request.user)
        except ValidationError as error:
            if hasattr(error, "error_dict"):
                for field, errors in error.error_dict.items():
                    for item in errors:
                        form.add_error(field if field in form.fields else None, item)
            else:
                form.add_error(None, error)
        else:
            messages.success(request, "Public contact details updated.")
            return redirect("dashboard:public_contact")
    sections = [(title, [form[field] for field in fields]) for title, fields in CONTACT_SECTIONS]
    contact_page = CmsPage.objects.filter(slug="contact-us").first()
    return render(
        request,
        "dashboard/cms/public_contact.html",
        {
            "page_title": "Public Contact Details",
            "form": form,
            "sections": sections,
            "can_edit": can_edit,
            "contact_page": contact_page,
        },
        status=400 if request.method == "POST" and form.errors else 200,
    )


@never_cache
@studio_required
@permission_required("cms.view_businesssettings", raise_exception=True)
@require_http_methods(["GET", "POST"])
def tax_settings_view(request):
    instance = get_or_create_business_settings_locked()
    can_edit = request.user.has_perm("cms.change_businesssettings")

    if request.method == "POST":
        if not can_edit:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        form = TaxSettingsForm(request.POST, instance=instance)
        if form.is_valid():
            save_business_settings(form, request.user, summary="Updated GST & tax settings")
            messages.success(request, "GST & tax configuration saved.")
            return redirect("dashboard:tax_settings")
    else:
        form = TaxSettingsForm(instance=instance)

    audits = BusinessSettingsAudit.objects.select_related("actor")[:20]
    return render(
        request,
        "dashboard/cms/tax_settings.html",
        {
            "page_title": "GST & Tax Configuration",
            "settings_obj": instance,
            "form": form,
            "can_edit": can_edit,
            "audits": audits,
        },
        status=400 if request.method == "POST" and form.errors else 200,
    )


@never_cache
@studio_required
@permission_required("cms.view_businesssettings", raise_exception=True)
@require_http_methods(["GET", "POST"])
def branding_settings_view(request):
    instance = get_or_create_business_settings_locked()
    can_edit = request.user.has_perm("cms.change_businesssettings")

    if request.method == "POST":
        if not can_edit:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        form = BrandingLogoForm(request.POST, request.FILES, instance=instance)
        if form.is_valid():
            save_business_settings(form, request.user, summary="Updated storefront branding & logo settings")
            messages.success(request, "Branding & logo settings saved.")
            return redirect("dashboard:branding_settings")
    else:
        form = BrandingLogoForm(instance=instance)

    audits = BusinessSettingsAudit.objects.select_related("actor")[:20]
    return render(
        request,
        "dashboard/cms/branding_settings.html",
        {
            "page_title": "Branding & Logo",
            "settings_obj": instance,
            "form": form,
            "can_edit": can_edit,
            "audits": audits,
            "logo_stats": get_image_optimization_summary(instance.logo, preset_name="logo") if instance.logo else None,
            "mobile_logo_stats": get_image_optimization_summary(instance.mobile_logo, preset_name="logo") if instance.mobile_logo else None,
            "footer_logo_stats": get_image_optimization_summary(instance.footer_logo, preset_name="logo") if instance.footer_logo else None,
        },
        status=400 if request.method == "POST" and form.errors else 200,
    )


@never_cache
@studio_required
@permission_required("cms.view_cmspage", raise_exception=True)
@require_safe
def cms_page_list(request):
    q = request.GET.get("q", "").strip()[:120]
    status = request.GET.get("status", "")
    page_type = request.GET.get("page_type", "")

    qs = get_studio_cms_pages(status=status, page_type=page_type, q=q)
    page_obj = Paginator(qs, 20).get_page(request.GET.get("page"))

    query = request.GET.copy()
    query.pop("page", None)

    return render(
        request,
        "dashboard/cms/page_list.html",
        {
            "page_title": "CMS & Legal Pages",
            "page_obj": page_obj,
            "q": q,
            "status": status,
            "page_type": page_type,
            "statuses": CmsPageStatus.choices,
            "page_types": CmsPageType.choices,
            "filter_query": query.urlencode(),
        },
    )


@never_cache
@studio_required
@permission_required("cms.add_cmspage", raise_exception=True)
@require_http_methods(["GET", "POST"])
def cms_page_create(request):
    form = CmsPageForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        page = save_cms_page(form, request.user)
        messages.success(request, f"Created page '{page.title}'.")
        return redirect("dashboard:cms_page_list")
    return render(
        request,
        "dashboard/cms/page_form.html",
        {
            "page_title": "Create CMS Page",
            "form": form,
            "cms_page": None,
        },
        status=400 if request.method == "POST" and form.errors else 200,
    )


@never_cache
@studio_required
@permission_required("cms.change_cmspage", raise_exception=True)
@require_http_methods(["GET", "POST"])
def cms_page_update(request, pk):
    cms_page = get_object_or_404(CmsPage, pk=pk)
    recommended = PAGE_SUGGESTIONS.get(cms_page.slug)
    use_suggestion = request.method == "GET" and request.GET.get("suggested") == "1" and recommended
    initial = None
    if use_suggestion:
        initial = {field: recommended[field] for field in ("title", "summary", "content")}
        initial["requires_business_review"] = True
        initial["show_in_footer"] = True
    form = CmsPageForm(request.POST if request.method == "POST" else None, instance=cms_page, initial=initial)
    if request.method == "POST" and form.is_valid():
        cms_page = save_cms_page(form, request.user)
        messages.success(request, f"Saved '{cms_page.title}'.")
        return redirect("dashboard:cms_page_list")
    return render(
        request,
        "dashboard/cms/page_form.html",
        {
            "page_title": f"Edit: {cms_page.title}",
            "form": form,
            "cms_page": cms_page,
            "has_suggestion": bool(recommended),
            "suggestion_loaded": bool(use_suggestion),
        },
        status=400 if request.method == "POST" and form.errors else 200,
    )


@never_cache
@studio_required
@permission_required("cms.change_cmspage", raise_exception=True)
@require_POST
def cms_page_toggle_status(request, pk):
    cms_page = get_object_or_404(CmsPage, pk=pk)
    if cms_page.status == CmsPageStatus.PUBLISHED:
        cms_page.status = CmsPageStatus.DRAFT
    else:
        if cms_page.slug in PAGE_DEFAULTS and cms_page.requires_business_review:
            messages.warning(request, "Review this page and clear the review checkbox before publishing.")
            return redirect("dashboard:cms_page_update", pk=cms_page.pk)
        cms_page.status = CmsPageStatus.PUBLISHED
        cms_page.published_at = cms_page.published_at or timezone.now()
    cms_page.updated_by = request.user
    cms_page.save(update_fields=["status", "published_at", "updated_by", "updated_at"])
    messages.success(request, f"'{cms_page.title}' marked as {cms_page.get_status_display()}.")
    return redirect("dashboard:cms_page_list")


@never_cache
@studio_required
@permission_required("cms.view_policyacceptance", raise_exception=True)
@require_safe
def legal_acceptance_list(request):
    source = request.GET.get("source", "")
    qs = get_policy_acceptances(source=source)
    page_obj = Paginator(qs, 25).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return render(
        request,
        "dashboard/cms/legal_acceptances.html",
        {
            "page_title": "Legal Policy Acceptances",
            "page_obj": page_obj,
            "source": source,
            "filter_query": query.urlencode(),
        },
    )
