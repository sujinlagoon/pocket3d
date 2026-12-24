from decimal import Decimal
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .costing import estimate_cost, snapshot_inputs
from .models import CostProfile, PartnerRate, RetailPartner, WholesaleSupply, SupplyLine, SupplyPayment
from .wholesale_math import MAX_LINES, allocate_delivery, check_line

ZERO = Decimal("0")
HUB_PERMS = tuple("business_hub." + name for name in (
    "view_costprofile", "view_retailpartner", "view_partnerrate",
    "view_wholesalesupply", "view_supplypayment",
))


def authorize(actor, *extra):
    if not actor.is_authenticated or not actor.is_active or not actor.is_staff or not actor.has_perms(HUB_PERMS + tuple(extra)):
        raise PermissionDenied


def item_label(profile):
    if profile.variant_id:
        v = profile.variant
        return f"{v.product.name} — {v.sku}", v.sku
    return profile.product.name, profile.product.sku


def profiles_queryset():
    return CostProfile.objects.select_related("product", "variant__product")


def suggested_rate(partner_id, profile_id, quantity):
    return (PartnerRate.objects.filter(partner_id=partner_id, profile_id=profile_id,
            minimum_quantity__lte=quantity).order_by("-minimum_quantity").values_list("unit_price", flat=True).first())


def paid_amount(supply):
    return supply.payments.aggregate(total=Sum("amount"))["total"] or ZERO


def totals(supplies):
    supplied = supplies.filter(status=WholesaleSupply.Status.SUPPLIED, tracking_only=False)
    aggregate = supplied.aggregate(revenue=Sum("total_revenue"), cost=Sum("total_cost"))
    revenue, cost = aggregate["revenue"] or ZERO, aggregate["cost"] or ZERO
    paid = SupplyPayment.objects.filter(supply__in=supplied).aggregate(total=Sum("amount"))["total"] or ZERO
    quantity = SupplyLine.objects.filter(supply__in=supplied).aggregate(total=Sum("quantity"))["total"] or 0
    return {"revenue": revenue, "cost": cost, "paid": paid, "balance": revenue-paid, "profit": revenue-cost,
            "quantity": quantity, "supplied_count": supplied.count()}


@transaction.atomic
def save_rate(actor, partner_id, profile_id, quantity, price):
    authorize(actor)
    partner = RetailPartner.objects.select_for_update().get(pk=partner_id, is_active=True)
    profile = CostProfile.objects.select_for_update().get(pk=profile_id)
    try:
        check_line(profile.inputs(), quantity, price, ZERO)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    existing = PartnerRate.objects.filter(partner=partner, profile=profile, minimum_quantity=quantity).first()
    authorize(actor, "business_hub.change_partnerrate" if existing else "business_hub.add_partnerrate")
    rate = existing or PartnerRate(partner=partner, profile=profile, minimum_quantity=quantity)
    rate.unit_price = price
    rate.full_clean()
    rate.save()
    return rate


def _prepare(partner, lines, delivery, *, allow_suggestion):
    """Recompute all prices and cost floors on the server, under profile locks."""
    if not 1 <= len(lines) <= MAX_LINES:
        raise ValidationError("Choose between 1 and 30 products.")
    ids = [line["profile_id"] for line in lines]
    if len(set(ids)) != len(ids):
        raise ValidationError("Use one line per product/variant; combine quantities.")
    # Avoid nullable outer joins in SELECT FOR UPDATE (not portable).
    locked = {p.pk: p for p in CostProfile.objects.select_for_update().filter(pk__in=ids).order_by("pk")}
    if len(locked) != len(ids):
        raise ValidationError("A selected product cost profile is no longer available.")
    try:
        allocations = allocate_delivery([line["quantity"] for line in lines], delivery)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    prepared = []
    for line, share in zip(lines, allocations):
        profile = locked[line["profile_id"]]
        label, sku = item_label(profile)
        rate = line.get("unit_price")
        if rate is None and allow_suggestion:
            rate = suggested_rate(partner.pk, profile.pk, line["quantity"])
        if rate is None:
            raise ValidationError(f"{label}: enter a selling rate or configure a shop rate.")
        try:
            result = check_line(profile.inputs(), line["quantity"], rate, share)
        except ValueError as exc:
            raise ValidationError(f"{label}: {exc}") from exc
        prepared.append(dict(profile=profile, item_name=label, sku=sku, quantity=result.quantity,
            unit_price=result.proposed_unit_price, line_revenue=result.proposed_revenue, line_cost=result.total_cost,
            cost_revision=profile.revision, cost_snapshot={"inputs": snapshot_inputs(profile.inputs()), "delivery": str(share)}))
    return prepared


def _store_lines(supply, prepared):
    SupplyLine.objects.bulk_create([SupplyLine(supply=supply, **line) for line in prepared])
    supply.total_revenue = sum((line["line_revenue"] for line in prepared), ZERO)
    supply.total_cost = sum((line["line_cost"] for line in prepared), ZERO)
    supply.save(update_fields=["total_revenue", "total_cost", "status", "supply_date", "updated_at"])


@transaction.atomic
def create_supply(actor, *, partner_id, status, date, delivery, lines, token):
    authorize(actor, "business_hub.add_wholesalesupply")
    if status not in WholesaleSupply.Status.values:
        raise ValidationError("Choose quotation or supplied.")
    partner = RetailPartner.objects.select_for_update().get(pk=partner_id, is_active=True)
    if WholesaleSupply.objects.filter(request_token=token).exists():
        raise ValidationError("This form was already submitted. Open the supply list.")
    if status == WholesaleSupply.Status.SUPPLIED and (date is None or date > timezone.localdate()):
        raise ValidationError("Enter the actual supply date (not a future date).")
    prepared = _prepare(partner, lines, delivery, allow_suggestion=True)
    supply = WholesaleSupply.objects.create(partner=partner, status=status, request_token=token,
        partner_name=partner.name, partner_contact=partner.contact_name, partner_phone=partner.phone,
        partner_address=partner.address, supply_date=date if status == WholesaleSupply.Status.SUPPLIED else None,
        delivery_expense=delivery, created_by=actor)
    _store_lines(supply, prepared)
    return supply


@transaction.atomic
def confirm_supply(actor, supply_id, date):
    authorize(actor, "business_hub.change_wholesalesupply")
    if date is None or date > timezone.localdate():
        raise ValidationError("Enter the actual supply date (not a future date).")
    # Match creation/rate edits: partner lock first, then document, then cost profiles.
    partner_id = WholesaleSupply.objects.values_list("partner_id", flat=True).get(pk=supply_id)
    partner = RetailPartner.objects.select_for_update().get(pk=partner_id, is_active=True)
    supply = WholesaleSupply.objects.select_for_update().get(pk=supply_id, partner=partner)
    if supply.status != WholesaleSupply.Status.QUOTE:
        raise ValidationError("This quotation was already marked supplied.")
    original = list(supply.lines.all())
    lines = [{"profile_id": line.profile_id, "quantity": line.quantity, "unit_price": line.unit_price}
             for line in original]
    if any(not line["profile_id"] for line in lines):
        raise ValidationError("A quoted product was removed. Create a fresh quotation.")
    prepared = _prepare(partner, lines, supply.delivery_expense, allow_suggestion=False)
    # Keep customer-visible quoted names/SKUs even if the catalog was renamed.
    for old, updated in zip(original, prepared):
        updated["item_name"], updated["sku"] = old.item_name, old.sku
    supply.lines.all().delete()
    supply.status, supply.supply_date = WholesaleSupply.Status.SUPPLIED, date
    _store_lines(supply, prepared)
    return supply


@transaction.atomic
def record_payment(actor, supply_id, values):
    authorize(actor, "business_hub.add_supplypayment")
    supply = WholesaleSupply.objects.select_for_update().get(pk=supply_id)
    if supply.status != WholesaleSupply.Status.SUPPLIED or supply.tracking_only:
        raise ValidationError("Use the Shop Supply Tracker for tracker deliveries.")
    if SupplyPayment.objects.filter(request_token=values["request_token"]).exists():
        raise ValidationError("This payment was already recorded.")
    amount = values["amount"]
    if amount <= ZERO or amount > supply.total_revenue - paid_amount(supply):
        raise ValidationError("Payment must be positive and cannot exceed the unpaid balance.")
    if values["paid_on"] < supply.supply_date or values["paid_on"] > timezone.localdate():
        raise ValidationError("Choose a date between the supply date and today.")
    payment = SupplyPayment(supply=supply, recorded_by=actor, **values)
    payment.full_clean()
    payment.save()
    return payment
