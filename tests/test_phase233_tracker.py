from decimal import Decimal
from datetime import timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.business_hub.models import CostProfile, RetailPartner, WholesaleSupply, SupplyLine, SupplyPayment
from apps.business_hub.tracker import create_delivery, receive_shop_payment, summary, supplied, payment_history
from apps.catalog.constants import ProductStatus
from apps.catalog.models import Category, Product, ProductVariant


class ShopTrackerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.owner = users.create_superuser(email="tracker-owner@example.com", password="TestPassword123!")
        cls.customer = users.create_user(email="tracker-customer@example.com")
        cls.staff = users.create_user(email="tracker-staff@example.com", role="staff", is_staff=True)
        cls.viewer = users.create_user(email="tracker-viewer@example.com", role="staff", is_staff=True)
        cls.viewer.user_permissions.add(*Permission.objects.filter(content_type__app_label="business_hub",
            codename__in=["view_retailpartner", "view_wholesalesupply", "view_supplypayment"]))
        cls.shop = RetailPartner.objects.create(name="Gift Shop")
        cls.other_shop = RetailPartner.objects.create(name="Fancy Shop")
        cat = Category.objects.create(name="Tracker category", slug="tracker-category")
        cls.product = Product.objects.create(category=cat, name="Keychain", slug="tracker-keychain",
            sku="TRACKER-001", price=Decimal("150"), stock_quantity=20, status=ProductStatus.ACTIVE)
        cls.variant = ProductVariant.objects.create(product=cls.product, sku="TRACKER-RED", color="Red",
            price_override=Decimal("175"), stock_quantity=5)

    def delivery(self, qty=10, rate=90, received=0, token=None, date=None):
        return create_delivery(self.owner, partner_id=self.shop.pk, date=date or timezone.localdate(),
            lines=[{"item": f"p:{self.product.pk}", "quantity": qty, "unit_price": rate}],
            received_now=received, token=token or uuid4())

    def test_unconfigured_product_and_initial_payment(self):
        self.assertFalse(CostProfile.objects.exists())
        record = self.delivery(received=500)
        self.assertTrue(record.tracking_only)
        self.assertEqual(record.total_revenue, 900)
        self.assertEqual(record.lines.get().product_id, self.product.pk)
        self.assertEqual(summary(supplied(self.shop.pk)), {"sales": 900, "received": 500, "pending": 400})
        self.product.refresh_from_db()
        self.assertEqual(self.product.price, Decimal("150"))
        self.assertEqual(self.product.stock_quantity, 20)
        self.assertFalse(CostProfile.objects.exists())

    def test_default_price_and_variant(self):
        record = create_delivery(self.owner, partner_id=self.shop.pk, date=timezone.localdate(),
            lines=[{"item": f"p:{self.product.pk}", "quantity": 2, "unit_price": None},
                   {"item": f"v:{self.variant.pk}", "quantity": 1, "unit_price": None}],
            received_now=0, token=uuid4())
        self.assertEqual(record.total_revenue, 475)
        self.assertEqual(record.lines.get(variant=self.variant).unit_price, 175)

    def test_recorded_rate_remains_after_catalog_change(self):
        record = self.delivery()
        Product.objects.filter(pk=self.product.pk).update(price=200, name="Renamed")
        self.assertEqual(record.lines.get().item_name, "Keychain")
        self.assertEqual(record.lines.get().unit_price, 90)

    def test_partial_receipt_across_deliveries(self):
        older = self.delivery(qty=5, rate=100, received=100, date=timezone.localdate()-timedelta(days=1))
        newer = self.delivery(qty=7, rate=100)
        token = uuid4()
        entries = receive_shop_payment(self.owner, partner_id=self.shop.pk, amount=500,
            date=timezone.localdate(), token=token)
        self.assertEqual(entries, [(older.pk, Decimal("400")), (newer.pk, Decimal("100"))])
        self.assertEqual(summary(supplied(self.shop.pk)), {"sales": 1200, "received": 600, "pending": 600})
        self.assertEqual(len(list(payment_history(self.shop.pk))), 2)
        self.assertTrue(any(row["amount"] == 500 for row in payment_history(self.shop.pk)))
        with self.assertRaises(ValidationError):
            receive_shop_payment(self.owner, partner_id=self.shop.pk, amount=500, date=timezone.localdate(), token=token)
        with self.assertRaises(ValidationError):
            receive_shop_payment(self.owner, partner_id=self.shop.pk, amount=601, date=timezone.localdate(), token=uuid4())
        self.assertEqual(SupplyPayment.objects.count(), 3)

    def test_legacy_supplies_count_but_quotes_do_not(self):
        for status in ("quote", "supplied"):
            WholesaleSupply.objects.create(partner=self.shop, status=status, partner_name=self.shop.name,
                request_token=uuid4(), total_revenue=Decimal("100"), total_cost=Decimal("60"),
                supply_date=timezone.localdate() if status == "supplied" else None)
        self.assertEqual(summary(supplied(self.shop.pk))["sales"], 100)
        self.delivery(qty=1, rate=50)
        self.assertEqual(summary(supplied(self.shop.pk))["sales"], 150)

    def test_repeat_or_invalid_delivery_atomic(self):
        token = uuid4()
        self.delivery(token=token)
        with self.assertRaises(ValidationError):
            self.delivery(token=token)
        with self.assertRaises(ValidationError):
            self.delivery(received=901)
        with self.assertRaises(ValidationError):
            self.delivery(qty=0)
        self.assertEqual(WholesaleSupply.objects.count(), 1)

    def test_permission_without_cost_or_rate_permission(self):
        url = reverse("dashboard:tracker_home")
        self.assertEqual(self.client.get(url).status_code, 302)
        for account in (self.customer, self.staff):
            self.client.force_login(account)
            self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.viewer)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertNotContains(response, "Product Costing")
        self.assertEqual(self.client.get(reverse("dashboard:tracker_delivery")).status_code, 403)
        with self.assertRaises(PermissionDenied):
            receive_shop_payment(self.viewer, partner_id=self.shop.pk, amount=10, date=timezone.localdate(), token=uuid4())
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.owner)
        self.assertEqual(csrf.post(reverse("dashboard:tracker_shop", args=[self.shop.pk]), {"amount": 10}).status_code, 403)

    def test_real_forms_and_shop_page(self):
        self.client.force_login(self.owner)
        url = reverse("dashboard:tracker_delivery")
        response = self.client.get(url)
        self.assertContains(response, "Agreed price")
        self.assertNotContains(response, "Quotation")
        self.assertEqual(self.client.post(url, {
            "partner": self.shop.pk, "date": str(timezone.localdate()), "received_now":"500",
            "token": str(uuid4()), "items-TOTAL_FORMS": "1", "items-INITIAL_FORMS":"0",
            "items-0-item":f"p:{self.product.pk}", "items-0-quantity":"10", "items-0-unit_price":"90"
        }).status_code, 302)
        shop_url = reverse("dashboard:tracker_shop", args=[self.shop.pk])
        response = self.client.get(shop_url)
        self.assertContains(response, "Keychain")
        self.assertContains(response, "400.00")
        self.assertNotContains(response, "Estimated profit")
        self.assertEqual(self.client.post(shop_url, {"amount":"400", "date":str(timezone.localdate()), "token":str(uuid4())}).status_code, 302)
        self.assertEqual(summary(supplied(self.shop.pk))["pending"], 0)
        self.assertEqual(self.client.get(reverse("dashboard:tracker_record", args=[WholesaleSupply.objects.get().pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:tracker_shop_add")).status_code, 200)

    def test_archived_product_not_sellable(self):
        Product.objects.filter(pk=self.product.pk).update(status=ProductStatus.ARCHIVED)
        with self.assertRaises(ValidationError):
            self.delivery()
