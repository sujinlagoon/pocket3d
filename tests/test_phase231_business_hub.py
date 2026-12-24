from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client, TestCase
from django.urls import reverse

from apps.business_hub.models import CostProfile, CostRevision
from apps.catalog.constants import ProductStatus
from apps.catalog.models import Category, Product, ProductVariant
from tests.test_phase231_costing import example_inputs


class PrivateCostingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.admin = users.create_superuser(email="costing-owner@example.com", password="TestPassword123!")
        cls.viewer = users.create_user(email="costing-viewer@example.com", is_staff=True, role="staff")
        cls.staff = users.create_user(email="costing-staff@example.com", is_staff=True, role="staff")
        cls.customer = users.create_user(email="costing-customer@example.com")
        permission = Permission.objects.get(content_type__app_label="business_hub", codename="view_costprofile")
        cls.viewer.user_permissions.add(permission)
        cls.customer.user_permissions.add(permission)
        category = Category.objects.create(name="Private costing", slug="private-costing")
        cls.product = Product.objects.create(category=category, name="Sample ornament",
            slug="sample-ornament", sku="COST-001", price=Decimal("399.00"),
            stock_quantity=10, status=ProductStatus.ACTIVE)
        cls.other = Product.objects.create(category=category, name="Other item",
            slug="other-costing-item", sku="COST-002", price=Decimal("50"))
        cls.variant = ProductVariant.objects.create(product=cls.product, sku="COST-001-BLUE", color="Blue")

    def url(self):
        return reverse("dashboard:business_cost_detail", args=[self.product.pk])

    def save_payload(self, **overrides):
        return example_inputs() | {"action": "save", "expected_revision": 0,
            "reviewed": "on", "notes": "Confidential cost note xyz231"} | overrides

    def test_create_estimate_and_revision(self):
        self.client.force_login(self.admin)
        r = self.client.get(self.url())
        self.assertEqual(r.status_code, 200)
        self.assertIn("no-store", r["Cache-Control"])
        self.assertFalse(CostProfile.objects.exists())
        self.assertEqual(self.client.post(self.url(), self.save_payload()).status_code, 302)
        profile = CostProfile.objects.get(product=self.product)
        self.assertEqual(profile.revision, 1)
        self.assertEqual(profile.revisions.count(), 1)
        response = self.client.post(self.url(), {"action": "calculate", "quantity": 10,
            "delivery": 60, "extra_order_cost": 0, "proposed_unit_price": 95})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["result"].minimum_unit_price, Decimal("96"))
        self.assertEqual(response.context["result"].price_status, "below_cost")
        self.assertEqual(CostRevision.objects.count(), 1)
        self.assertEqual(self.client.post(self.url(), self.save_payload(expected_revision=1, setup_per_batch=200)).status_code, 302)
        profile.refresh_from_db()
        self.assertEqual(profile.revision, 2)
        self.assertEqual(Decimal(profile.revisions.get(revision=1).snapshot["inputs"]["setup_per_batch"]), Decimal("100"))
        self.product.refresh_from_db()
        self.assertEqual(self.product.price, Decimal("399"))
        self.assertEqual(self.product.stock_quantity, 10)

    def test_permissions_and_csrf(self):
        self.assertEqual(self.client.get(self.url()).status_code, 302)
        for user in (self.customer, self.staff):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url()).status_code, 403)
            self.assertEqual(self.client.post(self.url(), self.save_payload()).status_code, 403)
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(self.url()).status_code, 200)
        self.assertEqual(self.client.post(self.url(), self.save_payload()).status_code, 403)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)
        self.assertEqual(csrf_client.post(self.url(), self.save_payload()).status_code, 403)
        self.assertFalse(CostProfile.objects.exists())

    def test_stale_and_unreviewed_save(self):
        self.client.force_login(self.admin)
        payload = self.save_payload()
        self.assertEqual(self.client.post(self.url(), payload | {"reviewed": ""}).status_code, 200)
        self.assertFalse(CostProfile.objects.exists())
        self.assertEqual(self.client.post(self.url(), payload).status_code, 302)
        response = self.client.post(self.url(), payload | {"setup_per_batch": 500})
        self.assertContains(response, "Reload before saving")
        self.assertEqual(CostProfile.objects.get().setup_per_batch, Decimal("100"))
        self.assertEqual(CostRevision.objects.count(), 1)

    def test_variant_independent_and_wrong_parent(self):
        self.client.force_login(self.admin)
        url = reverse("dashboard:business_cost_variant", args=[self.product.pk, self.variant.pk])
        wrong_url = reverse("dashboard:business_cost_variant", args=[self.other.pk, self.variant.pk])
        self.assertEqual(self.client.get(wrong_url).status_code, 404)
        self.assertEqual(self.client.post(self.url(), self.save_payload()).status_code, 302)
        self.assertEqual(self.client.post(url, self.save_payload(material_grams=80)).status_code, 302)
        self.assertEqual(CostProfile.objects.get(variant=self.variant).material_grams, Decimal("80"))
        self.assertEqual(CostProfile.objects.get(product=self.product).material_grams, Decimal("40"))

    def test_cost_data_not_public(self):
        self.client.force_login(self.admin)
        self.client.post(self.url(), self.save_payload())
        self.client.logout()
        response = self.client.get("/product/sample-ornament/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Confidential cost note xyz231")
        self.assertNotContains(response, "Hard minimum / unit")
