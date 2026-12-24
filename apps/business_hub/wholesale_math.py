"""Small pure helpers shared by the private wholesale service and tests."""
from decimal import Decimal, ROUND_DOWN
from .costing import nonnegative_decimal, positive_int, estimate_cost

MAX_LINES = 30


def allocate_delivery(quantities, delivery):
    """Allocate every paisa exactly once, proportional to good unit count."""
    qs = [positive_int(q, "Quantity") for q in quantities]
    if not qs or len(qs) > MAX_LINES:
        raise ValueError("Choose between 1 and 30 products.")
    delivery = nonnegative_decimal(delivery, "Delivery expense")
    total = sum(qs)
    allocations = [
        (delivery * q / total).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
        for q in qs
    ]
    allocations[-1] += delivery - sum(allocations, Decimal("0"))
    return allocations


def check_line(inputs, quantity, rate, delivery):
    rate = nonnegative_decimal(rate, "Selling rate")
    if rate <= 0:
        raise ValueError("Enter a positive selling rate.")
    result = estimate_cost(inputs, quantity, delivery=delivery, proposed_unit_price=rate)
    if result.total_cost <= 0:
        raise ValueError("Configure the actual product cost first.")
    if result.price_status == "below_cost":
        raise ValueError(f"Rate is below private minimum ₹{result.minimum_unit_price:.2f}.")
    return result
