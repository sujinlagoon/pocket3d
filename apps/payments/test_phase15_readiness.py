import hashlib
import hmac
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command, CommandError
from django.db import connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.addresses.models import CustomerAddress
from apps.cart.models import Cart, CartItem
from apps.catalog.forms.product_form import ProductForm, ProductVariantForm
from apps.catalog.models import Category, Product, ProductVariant
from apps.catalog.services.product_service import save_product, save_product_variant
from apps.orders.constants import OrderStatus
from apps.orders.models import Order
from apps.orders.services import create_order
from apps.payments.gateways.config import gateway_runtime_allowed, get_cashfree_config
from apps.payments.gateways.razorpay_checkout import (
    verify_payment_signature,
    verify_webhook_signature,
)
from apps.payments.models import PaymentAttempt, RefundLedger
from apps.payments.razorpay_lifecycle import (
    apply_refund_result as apply_razorpay_refund,
    apply_state as apply_razorpay_state,
)

User = get_user_model()


class Phase15SecurityAndReadinessTests(TestCase):
    PASSWORD = "StrongPassword!12345"

    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            email="p15-cust@example.com",
            password=cls.PASSWORD,
            first_name="Karan",
            role="customer",
        )
        cls.limited_staff = User.objects.create_user(
            email="p15-staff@example.com",
            password=cls.PASSWORD,
            first_name="Limited",
            role="staff",
            is_staff=True,
        )
        cls.admin = User.objects.create_superuser(
            email="p15-admin@example.com",
            password=cls.PASSWORD,
            first_name="Admin",
        )
        cls.category = Category.objects.create(name="P15 Cat", slug="p15-cat", is_active=True)
        cls.product = Product.objects.create(
            category=cls.category,
            name="P15 Widget",
            slug="p15-widget",
            sku="P15-W-01",
            price=Decimal("400.00"),
            stock_quantity=10,
            status="active",
        )
        cls.address = CustomerAddress.objects.create(
            user=cls.customer,
            default_owner=cls.customer.pk,
            address_type="home",
            full_name="Karan",
            phone_number="9876543210",
            address_line_1="10 Park Street",
            city="Kolkata",
            state="WB",
            postal_code="700016",
            country="IN",
        )

    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def test_health_endpoint_and_operational_monitoring_permissions(self):
        health = self.client.get(reverse("health_check"))
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok", "application": "Pocket3D", "database": "ok"})

        self.client.force_login(self.limited_staff)
        res_limited = self.client.get(reverse("dashboard:overview"))
        self.assertEqual(res_limited.status_code, 200)
        self.assertContains(res_limited, "Restricted")

        self.client.force_login(self.admin)
        res_admin = self.client.get(reverse("dashboard:overview"))
        self.assertEqual(res_admin.status_code, 200)
        self.assertContains(res_admin, "Operational monitoring")
        self.assertContains(res_admin, "Verified Revenue")

    def test_customer_and_studio_login_rate_limiting(self):
        for _ in range(5):
            r = self.client.post(
                reverse("customer:login"),
                {"email": self.customer.email, "password": "wrong"},
                REMOTE_ADDR="10.0.0.15",
            )
            self.assertEqual(r.status_code, 200)
        blocked = self.client.post(
            reverse("customer:login"),
            {"email": self.customer.email, "password": self.PASSWORD},
            REMOTE_ADDR="10.0.0.15",
        )
        self.assertEqual(blocked.status_code, 429)
        self.assertContains(blocked, "Too many failed sign-in attempts", status_code=429)

        # Studio rate limit isolated per scope
        for _ in range(5):
            r = self.client.post(
                reverse("dashboard:login"),
                {"email": self.admin.email, "password": "wrong"},
                REMOTE_ADDR="10.0.0.16",
            )
            self.assertEqual(r.status_code, 200)
        blocked_studio = self.client.post(
            reverse("dashboard:login"),
            {"email": self.admin.email, "password": self.PASSWORD},
            REMOTE_ADDR="10.0.0.16",
        )
        self.assertEqual(blocked_studio.status_code, 429)

    def test_cashfree_environment_isolation_and_razorpay_foundation(self):
        # Live runtime blocked by default unless explicitly permitted & configured
        self.assertFalse(gateway_runtime_allowed("cashfree", "live"))
        self.assertFalse(gateway_runtime_allowed("razorpay", "live"))
        with override_settings(DEBUG=True):
            cfg = get_cashfree_config(mode="test")
            self.assertEqual(cfg["base_url"], "https://sandbox.cashfree.com/pg/orders")

        # Razorpay payment & webhook signature verification
        self.assertTrue(
            verify_payment_signature(
                razorpay_order_id="order_123",
                razorpay_payment_id="pay_456",
                razorpay_signature=hmac.new(b"rzp_secret", b"order_123|pay_456", hashlib.sha256).hexdigest(),
                key_secret="rzp_secret",
            )
        )
        self.assertFalse(
            verify_payment_signature(
                razorpay_order_id="order_123",
                razorpay_payment_id="pay_456",
                razorpay_signature="bad",
                key_secret="rzp_secret",
            )
        )

        # Disabled Razorpay webhook returns 404 when runtime is disabled
        with override_settings(DEBUG=False):
            r = self.client.post(reverse("checkout:razorpay_webhook"), data="{}", content_type="application/json")
            self.assertEqual(r.status_code, 404)

        # Razorpay apply_state + apply_refund_result lifecycle (mocked gateway payloads)
        cart = Cart.objects.create(user=self.customer)
        CartItem.objects.create(cart=cart, product=self.product, quantity=2)
        order = create_order(user=self.customer, address_id=self.address.pk, idempotency_key=uuid4())
        Order.objects.filter(pk=order.pk).update(payment_method="razorpay")
        order.refresh_from_db()
        att = PaymentAttempt.objects.create(
            order=order,
            gateway="razorpay",
            request_key=uuid4(),
            amount=order.total,
            currency="INR",
            provider_order_id="order_RZP001",
        )
        paise = int(order.total * 100)
        apply_razorpay_state(att.pk, {"id": "order_RZP001", "currency": "INR", "amount": paise, "status": "paid"})
        order.refresh_from_db()
        self.assertEqual(order.status, "confirmed")
        self.assertEqual(order.payment_status, "paid")
        self.assertEqual(Product.objects.get(pk=self.product.pk).stock_quantity, 8)

        # Duplicate paid state is idempotent
        apply_razorpay_state(att.pk, {"id": "order_RZP001", "currency": "INR", "amount": paise, "status": "paid"})
        self.assertEqual(Product.objects.get(pk=self.product.pk).stock_quantity, 8)

        # Refund restores committed stock cleanly once
        apply_razorpay_refund(
            order.pk,
            self.admin,
            {"id": "rfnd_RZP001", "currency": "INR", "amount": paise, "status": "processed"},
        )
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "refunded")
        self.assertEqual(Product.objects.get(pk=self.product.pk).stock_quantity, 10)
        self.assertTrue(RefundLedger.objects.filter(order=order, state="PROCESSED").exists())

        # Webhook signature check when DEBUG=True & razorpay attempt exists
        raw_payload = json.dumps({"payload": {"payment": {"entity": {"order_id": "order_RZP001"}}}}).encode()
        with override_settings(DEBUG=True):
            bad_wh = self.client.post(reverse("checkout:razorpay_webhook"), data=raw_payload, content_type="application/json")
            self.assertEqual(bad_wh.status_code, 403)
        self.assertFalse(verify_webhook_signature(raw_body=raw_payload, signature="bad", webhook_secret="whsec"))

    def test_expire_orders_handles_attemptless_online_and_preserves_with_attempt(self):
        cart = Cart.objects.create(user=self.customer)
        CartItem.objects.create(cart=cart, product=self.product, quantity=2)
        o_with_attempt = create_order(user=self.customer, address_id=self.address.pk, idempotency_key=uuid4())
        Order.objects.filter(pk=o_with_attempt.pk).update(
            payment_method="cashfree",
            expires_at=timezone.now() - timedelta(minutes=10),
        )
        PaymentAttempt.objects.create(
            order=o_with_attempt,
            gateway="cashfree",
            request_key=uuid4(),
            amount=o_with_attempt.total,
            provider_order_id="p3d_" + o_with_attempt.idempotency_key.hex,
        )

        # Should NOT expire order that has an un-reconciled PaymentAttempt
        out = StringIO()
        call_command("expire_orders", limit=10, stdout=out)
        self.assertIn("Expired orders: 0", out.getvalue())
        o_with_attempt.refresh_from_db()
        self.assertEqual(o_with_attempt.status, OrderStatus.PENDING_PAYMENT)
        self.assertEqual(Product.objects.get(pk=self.product.pk).stock_quantity, 8)

        # Attemptless pending online order past expiry IS safely expired & stock restored
        PaymentAttempt.objects.filter(order=o_with_attempt).delete()
        call_command("expire_orders", limit=10, stdout=out)
        o_with_attempt.refresh_from_db()
        self.assertEqual(o_with_attempt.status, OrderStatus.EXPIRED)
        self.assertEqual(Product.objects.get(pk=self.product.pk).stock_quantity, 10)

        with self.assertRaises(CommandError):
            call_command("expire_orders", limit=0)

    def test_optimistic_stock_preservation_when_admin_edits_non_stock_fields(self):
        # Admin opens edit form when stock=10
        stale_instance = Product.objects.get(pk=self.product.pk)
        form_data = {
            "name": "P15 Widget Updated",
            "sku": stale_instance.sku,
            "category": stale_instance.category_id,
            "price": "450.00",
            "stock_quantity": "10",  # untouched in form
            "expected_stock_quantity": "10",
            "low_stock_threshold": "5",
            "fulfillment_type": stale_instance.fulfillment_type,
            "status": stale_instance.status,
        }
        form = ProductForm(form_data, instance=stale_instance)
        self.assertTrue(form.is_valid(), form.errors)

        # Concurrent customer order reserves 3 units before admin hits Save!
        Product.objects.filter(pk=self.product.pk).update(stock_quantity=7)

        saved = save_product(form)
        self.assertEqual(saved.name, "P15 Widget Updated")
        # Stock reservation (-3) is preserved!
        self.assertEqual(saved.stock_quantity, 7)

        # If admin tried to explicitly modify stock from stale 10 -> 15 concurrently, fail safely!
        stale_edit = ProductForm(
            dict(form_data, stock_quantity="15", expected_stock_quantity="10"),
            instance=stale_instance,
        )
        self.assertTrue(stale_edit.is_valid())
        with self.assertRaises(ValidationError) as ctx:
            save_product(stale_edit)
        self.assertIn("stock_quantity", ctx.exception.message_dict)


class InventoryConcurrencyMySqlTests(TransactionTestCase):
    def test_concurrent_orders_never_oversell(self):
        cat = Category.objects.create(name="Conc Cat", slug="conc-cat", is_active=True)
        prod = Product.objects.create(
            category=cat,
            name="Conc Print",
            slug="conc-print",
            sku="CONC-01",
            price=Decimal("300.00"),
            stock_quantity=5,
            status="active",
        )
        users = []
        addresses = []
        for idx in range(2):
            u = User.objects.create_user(
                email=f"conc-{idx}@example.com",
                password="StrongPassword!123",
                first_name=f"U{idx}",
                role="customer",
            )
            a = CustomerAddress.objects.create(
                user=u,
                default_owner=u.pk,
                address_type="home",
                full_name=f"U{idx}",
                phone_number="9876543210",
                address_line_1="1 Street",
                city="Mumbai",
                state="MH",
                postal_code="400001",
                country="IN",
            )
            c = Cart.objects.create(user=u)
            CartItem.objects.create(cart=c, product=prod, quantity=3)
            users.append(u)
            addresses.append(a)

        def place(idx):
            connections.close_all()
            try:
                order = create_order(
                    user=users[idx],
                    address_id=addresses[idx].pk,
                    idempotency_key=uuid4(),
                )
                return ("ok", order.pk)
            except Exception as exc:
                return ("err", type(exc).__name__)

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(place, [0, 1]))

        ok_count = sum(1 for tag, _ in outcomes if tag == "ok")
        err_count = sum(1 for tag, _ in outcomes if tag == "err")
        self.assertEqual(ok_count, 1)
        self.assertEqual(err_count, 1)
        self.assertEqual(Product.objects.get(pk=prod.pk).stock_quantity, 2)
