"""Actual supply and receipt tracking. Does not change online stock or prices."""
from collections import defaultdict
from decimal import Decimal
from uuid import uuid4

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.catalog.constants import ProductStatus
from apps.catalog.models import Product, ProductVariant
from .models import RetailPartner, WholesaleSupply, SupplyLine, SupplyPayment
from .tracker_math import ZERO, MAX_RECEIPT, MAX_LINES, line_total, allocate_receipt
from .costing import nonnegative_decimal

VIEW_PERMS = (
    "business_hub.view_retailpartner", "business_hub.view_wholesalesupply",
    "business_hub.view_supplypayment",
)


def authorize(actor, *extra):
    if not actor.is_authenticated or not actor.is_active or not actor.is_staff or not actor.has_perms(VIEW_PERMS + tuple(extra)):
        raise PermissionDenied


def active_products():
    return Product.objects.exclude(status=ProductStatus.ARCHIVED)


def catalog_choices():
    """Reuse catalog display prices. No costing profile required."""
    products = list(active_products().order_by("name", "pk"))
    variants = ProductVariant.objects.filter(product_id__in=[p.pk for p in products],
        is_active=True).select_related("product").order_by("product__name", "sku")
    choices, prices = [("", "Select product")], {}
    for p in products:
        key = f"p:{p.pk}"
        choices.append((key, f"{p.name} — {p.sku}"))
        prices[key] = str(p.effective_price)
    for v in variants:
        key = f"v:{v.pk}"
        choices.append((key, f"{v.product.name} — {v.sku}"))
        prices[key] = str(v.effective_price)
    return choices, prices


def _parse_key(key):
    kind, sep, pk = str(key).partition(":")
    if not sep or kind not in {"p", "v"} or not pk.isascii() or not pk.isdigit() or len(pk) > 18 or int(pk) <= 0:
        raise ValidationError("Choose a valid product.")
    return kind, int(pk)


def _prepare_lines(lines):
    if not 1 <= len(lines) <= MAX_LINES:
        raise ValidationError("Choose between 1 and 30 products.")
    keys = [_parse_key(line["item"]) for line in lines]
    if len(set(keys)) != len(keys):
        raise ValidationError("Combine repeated products into one line.")
    vid = [pk for kind, pk in keys if kind == "v"]
    vp = dict(ProductVariant.objects.filter(pk__in=vid, is_active=True).values_list("pk", "product_id"))
    if len(vp) != len(vid):
        raise ValidationError("A selected variant is no longer available.")
    pid = set(vp.values()) | {pk for kind, pk in keys if kind == "p"}
    # Parent first, then variant: same lock order as existing catalog operations.
    products = {p.pk: p for p in active_products().select_for_update().filter(pk__in=pid).order_by("pk")}
    variants = {v.pk: v for v in ProductVariant.objects.select_for_update().filter(pk__in=vid, is_active=True).order_by("pk")}
    if len(products) != len(pid) or len(variants) != len(vid):
        raise ValidationError("A selected product is no longer available.")
    prepared = []
    for (kind, pk), data in zip(keys, lines):
        variant = variants[pk] if kind == "v" else None
        if variant and variant.product_id not in products:
            raise ValidationError("A variant changed. Reload the form.")
        product = products[variant.product_id] if variant else products[pk]
        default = variant.price_override if variant and variant.price_override is not None else product.effective_price
        try:
            qty, price, amount = line_total(data["quantity"], default if data.get("unit_price") is None else data["unit_price"])
        except ValueError as exc:
            raise ValidationError(f"{product.name}: {exc}") from exc
        sku = variant.sku if variant else product.sku
        prepared.append(dict(product=product, variant=variant, item_name=f"{product.name} — {sku}" if variant else product.name,
            sku=sku, quantity=qty, unit_price=price, line_revenue=amount, line_cost=ZERO,
            cost_revision=0, cost_snapshot={"tracking_only": True}))
    return prepared


def supplied(partner_id=None):
    qs = WholesaleSupply.objects.filter(status=WholesaleSupply.Status.SUPPLIED)
    return qs.filter(partner_id=partner_id) if partner_id is not None else qs


def summary(records):
    revenue = records.aggregate(total=Sum("total_revenue"))["total"] or ZERO
    received = SupplyPayment.objects.filter(supply__in=records).aggregate(total=Sum("amount"))["total"] or ZERO
    return {"sales": revenue, "received": received, "pending": revenue-received}


def shop_rows(partners):
    ids = [p.pk for p in partners]
    records = supplied().filter(partner_id__in=ids)
    sales = {r["partner_id"]: r["total"] for r in records.values("partner_id").annotate(total=Sum("total_revenue"))}
    received = {r["supply__partner_id"]: r["total"] for r in SupplyPayment.objects.filter(supply__in=records)
                .values("supply__partner_id").annotate(total=Sum("amount"))}
    return [(p, sales.get(p.pk, ZERO), received.get(p.pk, ZERO),
        sales.get(p.pk, ZERO)-received.get(p.pk, ZERO)) for p in partners]


def payment_history(partner_id):
    """One received amount per receipt, including allocations across deliveries."""
    from django.db.models.functions import Coalesce
    return (SupplyPayment.objects.filter(supply__partner_id=partner_id, supply__status=WholesaleSupply.Status.SUPPLIED)
        .annotate(receipt=Coalesce("receipt_group", "request_token"))
        .values("receipt", "paid_on").annotate(amount=Sum("amount")).order_by("-paid_on", "-receipt"))


def _checked_date(date):
    if date is None or date > timezone.localdate():
        raise ValidationError("Select a date no later than today.")


@transaction.atomic
def create_delivery(actor, *, partner_id, date, lines, received_now, token):
    authorize(actor, "business_hub.add_wholesalesupply")
    _checked_date(date)
    partner = RetailPartner.objects.select_for_update().get(pk=partner_id, is_active=True)
    if WholesaleSupply.objects.filter(request_token=token).exists():
        raise ValidationError("This delivery was already saved.")
    prepared = _prepare_lines(lines)
    amount = sum((line["line_revenue"] for line in prepared), ZERO)
    try:
        received = nonnegative_decimal(received_now, "Received now", MAX_RECEIPT)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    if received > amount:
        raise ValidationError("Received amount cannot exceed this delivery's total.")
    if received:
        authorize(actor, "business_hub.add_supplypayment")
    delivery = WholesaleSupply.objects.create(
        partner=partner, status=WholesaleSupply.Status.SUPPLIED, tracking_only=True, request_token=token,
        partner_name=partner.name, partner_contact=partner.contact_name, partner_phone=partner.phone,
        partner_address=partner.address, supply_date=date, total_revenue=amount, total_cost=ZERO, created_by=actor)
    SupplyLine.objects.bulk_create([SupplyLine(supply=delivery, **line) for line in prepared])
    if received:
        # Initial amount represents payment received now, even for a back-dated delivery.
        receipt = uuid4()
        SupplyPayment.objects.create(supply=delivery, amount=received, paid_on=timezone.localdate(),
            method="other", recorded_by=actor, receipt_group=receipt, request_token=receipt)
    return delivery


@transaction.atomic
def receive_shop_payment(actor, *, partner_id, amount, date, token):
    authorize(actor, "business_hub.add_supplypayment")
    _checked_date(date)
    # Inactive shops can still settle outstanding balances.
    partner = RetailPartner.objects.select_for_update().get(pk=partner_id)
    if SupplyPayment.objects.filter(request_token=token).exists():
        raise ValidationError("This payment was already recorded.")
    # Allocate against supplied, not quoted, documents. Lock every eligible record
    # so concurrent payments cannot overpay. Oldest supplied goods paid first.
    records = list(supplied(partner.pk).filter(supply_date__lte=date).select_for_update().order_by("supply_date", "pk"))
    payments = {r["supply_id"]: r["paid"] for r in SupplyPayment.objects.filter(supply__in=records)
        .values("supply_id").annotate(paid=Sum("amount"))}
    balances = [(r.pk, r.total_revenue-payments.get(r.pk, ZERO)) for r in records]
    try:
        allocated = allocate_receipt(balances, amount)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    SupplyPayment.objects.bulk_create([
        SupplyPayment(supply_id=pk, amount=value, paid_on=date, method="other",
            recorded_by=actor, request_token=token if index == 0 else uuid4(), receipt_group=token)
        for index, (pk, value) in enumerate(allocated)
    ])
    return allocated


def has_shop_history(partner):
    """Protect supplied goods, quotations, receipts and configured legacy rates."""
    return partner.supplies.exists() or partner.rates.exists()


@transaction.atomic
def change_shop_lifecycle(actor, *, partner_id, action):
    """Delete an unused shop only; archive/reactivate is reversible."""
    if action not in ("delete", "archive", "reactivate"):
        raise ValidationError("Unknown shop action.")
    authorize(actor, "business_hub.delete_retailpartner" if action == "delete" else "business_hub.change_retailpartner")
    partner = RetailPartner.objects.select_for_update().get(pk=partner_id)
    if action == "delete":
        # The same parent row is locked when creating deliveries or legacy rates.
        # A final history check happens at POST time, not only at confirmation GET.
        if has_shop_history(partner):
            raise ValidationError("This shop has saved records. Archive it to keep its history.")
        partner.delete()
    else:
        partner.is_active = action == "reactivate"
        partner.save(update_fields=["is_active", "updated_at"])
    return action
