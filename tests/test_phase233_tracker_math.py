from decimal import Decimal
from unittest import TestCase
from apps.business_hub.tracker_math import line_total, allocate_receipt


class TrackerMathTests(TestCase):
    def test_manual_rate_and_quantity(self):
        self.assertEqual(line_total(10, "90.25"), (10, Decimal("90.25"), Decimal("902.50")))

    def test_invalid_line_values(self):
        for quantity, rate in [(0, 90), (100001, 90), (1.5, 90), (1, 0), (1, -1), (1, "NaN"), (1, "1.001")]:
            with self.subTest(quantity=quantity, rate=rate), self.assertRaises(ValueError):
                line_total(quantity, rate)

    def test_oldest_balance_allocation_exact(self):
        balances = [(1, Decimal("400")), (2, Decimal("700"))]
        self.assertEqual(allocate_receipt(balances, 500), [(1, Decimal("400")), (2, Decimal("100"))])
        self.assertEqual(allocate_receipt(balances, 1100), balances)

    def test_cannot_overrecord_receipts(self):
        for amount in (0, -1, 401, "1.001"):
            with self.assertRaises(ValueError):
                allocate_receipt([(1, Decimal("400"))], amount)

    def test_paid_records_skipped(self):
        self.assertEqual(allocate_receipt([(1, Decimal("0")), (2, Decimal("70"))], 50), [(2, Decimal("50"))])
