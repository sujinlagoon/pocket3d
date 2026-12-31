import csv
from decimal import Decimal
from functools import wraps
from datetime import date

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.http import HttpResponse, HttpResponseBadRequest, FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe, require_http_methods, require_POST
from io import BytesIO

from apps.dashboard.decorators import studio_required
from .finance_models import FinanceEntry as Entry, FinancePurchaseLine
from .finance_forms import EntryForm, PurchaseLines, VoidForm, ZERO


def finance_access(action="view"):
    def decorate(view):
        @never_cache
        @studio_required
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not request.user.has_perm("business_hub.view_financeentry"):
                raise PermissionDenied
            if not request.user.has_perm(f"business_hub.{action}_financeentry"):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapped
    return decorate


def sum_field(qs, field="total"):
    return qs.aggregate(value=Sum(field))["value"] or ZERO


def metrics(qs):
    qs = qs.filter(voided_at__isnull=True)
    funds = sum_field(qs.filter(kind=Entry.Kind.FUNDS))
    purchases = qs.filter(kind=Entry.Kind.PURCHASE)
    purchase_total = sum_field(purchases)
    expense = sum_field(qs.filter(kind=Entry.Kind.EXPENSE))
    gst = sum_field(qs.filter(kind=Entry.Kind.GST))
    return dict(funds=funds, purchase_total=purchase_total, purchase_gst=sum_field(purchases, "purchase_gst"),
                purchase_base=sum_field(purchases, "base_amount"), delivery=sum_field(purchases, "delivery"),
                other=expense, govt_gst=gst, outflow=purchase_total + expense + gst,
                balance=funds - purchase_total - expense - gst)


def get_filters(request):
    qs = Entry.objects.defer("receipt")
    month = request.GET.get("month", "")
    if month:
        try:
            first = date.fromisoformat(month + "-01")
            if first.strftime("%Y-%m") != month:
                raise ValueError
        except ValueError:
            return None, "", ""
        qs = qs.filter(entry_date__year=first.year, entry_date__month=first.month)
    kind = request.GET.get("kind", "")
    if kind:
        if kind not in Entry.Kind.values:
            return None, "", ""
        qs = qs.filter(kind=kind)
    supplier = request.GET.get("supplier", "").strip()[:160]
    if supplier:
        qs = qs.filter(supplier__icontains=supplier)
    return qs, month, kind


@finance_access()
@require_safe
def overview(request):
    qs, month, kind = get_filters(request)
    if qs is None:
        return HttpResponseBadRequest("Invalid finance filter.")
    active = Entry.objects.all()
    filtered = qs.filter(voided_at__isnull=True)
    page_obj = Paginator(qs, 25).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "dashboard/business/finance_home.html", {
        "page_title": "Finance Manager", "totals": metrics(active), "filtered": metrics(qs),
        "page_obj": page_obj, "month": month, "kind": kind, "kinds": Entry.Kind.choices,
        "supplier": request.GET.get("supplier", ""), "query": query.urlencode(),
        "category_totals": filtered.filter(kind=Entry.Kind.EXPENSE).values("category").annotate(amount=Sum("total")).order_by("-amount"),
    })


@finance_access("add")
@require_http_methods(["GET", "POST"])
def create(request, kind):
    if kind not in Entry.Kind.values:
        return HttpResponseBadRequest("Unknown transaction type.")
    bound = request.method == "POST"
    form = EntryForm(request.POST if bound else None, request.FILES if bound else None, kind=kind)
    lines = PurchaseLines(request.POST if bound else None, prefix="items") if kind == Entry.Kind.PURCHASE else None
    if bound:
        valid = form.is_valid()
        if lines is not None:
            valid = lines.is_valid() and valid
        if valid:
            d = form.cleaned_data
            rows = [f.cleaned_data for f in lines.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")] if lines is not None else []
            base = sum((r["taxable_amount"] for r in rows), ZERO) if rows else d["amount"]
            gst = sum((r["gst_amount"] for r in rows), ZERO)
            delivery = d.get("delivery") or ZERO
            total = base + gst + delivery
            if total <= ZERO or total >= Decimal("10000000000000000"):
                form.add_error(None, "Total must be positive and within the supported range.")
            else:
                try:
                    with transaction.atomic():
                        receipt = d.get("receipt")
                        entry = Entry.objects.create(
                            kind=kind, entry_date=d["entry_date"], description=d["description"], method=d["method"],
                            category=d.get("category", ""), supplier=d.get("supplier", ""), invoice_number=d.get("invoice_number", ""),
                            tax_period=d.get("tax_period", ""), reference=d.get("reference", ""), notes=d.get("notes", ""),
                            base_amount=base, purchase_gst=gst, delivery=delivery, total=total,
                            request_token=d["token"], recorded_by=request.user,
                            receipt=receipt[0] if receipt else None, receipt_name=receipt[1] if receipt else "",
                            receipt_type=receipt[2] if receipt else "")
                        FinancePurchaseLine.objects.bulk_create([
                            FinancePurchaseLine(entry=entry, product_name=r["product_name"], quantity=r["quantity"],
                                unit_price=r["unit_price"], gst_mode=r["gst_mode"],
                                gst_rate=r["gst_value"] if r["gst_mode"] == "rate" else None,
                                taxable_amount=r["taxable_amount"], gst_amount=r["gst_amount"], total=r["total"])
                            for r in rows])
                except IntegrityError:
                    existing = Entry.objects.filter(request_token=d["token"], recorded_by=request.user, kind=kind).first()
                    if existing:
                        messages.info(request, "This request was already recorded. No duplicate entry was added.")
                        return redirect("dashboard:finance_detail", pk=existing.pk)
                    form.add_error(None, "Could not save this entry. Reload the form and try again.")
                else:
                    messages.success(request, "Transaction recorded.")
                    return redirect("dashboard:finance_detail", pk=entry.pk)
    return render(request, "dashboard/business/finance_form.html", {
        "page_title": Entry.Kind(kind).label, "kind": kind, "form": form, "lines": lines,
    })


@finance_access()
@require_safe
def detail(request, pk):
    entry = get_object_or_404(Entry.objects.defer("receipt").prefetch_related("lines"), pk=pk)
    return render(request, "dashboard/business/finance_detail.html", {
        "page_title": "Transaction details", "entry": entry, "void_form": VoidForm(),
    })


@finance_access("change")
@require_POST
def void(request, pk):
    form = VoidForm(request.POST)
    if not form.is_valid():
        messages.error(request, "A correction reason is required (maximum 200 characters).")
        return redirect("dashboard:finance_detail", pk=pk)
    with transaction.atomic():
        entry = get_object_or_404(Entry.objects.select_for_update().defer("receipt"), pk=pk)
        if entry.voided_at is None:
            entry.voided_at = timezone.now()
            entry.voided_by = request.user
            entry.void_reason = form.cleaned_data["reason"]
            entry.save(update_fields=["voided_at", "voided_by", "void_reason"])
            messages.success(request, "Entry voided. Balance updated; record retained for audit.")
    return redirect("dashboard:finance_detail", pk=pk)


@finance_access()
@require_safe
def receipt(request, pk):
    entry = get_object_or_404(Entry, pk=pk)
    if not entry.receipt:
        from django.http import Http404
        raise Http404
    # Attachment only, no publicly served media URL.
    response = FileResponse(BytesIO(bytes(entry.receipt)), as_attachment=True,
                            filename=entry.receipt_name, content_type="application/octet-stream")
    response["X-Content-Type-Options"] = "nosniff"
    return response


def safe_csv(value):
    # Prevent spreadsheet formula execution for user-entered text.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    if isinstance(value, str) and value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


@finance_access()
@require_safe
def export(request):
    qs, _, _ = get_filters(request)
    if qs is None:
        return HttpResponseBadRequest("Invalid finance filter.")
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="Pocket3D-Finance.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    if request.GET.get("format") == "items":
        writer.writerow(["Entry ID", "Date", "Supplier", "Invoice", "Product", "Quantity", "Unit price", "Taxable amount", "GST mode", "GST rate", "GST amount", "Line total", "Status"])
        for line in FinancePurchaseLine.objects.filter(entry__in=qs).select_related("entry").defer("entry__receipt").iterator():
            e = line.entry
            writer.writerow(map(safe_csv, [e.pk, e.entry_date, e.supplier, e.invoice_number, line.product_name, line.quantity, line.unit_price, line.taxable_amount, line.gst_mode, line.gst_rate, line.gst_amount, line.total, "Voided" if e.voided_at else "Recorded"]))
    else:
        writer.writerow(["ID", "Date", "Type", "Description", "Category/source", "Method", "Supplier", "Invoice", "GST period", "Reference", "Base amount", "Purchase GST", "Delivery", "Total", "Cash movement", "Status", "Notes", "Void reason"])
        for e in qs.iterator():
            movement = ZERO if e.voided_at else e.total if e.kind == Entry.Kind.FUNDS else -e.total
            writer.writerow(map(safe_csv, [e.pk, e.entry_date, e.get_kind_display(), e.description, e.category, e.get_method_display(), e.supplier, e.invoice_number, e.tax_period, e.reference, e.base_amount, e.purchase_gst, e.delivery, e.total, movement, "Voided" if e.voided_at else "Recorded", e.notes, e.void_reason]))
    return response
