from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.addresses.models import CustomerAddress
from apps.cart.models import Cart
from apps.cart.services import add_to_cart
from apps.catalog.constants import ProductStatus
from apps.catalog.models import Category, Product
from apps.notifications.constants import DeliveryStatus, NotificationAudience
from apps.notifications.exceptions import MarketingConsentError
from apps.notifications.models import EmailNotification, Notification
from apps.notifications.services import deliver_email_notification, send_promotional_email
from apps.orders import cancellation
from apps.orders.constants import OrderStatus
from apps.orders.exceptions import InvalidOrderAddressError
from apps.orders.models import Order, OrderActivity
from apps.orders.services import cancel_order, create_order, expire_order
from apps.payments import cashfree_lifecycle, refunds
from apps.payments.models import PaymentAttempt, PaymentMethod

User = get_user_model()


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    CHECKOUT_CURRENCY="INR",
    CHECKOUT_STANDARD_SHIPPING="49.00",
    CHECKOUT_FREE_SHIPPING_THRESHOLD="999.00",
    ORDER_RESERVATION_MINUTES=15,
    DEBUG=True,
)
class OrderNotificationsAndOutboxTests(TestCase):
    PASSWORD = "StrongPocket3D!2026"

    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            email="ord-notif@example.com",
            password=cls.PASSWORD,
            first_name="Riya",
            role="customer",
        )
        cls.admin = User.objects.create_superuser(
            email="ord-notif-admin@example.com",
            password=cls.PASSWORD,
        )
        cls.category = Category.objects.create(name="NotifCat", slug="notifcat", is_active=True)
        cls.product = Product.objects.create(
            category=cls.category,
            name="Notif Vase",
            slug="notif-vase",
            sku="NTF-1",
            price=Decimal("400.00"),
            stock_quantity=6,
            low_stock_threshold=5,
            status=ProductStatus.ACTIVE,
        )
        cls.address = CustomerAddress.objects.create(
            user=cls.customer,
            full_name="Riya Sen",
            phone_number="9876543210",
            address_line_1="20 Lake St",
            city="Chennai",
            state="TN",
            postal_code="600001",
        )

    def test_transaction_rollback_sends_zero_emails_or_alerts(self):
        cart = Cart.objects.create(user=self.customer)
        add_to_cart(cart=cart, product_id=self.product.pk, quantity=1)
        # Invalid address_id forces rollback
        with self.captureOnCommitCallbacks(execute=True):
            with self.assertRaises(InvalidOrderAddressError):
                create_order(user=self.customer, address_id=999999, idempotency_key=uuid4())
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(EmailNotification.objects.count(), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def test_failed_email_does_not_corrupt_order_and_retries_safely(self):
        cart = Cart.objects.create(user=self.customer)
        add_to_cart(cart=cart, product_id=self.product.pk, quantity=2)
        PaymentMethod.objects.update_or_create(code="cod", defaults={"enabled": True})

        with patch("apps.notifications.services.EmailMultiAlternatives.send", side_effect=OSError("SMTP down")):
            with self.captureOnCommitCallbacks(execute=True):
                order = create_order(
                    user=self.customer,
                    address_id=self.address.pk,
                    idempotency_key=uuid4(),
                    cod=True,
                    quote=[self.address.pk, [[self.product.pk, 0, 2, "400.00"]], "849.00"],
                )

        # Order & inventory committed cleanly despite SMTP failure
        self.assertEqual(order.status, OrderStatus.CONFIRMED)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 4)
        # Low stock staff alert created (4 <= threshold 5)
        self.assertTrue(
            Notification.objects.filter(
                user=self.admin,
                audience=NotificationAudience.STAFF,
                notification_type="low_stock",
            ).exists()
        )

        # Outbox captured failure safely as RETRYING without credentials/secrets
        logs = EmailNotification.objects.filter(user=self.customer)
        self.assertEqual(logs.count(), 2)  # placed + confirmed
        for log in logs:
            self.assertEqual(log.status, DeliveryStatus.RETRYING)
            self.assertEqual(log.attempt_count, 1)
            self.assertIn("SMTP down", log.last_error)

        # Outbox command retries when next_retry_at is due and SMTP recovers
        EmailNotification.objects.update(next_retry_at=timezone.now() - timedelta(minutes=1))
        call_command("process_email_outbox")
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(
            EmailNotification.objects.filter(status=DeliveryStatus.SENT).count(),
            2,
        )

        # Bounded retries mark FAILED once max_attempts reached
        failing = EmailNotification.objects.create(
            user=self.customer,
            recipient_email=self.customer.email,
            event_type="order.test",
            subject="Fail test",
            template_name="order_event",
            context_data={"order_number": order.order_number, "headline": "H", "body_message": "B"},
            max_attempts=2,
        )
        with patch("apps.notifications.services.EmailMultiAlternatives.send", side_effect=OSError("Permanent")):
            deliver_email_notification(failing.pk)
            failing.refresh_from_db()
            self.assertEqual(failing.status, DeliveryStatus.RETRYING)
            deliver_email_notification(failing.pk)
            failing.refresh_from_db()
            self.assertEqual(failing.status, DeliveryStatus.FAILED)

    def test_cashfree_duplicate_callbacks_and_full_order_lifecycle_notifications(self):
        cart = Cart.objects.create(user=self.customer)
        add_to_cart(cart=cart, product_id=self.product.pk, quantity=1)
        with self.captureOnCommitCallbacks(execute=True):
            order = create_order(
                user=self.customer,
                address_id=self.address.pk,
                idempotency_key=uuid4(),
            )
        Order.objects.filter(pk=order.pk).update(payment_method="cashfree")
        attempt = PaymentAttempt.objects.create(
            order=order,
            gateway="cashfree",
            request_key=uuid4(),
            amount=order.total,
            currency="INR",
            provider_order_id="p3d_" + order.idempotency_key.hex,
        )
        paid_payload = {
            "order_id": attempt.provider_order_id,
            "order_currency": "INR",
            "order_amount": float(order.total),
            "order_status": "PAID",
        }
        # Repeated PAID callbacks produce only 1 payment_paid + 1 confirmed email
        with self.captureOnCommitCallbacks(execute=True):
            cashfree_lifecycle.apply_state(attempt.pk, paid_payload)
            cashfree_lifecycle.apply_state(attempt.pk, paid_payload)

        self.assertEqual(
            EmailNotification.objects.filter(event_type="order.payment_paid").count(),
            1,
        )
        self.assertEqual(
            EmailNotification.objects.filter(event_type="order.confirmed").count(),
            1,
        )

        # Studio advances -> processing -> shipped (with tracking) -> delivered
        self.client.force_login(self.admin)
        action_url = reverse("studio_orders:action", args=[order.pk])
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(action_url, {"action": "advance", "expected": "confirmed"})
            self.client.post(
                action_url,
                {
                    "action": "advance",
                    "expected": "processing",
                    "courier": "Delhivery",
                    "awb": "AWB998877",
                    "tracking_url": "https://track.example.com/AWB998877",
                },
            )
            self.client.post(action_url, {"action": "advance", "expected": "shipped"})

        shipped_email = [m for m in mail.outbox if "shipped" in m.subject.lower()][0]
        self.assertIn("Delhivery", shipped_email.body)
        self.assertIn("AWB998877", shipped_email.body)
        self.assertTrue(EmailNotification.objects.filter(event_type="order.delivered").exists())

    def test_cancellation_refund_and_expiry_notifications(self):
        cart = Cart.objects.create(user=self.customer)
        add_to_cart(cart=cart, product_id=self.product.pk, quantity=1)
        with self.captureOnCommitCallbacks(execute=True):
            o_exp = create_order(user=self.customer, address_id=self.address.pk, idempotency_key=uuid4())
        Order.objects.filter(pk=o_exp.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
        with self.captureOnCommitCallbacks(execute=True):
            expire_order(order_id=o_exp.pk)
        self.assertTrue(EmailNotification.objects.filter(event_type="order.payment_expired").exists())

        # Refund & cancellation request notifications + staff operational alerts
        with self.captureOnCommitCallbacks(execute=True):
            o_ref = create_order(user=self.customer, address_id=self.address.pk, idempotency_key=uuid4())
        Order.objects.filter(pk=o_ref.pk).update(
            payment_method="cashfree",
            status="confirmed",
            payment_status="paid",
            inventory_status="committed",
        )
        PaymentAttempt.objects.create(
            order=o_ref,
            gateway="cashfree",
            status="paid",
            request_key=uuid4(),
            amount=o_ref.total,
            currency="INR",
            provider_order_id="p3d_" + o_ref.idempotency_key.hex,
        )
        with self.captureOnCommitCallbacks(execute=True):
            cancellation.request_cancellation(o_ref.pk, self.customer, "Need refund")
        self.assertTrue(
            Notification.objects.filter(
                user=self.admin,
                audience=NotificationAudience.STAFF,
                notification_type="cancellation",
            ).exists()
        )
        with self.captureOnCommitCallbacks(execute=True):
            refunds.prepare(o_ref.pk, self.admin, start=True)
        self.assertTrue(EmailNotification.objects.filter(event_type="order.refund_initiated").exists())
        self.assertTrue(
            Notification.objects.filter(
                user=self.admin,
                audience=NotificationAudience.STAFF,
                notification_type="refund",
            ).exists()
        )
        pid, rid, _ = refunds.identity(o_ref)
        with self.captureOnCommitCallbacks(execute=True):
            refunds.apply_result(
                o_ref.pk,
                self.admin,
                {
                    "order_id": pid,
                    "refund_id": rid,
                    "refund_currency": "INR",
                    "refund_amount": str(o_ref.total),
                    "refund_status": "SUCCESS",
                },
            )
        self.assertTrue(EmailNotification.objects.filter(event_type="order.refund_succeeded").exists())

    def test_promotional_email_requires_explicit_consent(self):
        self.assertFalse(self.customer.email_marketing_consent)
        with self.assertRaises(MarketingConsentError):
            send_promotional_email(
                user=self.customer,
                subject="Promo",
                template_name="promotional",
                context_data={"headline": "Sale", "body_message": "10% off"},
            )
        self.customer.email_marketing_consent = True
        self.customer.save(update_fields=["email_marketing_consent"])
        with self.captureOnCommitCallbacks(execute=True):
            send_promotional_email(
                user=self.customer,
                subject="Promo",
                template_name="promotional",
                context_data={"headline": "Sale", "body_message": "10% off"},
            )
        self.assertEqual(len(mail.outbox), 1)
