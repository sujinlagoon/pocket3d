from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError, PermissionDenied
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.business_hub.models import CostProfile, PartnerRate, RetailPartner, WholesaleSupply, SupplyLine, SupplyPayment
from apps.business_hub.tracker import change_shop_lifecycle, create_delivery, receive_shop_payment, supplied, summary
from apps.catalog.constants import ProductStatus
from apps.catalog.models import Category, Product


class ShopLifecycleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.owner = users.create_superuser(email="shop-lifecycle@example.com", password="TestPassword123!")
        cls.viewer = users.create_user(email="shop-lifecycle-viewer@example.com", role="staff", is_staff=True)
        cls.viewer.user_permissions.add(*Permission.objects.filter(content_type__app_label="business_hub",
            codename__in=["view_retailpartner", "view_wholesalesupply", "view_supplypayment"]))
        cls.editor = users.create_user(email="shop-lifecycle-editor@example.com", role="staff", is_staff=True)
        cls.editor.user_permissions.add(*Permission.objects.filter(content_type__app_label="business_hub",
            codename__in=["view_retailpartner", "view_wholesalesupply", "view_supplypayment", "change_retailpartner"]))
        cls.empty = RetailPartner.objects.create(name="Empty Shop")
        cls.used = RetailPartner.objects.create(name="Used Shop")
        category = Category.objects.create(name="Lifecycle", slug="lifecycle")
        cls.product = Product.objects.create(category=category, name="Sample", slug="lifecycle-product",
            sku="LIFECYCLE", price=Decimal("150"), stock_quantity=10, status=ProductStatus.ACTIVE)

    def url(self, partner):
        return reverse("dashboard:tracker_shop_remove", args=[partner.pk])

    def delivery(self, partner):
        return create_delivery(self.owner, partner_id=partner.pk, date=timezone.localdate(),
            lines=[{"item": f"p:{self.product.pk}", "quantity": 2, "unit_price": Decimal("100")}],
            received_now=50, token=uuid4())

    def test_empty_shop_delete_confirm_post_only(self):
        self.client.force_login(self.owner)
        self.assertTrue(Permission.objects.filter(content_type__app_label="business_hub", codename="delete_retailpartner").exists())
        self.assertContains(self.client.get(self.url(self.empty)), "Delete Empty Shop?")
        self.assertTrue(RetailPartner.objects.filter(pk=self.empty.pk).exists())
        self.assertEqual(self.client.post(self.url(self.empty), {"action":"delete"}).status_code, 302)
        self.assertFalse(RetailPartner.objects.filter(pk=self.empty.pk).exists())
        self.assertTrue(RetailPartner.objects.filter(pk=self.used.pk).exists())

    def test_delete_rechecks_history_and_archive_preserves_money(self):
        self.client.force_login(self.owner)
        self.client.get(self.url(self.used))  # confirmation generated before records exist
        record = self.delivery(self.used)
        response = self.client.post(self.url(self.used), {"action":"delete"}, follow=True)
        self.assertContains(response, "Archive Used Shop?")
        self.assertTrue(RetailPartner.objects.filter(pk=self.used.pk).exists())
        self.assertEqual(self.client.post(self.url(self.used), {"action":"archive"}).status_code, 302)
        self.used.refresh_from_db()
        self.assertFalse(self.used.is_active)
        self.assertTrue(WholesaleSupply.objects.filter(pk=record.pk).exists())
        self.assertEqual(SupplyLine.objects.filter(supply=record).count(), 1)
        self.assertEqual(SupplyPayment.objects.filter(supply=record).count(), 1)
        self.assertEqual(summary(supplied(self.used.pk))["pending"], Decimal("150"))
        with self.assertRaises(RetailPartner.DoesNotExist):
            self.delivery(self.used)
        # Archived shops remain payable and can be restored.
        receive_shop_payment(self.owner, partner_id=self.used.pk, amount=150, date=timezone.localdate(), token=uuid4())
        self.assertEqual(summary(supplied(self.used.pk))["pending"], 0)
        self.assertEqual(self.client.post(self.url(self.used), {"action":"reactivate"}).status_code, 302)
        self.used.refresh_from_db()
        self.assertTrue(self.used.is_active)

    def test_legacy_quote_and_rates_protected(self):
        WholesaleSupply.objects.create(partner=self.used, status="quote", request_token=uuid4(), partner_name=self.used.name)
        with self.assertRaises(ValidationError):
            change_shop_lifecycle(self.owner, partner_id=self.used.pk, action="delete")
        prof = CostProfile.objects.create(product=self.product, other_per_unit=10)
        PartnerRate.objects.create(partner=self.empty, profile=prof, minimum_quantity=1, unit_price=20)
        with self.assertRaises(ValidationError):
            change_shop_lifecycle(self.owner, partner_id=self.empty.pk, action="delete")
        self.assertEqual(PartnerRate.objects.count(), 1)

    def test_permission_and_csrf(self):
        for account in (self.viewer, self.editor):
            self.client.force_login(account)
            self.assertEqual(self.client.get(self.url(self.empty)).status_code, 403)
            self.assertEqual(self.client.post(self.url(self.empty), {"action":"delete"}).status_code, 403)
        with self.assertRaises(PermissionDenied):
            change_shop_lifecycle(self.viewer, partner_id=self.empty.pk, action="archive")
        self.assertTrue(RetailPartner.objects.filter(pk=self.empty.pk).exists())
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.owner)
        self.assertEqual(csrf.post(self.url(self.empty), {"action":"delete"}).status_code, 403)

    def test_archive_filter_and_all_shop_totals(self):
        self.delivery(self.used)
        change_shop_lifecycle(self.editor, partner_id=self.used.pk, action="archive")
        self.client.force_login(self.owner)
        home = reverse("dashboard:tracker_home")
        response = self.client.get(home)
        self.assertContains(response, "Empty Shop")
        self.assertNotContains(response, "Used Shop")
        self.assertContains(response, "150.00")  # archived balance still in totals
        response = self.client.get(home, {"status":"archived"})
        self.assertContains(response, "Used Shop")
        self.assertNotContains(response, "Empty Shop")
        response = self.client.get(home, {"status":"all"})
        self.assertContains(response, "Used Shop")
        self.assertContains(response, "Empty Shop")
