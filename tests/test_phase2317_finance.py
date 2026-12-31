from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.business_hub.finance_models import FinanceEntry, FinancePurchaseLine
from apps.business_hub.finance_views import metrics


class FinanceManagerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model()
        cls.admin = users.objects.create_superuser(email="finance-owner@example.com", password="TestPassword123!")
        cls.staff = users.objects.create_user(email="finance-staff@example.com", password="TestPassword123!", is_staff=True)
        cls.customer = users.objects.create_user(email="finance-customer@example.com", password="TestPassword123!")

    def setUp(self):
        self.client.force_login(self.admin)

    def create_url(self, kind):
        return reverse("dashboard:finance_create", args=[kind])

    def form_data(self, **kwargs):
        return {"token": str(uuid4()), "entry_date": timezone.localdate().isoformat(),
                "description": "Test entry", "method": "cash", "amount": "1000", **kwargs}

    def purchase_data(self, **kwargs):
        return self.form_data(
            supplier="Supplier", invoice_number="A001", delivery="100",
            **{"items-TOTAL_FORMS": "2", "items-INITIAL_FORMS": "0",
               "items-0-product_name": "White PLA", "items-0-quantity": "2",
               "items-0-unit_price": "1000", "items-0-gst_mode": "rate", "items-0-gst_value": "18",
               "items-1-product_name": "Box", "items-1-quantity": "3",
               "items-1-unit_price": "100", "items-1-gst_mode": "amount", "items-1-gst_value": "15", **kwargs})

    def test_multi_line_purchase_and_separate_gst(self):
        self.assertEqual(self.client.post(self.create_url("funds"), self.form_data(amount="10000")).status_code, 302)
        self.assertEqual(self.client.post(self.create_url("purchase"), self.purchase_data()).status_code, 302)
        purchase = FinanceEntry.objects.get(kind="purchase")
        self.assertEqual(purchase.lines.count(), 2)
        self.assertEqual(purchase.base_amount, Decimal("2300"))
        self.assertEqual(purchase.purchase_gst, Decimal("375"))
        self.assertEqual(purchase.total, Decimal("2775"))
        self.assertEqual(self.client.post(self.create_url("gst"), self.form_data(amount="500", tax_period="Dec 2026")).status_code, 302)
        self.assertEqual(self.client.post(self.create_url("expense"), self.form_data(amount="125", category="Electricity")).status_code, 302)
        summary = metrics(FinanceEntry.objects.all())
        self.assertEqual(summary["balance"], Decimal("6600"))
        self.assertEqual(summary["purchase_gst"], Decimal("375"))
        self.assertEqual(summary["govt_gst"], Decimal("500"))
        self.assertContains(self.client.get(reverse("dashboard:finance_home")), "Finance Manager")

    def test_idempotent_and_void(self):
        data = self.purchase_data()
        self.assertEqual(self.client.post(self.create_url("purchase"), data).status_code, 302)
        self.assertEqual(self.client.post(self.create_url("purchase"), data).status_code, 302)
        self.assertEqual(FinanceEntry.objects.count(), 1)
        self.assertEqual(FinancePurchaseLine.objects.count(), 2)
        entry = FinanceEntry.objects.get()
        url = reverse("dashboard:finance_void", args=[entry.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {"reason": "Wrong invoice"}).status_code, 302)
        self.assertEqual(self.client.post(url, {"reason": "Retry"}).status_code, 302)
        entry.refresh_from_db()
        self.assertEqual(entry.void_reason, "Wrong invoice")
        self.assertEqual(metrics(FinanceEntry.objects.all())["balance"], Decimal("0"))
        self.assertEqual(entry.lines.count(), 2)

    def test_invalid_values_atomic(self):
        for change in (
            {"items-0-quantity": "-1"},
            {"items-0-gst_value": "101"},
            {"items-1-unit_price": "-1"},
            {"items-TOTAL_FORMS": "51"},
        ):
            response = self.client.post(self.create_url("purchase"), self.purchase_data(**change))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(FinanceEntry.objects.count(), 0)
        self.assertEqual(self.client.post(self.create_url("gst"), self.form_data()).status_code, 200)
        self.assertEqual(FinanceEntry.objects.count(), 0)

    def test_permission_and_csrf(self):
        home = reverse("dashboard:finance_home")
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(home).status_code, 403)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(home).status_code, 403)
        self.staff.user_permissions.add(Permission.objects.get(codename="view_financeentry"))
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(home).status_code, 200)
        self.assertEqual(self.client.post(self.create_url("funds"), self.form_data()).status_code, 403)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.admin)
        self.assertEqual(csrf.post(self.create_url("funds"), self.form_data()).status_code, 403)

    def test_private_receipt_and_csv(self):
        data = self.form_data(description="=1+1", receipt=SimpleUploadedFile("bill.pdf", b"%PDF-1.4\n", content_type="application/pdf"))
        self.assertEqual(self.client.post(self.create_url("funds"), data).status_code, 302)
        item = FinanceEntry.objects.get()
        receipt_url = reverse("dashboard:finance_receipt", args=[item.pk])
        response = self.client.get(receipt_url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.4\n")
        response = self.client.get(reverse("dashboard:finance_export"))
        self.assertContains(response, "'=1+1")
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(receipt_url).status_code, 403)

    def test_month_filter_does_not_change_balance(self):
        self.client.post(self.create_url("funds"), self.form_data(amount="1500"))
        response = self.client.get(reverse("dashboard:finance_home"), {"month": "2000-01"})
        self.assertEqual(response.context["totals"]["balance"], Decimal("1500"))
        self.assertEqual(response.context["filtered"]["balance"], Decimal("0"))
