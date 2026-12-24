from decimal import Decimal
from functools import wraps

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.dashboard.decorators import studio_required
from .costing import estimate_cost, positive_int
from .models import RetailPartner, WholesaleSupply, PartnerRate, CostProfile, SupplyPayment, SupplyLine
from .wholesale import (authorize, profiles_queryset, item_label, suggested_rate, totals,
    paid_amount, save_rate, create_supply, confirm_supply, record_payment)
from .wholesale_forms import PartnerForm, RateForm, SupplyForm, SupplyLines, PaymentForm, ConfirmForm


def private(view):
    @never_cache
    @studio_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        authorize(request.user)
        return view(request, *args, **kwargs)
    return wrapped


def _page(request, queryset):
    return Paginator(queryset, 25).get_page(request.GET.get("page"))


def _error(form, exc):
    form.add_error(None, "; ".join(exc.messages) if isinstance(exc, ValidationError) else "Data changed. Reload and try again.")


def _rows(partners):
    ids = [partner.pk for partner in partners]
    supplied = WholesaleSupply.objects.filter(partner_id__in=ids, status=WholesaleSupply.Status.SUPPLIED, tracking_only=False)
    gross = {v["partner_id"]: v for v in supplied.values("partner_id").annotate(revenue=Sum("total_revenue"))}
    payments = {v["supply__partner_id"]: v["received"] for v in SupplyPayment.objects.filter(supply__in=supplied)
                .values("supply__partner_id").annotate(received=Sum("amount"))}
    return [(p, gross.get(p.pk, {}).get("revenue", 0), payments.get(p.pk, 0),
             gross.get(p.pk, {}).get("revenue", 0)-payments.get(p.pk, 0)) for p in partners]


@private
@require_safe
def overview(request):
    search = request.GET.get("search", "").strip()[:120]
    partners = RetailPartner.objects.all()
    if search:
        partners = partners.filter(Q(name__icontains=search) | Q(phone__icontains=search) | Q(contact_name__icontains=search))
    page = _page(request, partners)
    return render(request, "dashboard/business/hub.html", {
        "page_title": "Business Hub", "summary": totals(WholesaleSupply.objects.all()),
        "rows": _rows(list(page)), "page_obj": page, "search": search,
        "recent": WholesaleSupply.objects.filter(tracking_only=False).select_related("partner")[:8],
        "partner_count": RetailPartner.objects.filter(is_active=True).count(),
    })


@private
@require_http_methods(["GET", "POST"])
def partner_form(request, pk=None):
    partner = get_object_or_404(RetailPartner, pk=pk) if pk is not None else None
    authorize(request.user, "business_hub.change_retailpartner" if partner else "business_hub.add_retailpartner")
    form = PartnerForm(request.POST if request.method == "POST" else None, instance=partner)
    if request.method == "POST" and form.is_valid():
        partner = form.save()
        messages.success(request, "Shop / customer saved.")
        return redirect("dashboard:business_partner", pk=partner.pk)
    return render(request, "dashboard/business/partner_form.html", {"page_title": "Edit shop" if partner else "Add shop", "form": form})


@private
@require_http_methods(["GET", "POST"])
def partner_detail(request, pk):
    partner = get_object_or_404(RetailPartner, pk=pk)
    form = RateForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            save_rate(request.user, partner.pk, data["profile"].pk, data["minimum_quantity"], data["unit_price"])
        except (ValidationError, IntegrityError, RetailPartner.DoesNotExist, CostProfile.DoesNotExist) as exc:
            _error(form, exc)
        else:
            messages.success(request, "Shop rate saved. Same product and quantity replaces the old rate.")
            return redirect("dashboard:business_partner", pk=partner.pk)
    rates = PartnerRate.objects.filter(partner=partner).select_related("profile__product", "profile__variant__product")
    rate_rows = [(rate, item_label(rate.profile)[0]) for rate in rates]
    supplies = partner.supplies.filter(tracking_only=False)
    products = (SupplyLine.objects.filter(supply__partner=partner, supply__status=WholesaleSupply.Status.SUPPLIED, supply__tracking_only=False)
        .values("sku", "item_name").annotate(quantity_total=Sum("quantity"), sales_total=Sum("line_revenue"))
        .order_by("-quantity_total", "sku", "item_name")[:20])
    return render(request, "dashboard/business/partner.html", {
        "page_title": partner.name, "partner": partner, "summary": totals(supplies),
        "rates": rate_rows, "form": form, "supplies": supplies[:20], "products": products,
    })


@private
@require_POST
def remove_rate(request, pk, rate_pk):
    authorize(request.user, "business_hub.delete_partnerrate")
    with transaction.atomic():
        partner = get_object_or_404(RetailPartner.objects.select_for_update(), pk=pk)
        rate = get_object_or_404(PartnerRate, pk=rate_pk, partner=partner)
        rate.delete()
    messages.success(request, "Shop rate removed. Past supplies are unchanged.")
    return redirect("dashboard:business_partner", pk=pk)


@private
@require_safe
def rate_preview(request):
    """Staff-only suggestion. Actual supply always revalidates under locks."""
    try:
        q = positive_int(request.GET.get("quantity"), "Quantity")
        partner = RetailPartner.objects.get(pk=int(request.GET.get("partner", "")), is_active=True)
        profile = CostProfile.objects.get(pk=int(request.GET.get("profile", "")))
        floor = estimate_cost(profile.inputs(), q).minimum_unit_price
    except (ValueError, TypeError, RetailPartner.DoesNotExist, CostProfile.DoesNotExist):
        return JsonResponse({"error": "Select a shop, product and valid quantity."}, status=400)
    rate = suggested_rate(partner.pk, profile.pk, q)
    return JsonResponse({"minimum": str(floor), "suggested": str(rate) if rate is not None else None})


@private
@require_safe
def supply_list(request):
    partner_filter = request.GET.get("partner", "")
    records = WholesaleSupply.objects.filter(tracking_only=False).select_related("partner")
    if partner_filter.isdigit() and len(partner_filter) <= 18:
        records = records.filter(partner_id=int(partner_filter))
    status = request.GET.get("status", "")
    if status in WholesaleSupply.Status.values:
        records = records.filter(status=status)
    page = _page(request, records)
    visible = list(page)
    receipts = {entry["supply_id"]: entry["paid"] for entry in
                SupplyPayment.objects.filter(supply_id__in=[record.pk for record in visible])
                .values("supply_id").annotate(paid=Sum("amount"))}
    rows = [(record, receipts.get(record.pk, Decimal("0")),
             record.total_revenue-receipts.get(record.pk, Decimal("0"))) for record in visible]
    return render(request, "dashboard/business/supplies.html", {
        "page_title": "Supply records", "page_obj": page, "rows": rows, "status": status, "partner_filter": partner_filter,
        "partners": RetailPartner.objects.all(),
    })


@private
@require_http_methods(["GET", "POST"])
def supply_create(request):
    authorize(request.user, "business_hub.add_wholesalesupply")
    initial = {}
    if request.GET.get("partner", "").isdigit() and len(request.GET["partner"]) <= 18:
        initial["partner"] = int(request.GET["partner"])
    form = SupplyForm(request.POST if request.method == "POST" else None, initial=initial)
    lines = SupplyLines(request.POST if request.method == "POST" else None, prefix="lines")
    if request.method == "POST":
        valid_form, valid_lines = form.is_valid(), lines.is_valid()
        if valid_form and valid_lines:
            data = form.cleaned_data
            selected = [{"profile_id": line["profile"].pk, "quantity": line["quantity"], "unit_price": line["unit_price"]}
                        for line in lines.cleaned_data if line and not line.get("DELETE")]
            try:
                supply = create_supply(request.user, partner_id=data["partner"].pk, status=data["status"],
                    date=data["date"], delivery=data["delivery"] or Decimal("0"), lines=selected, token=data["token"])
            except (ValidationError, IntegrityError, RetailPartner.DoesNotExist, CostProfile.DoesNotExist) as exc:
                _error(form, exc)
            else:
                messages.success(request, "Business record saved.")
                return redirect("dashboard:business_supply", pk=supply.pk)
    return render(request, "dashboard/business/supply_form.html", {
        "page_title": "New supply / quotation", "form": form, "lines": lines,
    })


@private
@require_http_methods(["GET", "POST"])
def supply_detail(request, pk):
    supply = get_object_or_404(WholesaleSupply, pk=pk, tracking_only=False)
    form = PaymentForm()
    confirm = ConfirmForm()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "payment":
            authorize(request.user, "business_hub.add_supplypayment")
            form = PaymentForm(request.POST)
            if form.is_valid():
                try:
                    record_payment(request.user, pk, form.cleaned_data)
                except (ValidationError, IntegrityError) as exc:
                    _error(form, exc)
                else:
                    messages.success(request, "Payment recorded.")
                    return redirect("dashboard:business_supply", pk=pk)
        elif action == "confirm":
            authorize(request.user, "business_hub.change_wholesalesupply")
            confirm = ConfirmForm(request.POST)
            if confirm.is_valid():
                try:
                    confirm_supply(request.user, pk, confirm.cleaned_data["date"])
                except (ValidationError, IntegrityError, RetailPartner.DoesNotExist, CostProfile.DoesNotExist) as exc:
                    _error(confirm, exc)
                else:
                    messages.success(request, "Marked supplied; costs rechecked.")
                    return redirect("dashboard:business_supply", pk=pk)
        else:
            return JsonResponse({"error": "Unknown action"}, status=400)
    supply.refresh_from_db()
    paid = paid_amount(supply)
    return render(request, "dashboard/business/supply.html", {
        "page_title": f"Record BH-{pk}", "supply": supply, "lines": supply.lines.all(),
        "paid": paid, "balance": supply.total_revenue-paid, "profit": supply.total_revenue-supply.total_cost,
        "form": form, "confirm": confirm, "payments": supply.payments.all(),
    })


@private
@require_safe
def printable(request, pk):
    supply = get_object_or_404(WholesaleSupply, pk=pk, tracking_only=False)
    # Only public-safe values are passed to this standalone print view. No private
    # objects, snapshots, cost fields, operational notes or Studio navigation.
    public_lines = list(supply.lines.values("item_name", "sku", "quantity", "unit_price", "line_revenue"))
    paid = paid_amount(supply) if supply.status == WholesaleSupply.Status.SUPPLIED else Decimal("0")
    return render(request, "dashboard/business/print_record.html", {
        "record": {"number": f"BH-{supply.pk}", "name": supply.partner_name,
            "contact": supply.partner_contact, "phone": supply.partner_phone, "address": supply.partner_address,
            "date": supply.supply_date or timezone.localdate(supply.created_at), "is_quote": supply.status == WholesaleSupply.Status.QUOTE,
            "total": supply.total_revenue, "paid": paid, "balance": supply.total_revenue-paid},
        "items": public_lines,
    })
