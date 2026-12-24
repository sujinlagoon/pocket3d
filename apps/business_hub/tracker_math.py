"""Money calculations for actual shop deliveries, without cost assumptions."""
from decimal import Decimal
from .costing import nonnegative_decimal, positive_int

ZERO = Decimal("0")
MAX_RECEIPT = Decimal("99999999999999999999999999.99")
MAX_LINES = 30


def line_total(quantity, rate):
    quantity = positive_int(quantity, "Quantity")
    rate = nonnegative_decimal(rate, "Agreed price")
    if rate <= ZERO:
        raise ValueError("Enter a positive agreed price.")
    return quantity, rate, rate * quantity


def allocate_receipt(balances, amount):
    amount = nonnegative_decimal(amount, "Received amount", MAX_RECEIPT)
    if amount <= ZERO:
        raise ValueError("Enter a positive received amount.")
    if any(balance < ZERO for _, balance in balances):
        raise ValueError("A previous supply has an invalid balance. Review it first.")
    if amount > sum((balance for _, balance in balances), ZERO):
        raise ValueError("Received amount cannot exceed the pending balance.")
    remaining = amount
    result = []
    for key, balance in balances:
        applied = min(remaining, balance)
        if applied > ZERO:
            result.append((key, applied))
            remaining -= applied
        if remaining == ZERO:
            break
    return result
