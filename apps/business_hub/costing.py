"""Pure Decimal costing engine. All amounts are INR, before collected tax."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_CEILING, localcontext

ZERO = Decimal("0")
PAISA = Decimal("0.01")
HUNDRED = Decimal("100")
MAX_AMOUNT = Decimal("99999999.99")
MAX_QUANTITY = 100000
MAX_PERCENT = Decimal("95.00")

DECIMAL_FIELDS = (
    "material_grams", "material_rate_kg", "print_minutes", "power_watts",
    "electricity_rate_kwh", "machine_rate_hour", "labor_minutes", "labor_rate_hour",
    "finishing_per_unit", "packaging_per_unit", "overhead_per_unit",
    "other_per_unit", "failure_pct", "setup_per_batch", "target_margin_pct",
)
PARAMETERS = (*DECIMAL_FIELDS, "batch_capacity")
PERCENT_FIELDS = ("failure_pct", "target_margin_pct")


def nonnegative_decimal(value, label, maximum=MAX_AMOUNT):
    if isinstance(value, bool):
        raise ValueError(f"{label}: enter a valid number.")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f"{label}: enter a valid number.") from None
    if not amount.is_finite() or amount < ZERO or amount > maximum:
        raise ValueError(f"{label}: number outside the allowed range.")
    if amount != amount.quantize(PAISA):
        raise ValueError(f"{label}: at most two decimal places are allowed.")
    return amount


def positive_int(value, label):
    if isinstance(value, bool):
        raise ValueError(f"{label}: enter a whole number.")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f"{label}: enter a whole number.") from None
    if not number.is_finite() or number != number.to_integral_value() or not 1 <= number <= MAX_QUANTITY:
        raise ValueError(f"{label}: enter a whole number between 1 and {MAX_QUANTITY}.")
    return int(number)


def validate_inputs(inputs):
    clean = {name: nonnegative_decimal(inputs.get(name), name.replace("_", " "),
             MAX_PERCENT if name in PERCENT_FIELDS else MAX_AMOUNT) for name in DECIMAL_FIELDS}
    clean["batch_capacity"] = positive_int(inputs.get("batch_capacity"), "Batch capacity")
    return clean


def ceil_money(value):
    """Conservative rounding: do not round the floor down."""
    return value.quantize(PAISA, rounding=ROUND_CEILING)


@dataclass(frozen=True)
class CostEstimate:
    quantity: int
    batches: int
    breakdown: dict
    total_cost: Decimal
    minimum_unit_price: Decimal
    recommended_unit_price: Decimal
    proposed_unit_price: Decimal | None
    proposed_revenue: Decimal | None
    estimated_profit: Decimal | None
    price_status: str


def estimate_cost(inputs, quantity, *, delivery=ZERO, extra_order_cost=ZERO, proposed_unit_price=None):
    """Estimate good units, with expected full failed-print consumption.

    Failure rate applies only to filament, electricity and machine time.
    Labour, finishing, packing and overhead are per accepted unit.
    Setup is incurred once per production batch; delivery and extra costs
    are this line's allocated share of the order, never repeated per unit.
    Round each line expense upwards to paisa and sum; round minimum unit
    price upwards as well. Margin target is profit / sales, not markup.
    """
    values = validate_inputs(inputs)
    q = positive_int(quantity, "Quantity")
    delivery = nonnegative_decimal(delivery, "Allocated delivery")
    extra = nonnegative_decimal(extra_order_cost, "Extra allocated order cost")
    rate = None if proposed_unit_price is None else nonnegative_decimal(proposed_unit_price, "Proposed unit price")
    v = values
    batches = (q + v["batch_capacity"] - 1) // v["batch_capacity"]
    with localcontext() as ctx:
        ctx.prec = 50
        attempts = Decimal(q) / (Decimal(1) - v["failure_pct"] / HUNDRED)
        hours = v["print_minutes"] / Decimal(60)
        lines = {
            "Filament (including failed prints)": v["material_grams"] / Decimal(1000) * v["material_rate_kg"] * attempts,
            "Electricity (including failed prints)": v["power_watts"] / Decimal(1000) * hours * v["electricity_rate_kwh"] * attempts,
            "Machine wear and maintenance": hours * v["machine_rate_hour"] * attempts,
            "Labour per accepted unit": v["labor_minutes"] / Decimal(60) * v["labor_rate_hour"] * q,
            "Finishing": v["finishing_per_unit"] * q,
            "Packaging": v["packaging_per_unit"] * q,
            "Allocated overhead": v["overhead_per_unit"] * q,
            "Other per-unit expense": v["other_per_unit"] * q,
            "Batch setup": v["setup_per_batch"] * batches,
            "Allocated delivery": delivery,
            "Extra allocated order expense": extra,
        }
        breakdown = {key: ceil_money(value) for key, value in lines.items()}
        total = sum(breakdown.values(), ZERO)
        floor = ceil_money(total / Decimal(q))
        recommended = ceil_money(total / Decimal(q) / (Decimal(1) - v["target_margin_pct"] / HUNDRED))
        revenue = rate * q if rate is not None else None
        profit = revenue - total if revenue is not None else None
        status = "not_entered"
        if rate is not None:
            status = "below_cost" if rate < floor else "low_margin" if rate < recommended else "recommended"
        return CostEstimate(q, batches, breakdown, total, floor, recommended, rate, revenue, profit, status)


def validate_profile(inputs):
    clean = validate_inputs(inputs)
    if estimate_cost(clean, 1).total_cost <= ZERO:
        raise ValueError("Enter the actual production expenses; a zero-cost profile cannot be saved.")
    return clean


def snapshot_inputs(inputs):
    values = validate_inputs(inputs)
    return {name: str(value) if isinstance(value, Decimal) else value for name, value in values.items()}
