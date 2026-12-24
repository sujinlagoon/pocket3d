from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.business_hub.models import CostProfile, CostRevision, PartnerRate, RetailPartner, WholesaleSupply, SupplyPayment
from apps.business_hub.services import save_cost_profile
from apps.business_hub.wholesale import create_supply, confirm_supply, record_payment, save_rate, suggested_rate, totals
from apps.catalog.constants import ProductStatus
from apps.catalog.models import Category, Product
from tests.test_phase232_wholesale_math import simple_inputs


class BusinessHubTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_superuser(email="hub-owner@example.com", password="TestPassword123!")
        cls.customer = get_user_model().objects.create_user(email="hub-customer@example.com")
        cls.staff = get_user_model().objects.create_user(email="hub-staff@example.com", is_staff=True, role="staff")
        category = Category.objects.create(name="Wholesale", slug="wholesale")
        cls.product = Product.objects.create(category=category, name="Ornament", slug="wholesale-ornament",
            sku="BH-ORNAMENT", price=Decimal("299"), stock_quantity=50, status=ProductStatus.ACTIVE)
        cls.other = Product.objects.create(category=category, name="Other product", slug="wholesale-other",
            sku="BH-OTHER", price=Decimal("399"), stock_quantity=10, status=ProductStatus.ACTIVE)
        cls.profile = save_cost_profile(product_id=cls.product.pk, variant_id=None,
            values=simple_inputs() | {"reviewed": True}, expected_revision=0, actor=cls.owner)
        cls.profile2 = save_cost_profile(product_id=cls.other.pk, variant_id=None,
            values=simple_inputs(30) | {"reviewed": True}, expected_revision=0, actor=cls.owner)
        cls.shop = RetailPartner.objects.create(name="Gift shop")
        cls.special = RetailPartner.objects.create(name="Known customer", kind="special")

    def line(self, quantity=10, rate=100, profile=None):
        return {"profile_id": (profile or self.profile).pk, "quantity": quantity, "unit_price": rate}

    def create(self, lines=None, status="supplied", delivery=0, partner=None, token=None):
        return create_supply(self.owner, partner_id=(partner or self.shop).pk, status=status,
            date=timezone.localdate(), delivery=Decimal(delivery), lines=lines or [self.line()],
            token=token or uuid4())

    def payment_payload(self, amount, token=None):
        return {"amount": Decimal(amount), "paid_on": timezone.localdate(), "method": "cash",
                "reference": "", "request_token": token or uuid4()}

    def test_tiers_special_customer_and_manual_rate(self):
        save_rate(self.owner, self.shop.pk, self.profile.pk, 1, Decimal("120"))
        save_rate(self.owner, self.shop.pk, self.profile.pk, 10, Decimal("100"))
        save_rate(self.owner, self.special.pk, self.profile.pk, 1, Decimal("85"))
        self.assertEqual(suggested_rate(self.shop.pk, self.profile.pk, 1), Decimal("120"))
        self.assertEqual(suggested_rate(self.shop.pk, self.profile.pk, 12), Decimal("100"))
        self.assertEqual(suggested_rate(self.special.pk, self.profile.pk, 12), Decimal("85"))
        self.assertEqual(self.create([self.line(rate=None)]).total_revenue, Decimal("1000"))
        self.assertEqual(self.create([self.line(rate=90)]).total_revenue, Decimal("900"))
        with self.assertRaises(ValidationError):
            save_rate(self.owner, self.shop.pk, self.profile.pk, 1, Decimal("79"))
        with self.assertRaises(ValidationError):
            self.create([self.line(rate=79)])

    def test_multiline_delivery_block_and_totals(self):
        rows = [self.line(quantity=1, rate=85), self.line(quantity=9, rate=35, profile=self.profile2)]
        supply = self.create(rows, delivery=50)
        self.assertEqual(supply.total_cost, Decimal("400"))
        self.assertEqual(supply.total_revenue, Decimal("400"))
        self.assertEqual(supply.lines.count(), 2)
        with self.assertRaises(ValidationError):
            self.create(rows, delivery=51)
        with self.assertRaises(ValidationError):
            self.create([self.line(), self.line()])
        self.assertEqual(WholesaleSupply.objects.count(), 1)

    def test_quote_rechecked_and_not_counted_as_revenue(self):
        quote = self.create([self.line(rate=90)], status="quote")
        self.assertEqual(totals(WholesaleSupply.objects.all())["revenue"], 0)
        with self.assertRaises(ValidationError):
            record_payment(self.owner, quote.pk, self.payment_payload(20))
        save_cost_profile(product_id=self.product.pk, variant_id=None,
            values=simple_inputs(95) | {"reviewed": True}, expected_revision=1, actor=self.owner)
        with self.assertRaises(ValidationError):
            confirm_supply(self.owner, quote.pk, timezone.localdate())
        quote.refresh_from_db()
        self.assertEqual(quote.status, "quote")
        self.assertEqual(quote.lines.first().line_cost, Decimal("800"))

    def test_confirm_and_partial_collection(self):
        quote = self.create(status="quote")
        confirm_supply(self.owner, quote.pk, timezone.localdate())
        with self.assertRaises(ValidationError):
            confirm_supply(self.owner, quote.pk, timezone.localdate())
        token = uuid4()
        record_payment(self.owner, quote.pk, self.payment_payload(250, token))
        with self.assertRaises(ValidationError):
            record_payment(self.owner, quote.pk, self.payment_payload(250, token))
        with self.assertRaises(ValidationError):
            record_payment(self.owner, quote.pk, self.payment_payload(751))
        record_payment(self.owner, quote.pk, self.payment_payload(750))
        summary = totals(WholesaleSupply.objects.all())
        self.assertEqual(summary["balance"], 0)
        self.assertEqual(summary["paid"], Decimal("1000"))
        self.assertEqual(summary["profit"], Decimal("200"))
        self.assertEqual(summary["quantity"], 10)
        self.assertEqual(SupplyPayment.objects.count(), 2)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 50)
        self.assertEqual(self.product.price, Decimal("299"))

    def test_history_survives_cost_change_and_repeat_submission(self):
        token = uuid4()
        supply = self.create(token=token)
        with self.assertRaises(ValidationError):
            self.create(token=token)
        save_cost_profile(product_id=self.product.pk, variant_id=None,
            values=simple_inputs(99) | {"reviewed": True}, expected_revision=1, actor=self.owner)
        supply.refresh_from_db()
        self.assertEqual(supply.total_cost, Decimal("800"))
        self.assertEqual(supply.lines.first().cost_revision, 1)

    def test_simple_ui_and_history(self):
        self.client.force_login(self.owner)
        url = reverse("dashboard:business_cost_detail", args=[self.product.pk])
        response = self.client.get(url)
        self.assertContains(response, "Total cost per piece")
        self.assertNotContains(response, 'name="material_rate_kg"')
        response = self.client.post(url, {"action": "save_simple", "unit_cost": 82,
            "setup_per_batch": 0, "batch_capacity": 1, "expected_revision": 1, "reviewed": "on"})
        self.assertEqual(response.status_code, 302)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.other_per_unit, Decimal("82"))
        self.assertEqual(CostRevision.objects.filter(profile=self.profile).count(), 2)

    def test_permissions_private_print_and_csrf(self):
        supply = self.create()
        url = reverse("dashboard:business_supply_print", args=[supply.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        for account in (self.customer, self.staff):
            self.client.force_login(account)
            self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.client.get(reverse("dashboard:business_hub")).status_code, 403)
        with self.assertRaises(PermissionDenied):
            create_supply(self.staff, partner_id=self.shop.pk, status="supplied", date=timezone.localdate(),
                delivery=0, lines=[self.line()], token=uuid4())
        self.client.force_login(self.owner)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertRegex(response.content.decode(), r"1,?000\.00")
        self.assertNotContains(response, "800.00")
        self.assertNotContains(response, "Private expense")
        self.assertIn("no-store", response["Cache-Control"])
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.owner)
        self.assertEqual(csrf.post(reverse("dashboard:business_supply", args=[supply.pk]), {"action": "payment"}).status_code, 403)

    def test_pages_and_real_form_submission(self):
        self.client.force_login(self.owner)
        for name, args in (("business_hub", []), ("business_partner", [self.shop.pk]),
                           ("business_supplies", []), ("business_supply_create", []), ("business_partner_add", [])):
            self.assertEqual(self.client.get(reverse("dashboard:" + name, args=args)).status_code, 200, name)
        response = self.client.post(reverse("dashboard:business_supply_create"), {
            "partner": self.shop.pk, "status": "supplied", "date": str(timezone.localdate()), "delivery": "0",
            "token": str(uuid4()), "lines-TOTAL_FORMS": 1, "lines-INITIAL_FORMS": 0,
            "lines-0-profile": self.profile.pk, "lines-0-quantity": 3, "lines-0-unit_price": "85",
        })
        self.assertEqual(response.status_code, 302)
        supply = WholesaleSupply.objects.get()
        self.assertEqual(self.client.get(reverse("dashboard:business_supply", args=[supply.pk])).status_code, 200)
        response = self.client.post(reverse("dashboard:business_supply", args=[supply.pk]), {
            "action": "payment", "request_token": str(uuid4()), "amount": "100",
            "paid_on": str(timezone.localdate()), "method": "upi", "reference": "",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(SupplyPayment.objects.get().amount, Decimal("100"))
