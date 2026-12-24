from decimal import Decimal
from unittest import TestCase
from apps.business_hub.costing import PARAMETERS
from apps.business_hub.wholesale_math import allocate_delivery, check_line


def simple_inputs(cost=80, setup=0, capacity=1):
    return dict.fromkeys(PARAMETERS, 0) | {
        "other_per_unit": cost, "setup_per_batch": setup, "batch_capacity": capacity,
    }


class WholesaleMathTests(TestCase):
    def test_allocation_preserves_paisa(self):
        parts = allocate_delivery([1, 1, 1], Decimal("10.00"))
        self.assertEqual(parts, [Decimal("3.33"), Decimal("3.33"), Decimal("3.34")])

    def test_allocation_weighted_by_quantity(self):
        self.assertEqual(allocate_delivery([1, 9], 50), [Decimal("5"), Decimal("45")])

    def test_cost_floor_hard_block_and_exact_floor(self):
        with self.assertRaisesRegex(ValueError, "below private minimum"):
            check_line(simple_inputs(), 10, Decimal("79.99"), 0)
        self.assertEqual(check_line(simple_inputs(), 10, 80, 0).estimated_profit, 0)

    def test_delivery_and_batch_cost_in_floor(self):
        with self.assertRaises(ValueError):
            check_line(simple_inputs(80, 100, 10), 10, 90, 1)
        result = check_line(simple_inputs(80, 100, 10), 10, 95, 50)
        self.assertEqual(result.minimum_unit_price, Decimal("95.00"))
        self.assertEqual(result.total_cost, Decimal("950.00"))

    def test_zero_or_invalid_prices(self):
        for price in (0, -1, "NaN", "0.005"):
            with self.subTest(price=price), self.assertRaises(ValueError):
                check_line(simple_inputs(), 1, price, 0)
        with self.assertRaises(ValueError):
            check_line(simple_inputs(0), 1, 10, 0)

    def test_invalid_delivery_or_line_count(self):
        for quantities, delivery in (([], 0), ([1]*31, 0), ([0], 0), ([1], -1)):
            with self.assertRaises(ValueError):
                allocate_delivery(quantities, delivery)
