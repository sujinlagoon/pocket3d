from decimal import Decimal as D
from unittest import TestCase

from apps.business_hub.costing import (
    DECIMAL_FIELDS, estimate_cost, snapshot_inputs, validate_profile,
)


def example_inputs(**overrides):
    inputs = dict.fromkeys(DECIMAL_FIELDS, 0)
    inputs.update(material_grams=40, material_rate_kg=1000, print_minutes=60,
                  power_watts=100, electricity_rate_kwh=10, machine_rate_hour=9,
                  labor_minutes=30, labor_rate_hour=20, finishing_per_unit=5,
                  packaging_per_unit=5, overhead_per_unit=5, other_per_unit=5,
                  setup_per_batch=100, batch_capacity=100, target_margin_pct=20)
    inputs.update(overrides)
    return inputs


class CostEngineTests(TestCase):
    def test_quantity_and_margin(self):
        one = estimate_cost(example_inputs(), 1)
        ten = estimate_cost(example_inputs(), 10)
        self.assertEqual(one.minimum_unit_price, D("180"))
        self.assertEqual(ten.total_cost, D("900"))
        self.assertEqual(ten.minimum_unit_price, D("90"))
        self.assertEqual(ten.recommended_unit_price, D("112.50"))

    def test_allocated_expenses_once_per_line(self):
        result = estimate_cost(example_inputs(), 10, delivery=60, extra_order_cost=10)
        self.assertEqual(result.total_cost, D("970"))
        self.assertEqual(result.minimum_unit_price, D("97"))

    def test_batch_round_up(self):
        result = estimate_cost(example_inputs(), 101)
        self.assertEqual(result.batches, 2)
        self.assertEqual(result.total_cost, D("8280"))

    def test_failure_model(self):
        result = estimate_cost(example_inputs(failure_pct=20, setup_per_batch=0), 1)
        self.assertEqual(result.total_cost, D("92.50"))

    def test_negotiation_and_exact_floor(self):
        for rate, status, profit in [(0, "below_cost", -900), (89.99, "below_cost", D("-0.10")),
                                     (90, "low_margin", 0), (112.50, "recommended", 225)]:
            result = estimate_cost(example_inputs(), 10, proposed_unit_price=rate)
            self.assertEqual(result.price_status, status)
            self.assertEqual(result.estimated_profit, D(profit))

    def test_conservative_paisa_rounding(self):
        result = estimate_cost(example_inputs(), 3)
        self.assertEqual(result.minimum_unit_price, D("113.34"))
        self.assertGreaterEqual(result.minimum_unit_price * 3, result.total_cost)

    def test_invalid_numbers(self):
        for changes in ({"failure_pct": 100}, {"target_margin_pct": 96}, {"setup_per_batch": -1},
                        {"material_grams": "NaN"}, {"material_rate_kg": "Infinity"},
                        {"packaging_per_unit": "0.001"}, {"batch_capacity": 0}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                estimate_cost(example_inputs(**changes), 1)
        for qty in (0, -1, 100001, 1.5, True, "NaN"):
            with self.subTest(qty=qty), self.assertRaises(ValueError):
                estimate_cost(example_inputs(), qty)

    def test_zero_profile_and_json_snapshot(self):
        with self.assertRaises(ValueError):
            validate_profile(dict.fromkeys(DECIMAL_FIELDS, 0) | {"batch_capacity": 1})
        snapshot = snapshot_inputs(example_inputs())
        self.assertEqual(snapshot["material_rate_kg"], "1000")
        self.assertEqual(estimate_cost(snapshot, 10).total_cost, D("900"))
