from decimal import Decimal
from functools import wraps

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q, Exists, OuterRef
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from apps.dashboard.decorators import studio_required
from .models import RetailPartner, WholesaleSupply, SupplyLine, PartnerRate
from .tracker import (authorize, catalog_choices, create_delivery, receive_shop_payment, supplied,
    summary, shop_rows, payment_history, has_shop_history, change_shop_lifecycle)
from .tracker_forms import ShopForm, DeliveryForm, DeliveryItems, ReceiptForm


def private(view):
    @never_cache
    @studio_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        authorize(request.user)
        return view(request, *args, **kwargs)
    return wrapped


def error(form, exc):
    form.add_error(None, "; ".join(exc.messages) if isinstance(exc, ValidationError) else "Data changed. Reload and try again.")


def page(queryset, number, size=25):
    return Paginator(queryset, size).get_page(number)


@private
@require_safe
def overview(request):
    query = request.GET.get("search", "").strip()[:120]
    status = request.GET.get("status", "active")
    if status not in ("active", "archived", "all"):
        status = "active"
    shops = RetailPartner.objects.annotate(
        saved_supplies=Exists(WholesaleSupply.objects.filter(partner_id=OuterRef("pk"))),
        saved_rates=Exists(PartnerRate.objects.filter(partner_id=OuterRef("pk"))),
    )
    if status != "all":
        shops = shops.filter(is_active=status == "active")
    if query:
        shops = shops.filter(Q(name__icontains=query) | Q(phone__icontains=query))
    paginated = page(shops, request.GET.get("page"))
    return render(request, "dashboard/business/tracker_home.html", {
        "page_title": "Shop Supply Tracker", "summary": summary(supplied()),
        "rows": shop_rows(list(paginated)), "page_obj": paginated, "search": query, "status": status,
        "has_archived": RetailPartner.objects.filter(is_active=False).exists(),
    })


@private
@require_http_methods(["GET", "POST"])
def shop_form(request, pk=None):
    authorize(request.user, "business_hub.change_retailpartner" if pk is not None else "business_hub.add_retailpartner")
    if request.method == "POST":
        with transaction.atomic():
            # Serialize edits with deletion, archive and supply creation.
            shop = get_object_or_404(RetailPartner.objects.select_for_update(), pk=pk) if pk is not None else None
            form = ShopForm(request.POST, instance=shop)
            if form.is_valid():
                shop = form.save()
                messages.success(request, "Shop saved.")
                return redirect("dashboard:tracker_shop", pk=shop.pk)
    else:
        shop = get_object_or_404(RetailPartner, pk=pk) if pk is not None else None
        form = ShopForm(instance=shop)
    return render(request, "dashboard/business/tracker_shop_form.html", {"page_title": "Edit shop" if pk is not None else "Add shop", "form": form})


@private
@require_http_methods(["GET", "POST"])
def shop(request, pk):
    partner = get_object_or_404(RetailPartner, pk=pk)
    receipt = ReceiptForm(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        authorize(request.user, "business_hub.add_supplypayment")
        if receipt.is_valid():
            data = receipt.cleaned_data
            try:
                receive_shop_payment(request.user, partner_id=partner.pk, amount=data["amount"], date=data["date"], token=data["token"])
            except (ValidationError, IntegrityError, RetailPartner.DoesNotExist) as exc:
                error(receipt, exc)
            else:
                messages.success(request, "Payment received recorded.")
                return redirect("dashboard:tracker_shop", pk=pk)
    records = supplied(partner.pk)
    line_page = page(SupplyLine.objects.filter(supply__in=records).select_related("supply")
        .order_by("-supply__supply_date", "-supply_id", "pk"), request.GET.get("page"))
    pay_page = page(payment_history(partner.pk), request.GET.get("payments"), 15)
    return render(request, "dashboard/business/tracker_shop.html", {
        "page_title": partner.name, "shop": partner, "summary": summary(records), "line_page": line_page,
        "pay_page": pay_page, "receipt": receipt, "has_history": has_shop_history(partner),
    })


@private
@require_http_methods(["GET", "POST"])
def new_delivery(request):
    authorize(request.user, "business_hub.add_wholesalesupply")
    initial = {}
    pk = request.GET.get("shop", "")
    if pk.isascii() and pk.isdigit() and len(pk) <= 18:
        initial["partner"] = int(pk)
    choices, prices = catalog_choices()
    form = DeliveryForm(request.POST if request.method == "POST" else None, initial=initial)
    items = DeliveryItems(request.POST if request.method == "POST" else None, prefix="items", form_kwargs={"choices": choices})
    if request.method == "POST":
        form_valid, items_valid = form.is_valid(), items.is_valid()
        if form_valid and items_valid:
            data = form.cleaned_data
            selected = [f.cleaned_data for f in items.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
            try:
                delivery = create_delivery(request.user, partner_id=data["partner"].pk, date=data["date"],
                    lines=selected, received_now=data["received_now"] or Decimal("0"), token=data["token"])
            except (ValidationError, IntegrityError, RetailPartner.DoesNotExist) as exc:
                error(form, exc)
            else:
                messages.success(request, "Products supplied saved.")
                return redirect("dashboard:tracker_shop", pk=delivery.partner_id)
    return render(request, "dashboard/business/tracker_delivery.html", {
        "page_title": "Record supply", "form": form, "items": items, "prices": prices,
    })


@private
@require_safe
def delivery_detail(request, pk):
    delivery = get_object_or_404(supplied(), pk=pk)
    return render(request, "dashboard/business/tracker_record.html", {
        "page_title": f"Supply #{delivery.pk}", "record": delivery, "lines": delivery.lines.all(),
        "summary": summary(supplied().filter(pk=pk)),
    })


@private
@require_http_methods(["GET", "POST"])
def shop_remove(request, pk):
    partner = get_object_or_404(RetailPartner, pk=pk)
    history = has_shop_history(partner)
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            result = change_shop_lifecycle(request.user, partner_id=pk, action=action)
        except (ValidationError, IntegrityError, ProtectedError) as exc:
            error_message = "; ".join(exc.messages) if isinstance(exc, ValidationError) else "This shop has linked records and cannot be deleted."
            messages.error(request, error_message)
            return redirect("dashboard:tracker_shop_remove", pk=pk)
        except RetailPartner.DoesNotExist:
            messages.error(request, "This shop no longer exists.")
            return redirect("dashboard:tracker_home")
        if result == "delete":
            messages.success(request, "Unused shop deleted.")
            return redirect("dashboard:tracker_home")
        if result == "archive":
            messages.success(request, "Shop archived. All supply and payment records are retained.")
            return redirect("dashboard:tracker_home")
        messages.success(request, "Shop reactivated.")
        return redirect("dashboard:tracker_shop", pk=pk)

    # The confirmation screen does not change anything.
    if history:
        authorize(request.user, "business_hub.change_retailpartner")
    else:
        authorize(request.user, "business_hub.delete_retailpartner")
    return render(request, "dashboard/business/tracker_shop_remove.html", {
        "page_title": "Archive shop" if history else "Delete shop",
        "shop": partner, "has_history": history, "summary": summary(supplied(pk)),
    })
