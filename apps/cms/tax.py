from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP

from .constants import (
    GstRegistrationStatus,
    ShippingTaxMode,
    TaxPricingMode,
    TaxRoundingMode,
)

ZERO = Decimal("0.00")
TWO_DP = Decimal("0.01")
HUNDRED = Decimal("100")


def q2(value):
    return Decimal(value).quantize(TWO_DP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class TaxLineBreakdown:
    product_id: int
    hsn_code: str
    gst_rate: Decimal
    post_coupon_amount: Decimal
    taxable_value: Decimal
    cgst_amount: Decimal
    sgst_amount: Decimal
    igst_amount: Decimal
    tax_amount: Decimal


@dataclass(frozen=True)
class TaxCalculationResult:
    tax_enabled: bool
    tax_pricing_mode: str
    seller_state: str
    place_of_supply: str
    is_interstate: bool | None
    seller_legal_name: str
    seller_gstin: str
    taxable_value: Decimal
    cgst_amount: Decimal
    sgst_amount: Decimal
    igst_amount: Decimal
    tax_amount: Decimal
    shipping_taxable_value: Decimal
    shipping_tax_amount: Decimal
    tax_added_to_total: Decimal
    lines: list = field(default_factory=list)


def disabled_tax_result(place_of_supply=""):
    return TaxCalculationResult(
        tax_enabled=False,
        tax_pricing_mode="",
        seller_state="",
        place_of_supply=place_of_supply or "",
        is_interstate=None,
        seller_legal_name="",
        seller_gstin="",
        taxable_value=ZERO,
        cgst_amount=ZERO,
        sgst_amount=ZERO,
        igst_amount=ZERO,
        tax_amount=ZERO,
        shipping_taxable_value=ZERO,
        shipping_tax_amount=ZERO,
        tax_added_to_total=ZERO,
        lines=[],
    )


def _split_tax_components(tax_amount, is_interstate):
    if tax_amount <= ZERO:
        return ZERO, ZERO, ZERO
    if is_interstate:
        return ZERO, ZERO, tax_amount
    cgst = q2(tax_amount / Decimal("2"))
    sgst = tax_amount - cgst
    return cgst, sgst, ZERO


def allocate_coupon_discount(line_amounts, coupon_discount):
    coupon_discount = q2(coupon_discount)
    total_before = sum(line_amounts, ZERO)
    if coupon_discount <= ZERO or total_before <= ZERO or not line_amounts:
        return [ZERO for _ in line_amounts]

    allocated = []
    remaining = coupon_discount
    last_idx = len(line_amounts) - 1
    for idx, amount in enumerate(line_amounts):
        if idx == last_idx:
            part = min(amount, remaining)
        else:
            part = q2(coupon_discount * amount / total_before)
            part = min(part, amount, remaining)
        allocated.append(part)
        remaining -= part
    return allocated


def _compute_tax_for_amount(amount, rate, pricing_mode, is_interstate):
    amount = q2(amount)
    rate = Decimal(rate or ZERO)
    if amount <= ZERO or rate <= ZERO:
        return amount, ZERO, ZERO, ZERO, ZERO
    if pricing_mode == TaxPricingMode.INCLUSIVE:
        divisor = Decimal("1") + (rate / HUNDRED)
        taxable = q2(amount / divisor)
        tax_amount = amount - taxable
    else:
        taxable = amount
        tax_amount = q2(taxable * rate / HUNDRED)
    cgst, sgst, igst = _split_tax_components(tax_amount, is_interstate)
    return taxable, cgst, sgst, igst, tax_amount


def calculate_order_tax(
    *,
    business_settings,
    items,
    coupon_discount=ZERO,
    shipping_charge=ZERO,
    place_of_supply="",
):
    if (
        business_settings is None
        or not business_settings.tax_enabled
        or not business_settings.tax_rules_confirmed
        or business_settings.gst_registration_status != GstRegistrationStatus.REGULAR
        or not business_settings.gstin
        or not business_settings.business_state
    ):
        return disabled_tax_result(place_of_supply=place_of_supply)

    seller_state = business_settings.business_state
    pos = (place_of_supply or "").strip().upper()
    is_interstate = None if not pos else (pos != seller_state)
    effective_interstate = bool(is_interstate)
    pricing_mode = business_settings.tax_pricing_mode or TaxPricingMode.EXCLUSIVE
    rounding_mode = business_settings.tax_rounding_mode or TaxRoundingMode.PER_LINE

    raw_line_totals = [q2(item.line_total) for item in items]
    discount_shares = allocate_coupon_discount(raw_line_totals, coupon_discount)

    line_breakdowns = []
    total_taxable = ZERO
    total_cgst = ZERO
    total_sgst = ZERO
    total_igst = ZERO
    total_tax = ZERO
    highest_rate = ZERO
    raw_component_tax_sum = ZERO

    for item, raw_total, disc in zip(items, raw_line_totals, discount_shares):
        post_coupon = max(ZERO, raw_total - disc)
        product = getattr(item, "product", None) or item.item.product
        rate = Decimal(product.gst_rate) if getattr(product, "gst_rate", None) is not None else ZERO
        hsn = getattr(product, "hsn_code", "") or ""
        if rate > highest_rate:
            highest_rate = rate

        if rounding_mode == TaxRoundingMode.COMPONENT and pricing_mode == TaxPricingMode.EXCLUSIVE and rate > ZERO:
            taxable = post_coupon
            raw_line_tax = taxable * rate / HUNDRED
            raw_component_tax_sum += raw_line_tax
            line_tax = q2(raw_line_tax)
            cgst, sgst, igst = _split_tax_components(line_tax, effective_interstate)
        else:
            taxable, cgst, sgst, igst, line_tax = _compute_tax_for_amount(
                post_coupon,
                rate,
                pricing_mode,
                effective_interstate,
            )

        total_taxable += taxable
        total_cgst += cgst
        total_sgst += sgst
        total_igst += igst
        total_tax += line_tax

        line_breakdowns.append(
            TaxLineBreakdown(
                product_id=product.pk,
                hsn_code=hsn,
                gst_rate=q2(rate),
                post_coupon_amount=post_coupon,
                taxable_value=taxable,
                cgst_amount=cgst,
                sgst_amount=sgst,
                igst_amount=igst,
                tax_amount=line_tax,
            )
        )

    if rounding_mode == TaxRoundingMode.COMPONENT and pricing_mode == TaxPricingMode.EXCLUSIVE and raw_component_tax_sum > ZERO:
        total_tax = q2(raw_component_tax_sum)
        total_cgst, total_sgst, total_igst = _split_tax_components(total_tax, effective_interstate)

    shipping_charge = q2(shipping_charge)
    ship_rate = ZERO
    if shipping_charge > ZERO:
        if business_settings.tax_shipping_mode == ShippingTaxMode.STANDARD_18:
            ship_rate = Decimal("18.00")
        elif business_settings.tax_shipping_mode == ShippingTaxMode.HIGHEST_ITEM:
            ship_rate = highest_rate

    if ship_rate > ZERO and shipping_charge > ZERO:
        ship_taxable, ship_cgst, ship_sgst, ship_igst, ship_tax = _compute_tax_for_amount(
            shipping_charge,
            ship_rate,
            pricing_mode,
            effective_interstate,
        )
        total_taxable += ship_taxable
        total_cgst += ship_cgst
        total_sgst += ship_sgst
        total_igst += ship_igst
        total_tax += ship_tax
    else:
        ship_taxable = ZERO
        ship_tax = ZERO

    tax_added_to_total = total_tax if pricing_mode == TaxPricingMode.EXCLUSIVE else ZERO

    return TaxCalculationResult(
        tax_enabled=True,
        tax_pricing_mode=pricing_mode,
        seller_state=seller_state,
        place_of_supply=pos,
        is_interstate=is_interstate,
        seller_legal_name=business_settings.legal_name.strip(),
        seller_gstin=business_settings.gstin,
        taxable_value=q2(total_taxable),
        cgst_amount=q2(total_cgst),
        sgst_amount=q2(total_sgst),
        igst_amount=q2(total_igst),
        tax_amount=q2(total_tax),
        shipping_taxable_value=q2(ship_taxable),
        shipping_tax_amount=q2(ship_tax),
        tax_added_to_total=q2(tax_added_to_total),
        lines=line_breakdowns,
    )
