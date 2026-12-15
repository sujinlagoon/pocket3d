import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.orders.constants import OrderStatus, PaymentStatus
from apps.orders.models import Order, OrderActivity
from apps.payments.models import RefundLedger

User = get_user_model()


class StudioUiSystemTests(TestCase):
    PASSWORD = "StrongPassword!12345"

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            email="studio-ui-admin@example.com",
            password=cls.PASSWORD,
            first_name="Admin",
        )
        cls.customer = User.objects.create_user(
            email="studio-ui-cust@example.com",
            password=cls.PASSWORD,
            first_name="Customer",
            role="customer",
        )
        cls.staff_no_orders = User.objects.create_user(
            email="studio-ui-limited@example.com",
            password=cls.PASSWORD,
            first_name="Limited",
            is_staff=True,
        )
        cls.order_refund_open = Order.objects.create(
            user=cls.customer,
            customer_email=cls.customer.email,
            order_number="P3D-LONG-REFUND-ORDER-20261215-0001",
            idempotency_key=str(uuid.uuid4()),
            status=OrderStatus.CANCELLED,
            payment_method="cashfree",
            payment_status=PaymentStatus.PAID,
            subtotal=Decimal("899.00"),
            discount=Decimal("0.00"),
            merchandise_total=Decimal("899.00"),
            shipping_charge=Decimal("0.00"),
            total=Decimal("899.00"),
            item_count=1,
            shipping_full_name="Meera Nair",
            shipping_phone_number="9876543210",
            shipping_address_line_1="12 Studio Lane",
            shipping_city="Bengaluru",
            shipping_district="Bengaluru Urban",
            shipping_state="KA",
            shipping_postal_code="560001",
            shipping_country="IN",
            expires_at=timezone.now() + timedelta(hours=1),
        )
        OrderActivity.objects.create(
            order=cls.order_refund_open,
            actor=cls.admin,
            action="refund_start",
            before="paid",
            after="refund_pending",
        )
        RefundLedger.objects.create(
            order=cls.order_refund_open,
            reference="cf_ref_gateway_20261215_99887766",
            state="INITIATED",
            amount=Decimal("899.00"),
        )

    def test_refund_management_reference_layout_breadcrumb_and_badges(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("studio_orders:refund_list"), {"q": "P3D-LONG", "state": "open"})
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()

        # Accurate hierarchical breadcrumb (never "Studio / Overview")
        self.assertIn('aria-label="Breadcrumb"', html)
        self.assertIn(">Orders</a>", html)
        self.assertIn('<span aria-current="page">Refunds</span>', html)

        # Toolbar, visible primary Filter button, Reset, active filter pills
        self.assertIn('class="filter-bar"', html)
        self.assertIn('<button type="submit" class="btn btn-primary">Filter</button>', html)
        self.assertIn('>Reset</a>', html)
        self.assertIn('class="filter-active-bar"', html)

        # Structured table with copyable truncated references & semantic badge
        self.assertIn('<table class="data-table">', html)
        self.assertIn('data-copy-text="P3D-LONG-REFUND-ORDER-20261215-0001"', html)
        self.assertIn('data-copy-text="cf_ref_gateway_20261215_99887766"', html)
        self.assertIn('class="status-badge status-warning">INITIATED</span>', html)
        self.assertIn("899.00", html)

    def test_refund_management_empty_state_and_permissions(self):
        self.client.force_login(self.customer)
        cust_resp = self.client.get(reverse("studio_orders:refund_list"))
        self.assertIn(cust_resp.status_code, (302, 403))

        self.client.force_login(self.staff_no_orders)
        limited_resp = self.client.get(reverse("studio_orders:refund_list"))
        self.assertEqual(limited_resp.status_code, 403)

        self.client.force_login(self.admin)
        empty_resp = self.client.get(reverse("studio_orders:refund_list"), {"q": "DOES_NOT_EXIST_XYZ"})
        self.assertEqual(empty_resp.status_code, 200)
        self.assertIn("No refunds found", empty_resp.content.decode())

    def test_studio_pages_breadcrumbs_tables_and_sidebar_active_isolation(self):
        self.client.force_login(self.admin)

        checks = [
            (reverse("studio_orders:list"), '<span aria-current="page">Orders</span>', 'class="data-table"'),
            (reverse("studio_orders:detail", args=[self.order_refund_open.pk]), '<span aria-current="page">Order Details</span>', 'class="studio-kv-list"'),
            (reverse("dashboard:product_list"), 'Products', 'class="filter-bar"'),
            (reverse("dashboard:analytics"), '<span aria-current="page">Analytics</span>', 'Export CSV'),
            (reverse("payment_settings"), '<span aria-current="page">Payments</span>', 'class="pay-grid"'),
            (reverse("dashboard:cms_page_list"), 'CMS Pages', 'class="data-table"'),
        ]
        for url, crumb_marker, body_marker in checks:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, msg=f"Failed route {url}")
            html = resp.content.decode()
            self.assertIn(crumb_marker, html, msg=f"Missing breadcrumb marker on {url}")
            self.assertIn(body_marker, html, msg=f"Missing body marker on {url}")

        # Alerts page should NOT highlight Staff nav link as active
        alerts_resp = self.client.get(reverse("dashboard:staff_notifications"))
        self.assertEqual(alerts_resp.status_code, 200)
        alerts_html = alerts_resp.content.decode()
        self.assertIn('<span aria-current="page">Operational Alerts</span>', alerts_html)
        self.assertNotIn('href="/studio/staff/"\n           class="nav-link active"', alerts_html)
