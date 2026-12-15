from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.template.loader import render_to_string
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.notifications.constants import DeliveryStatus, NotificationAudience, NotificationCategory
from apps.notifications.models import EmailNotification, Notification, validate_internal_path
from apps.notifications.services import create_in_app_notification

User = get_user_model()


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class InAppNotificationsAndAdminTests(TestCase):
    PASSWORD = "StrongPocket3D!2026"

    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            email="inapp-c1@example.com",
            password=cls.PASSWORD,
            role="customer",
        )
        cls.other = User.objects.create_user(
            email="inapp-c2@example.com",
            password=cls.PASSWORD,
            role="customer",
        )
        cls.admin = User.objects.create_superuser(
            email="inapp-admin@example.com",
            password=cls.PASSWORD,
        )
        cls.staff_no_perm = User.objects.create_user(
            email="inapp-staff-no@example.com",
            password=cls.PASSWORD,
            role="staff",
            is_staff=True,
        )
        cls.staff_view_only = User.objects.create_user(
            email="inapp-staff-view@example.com",
            password=cls.PASSWORD,
            role="staff",
            is_staff=True,
        )
        cls.staff_view_only.user_permissions.add(
            Permission.objects.get(codename="view_emailnotification")
        )

    def test_customer_notification_ownership_read_and_header_integration(self):
        n1 = create_in_app_notification(
            user=self.customer,
            audience=NotificationAudience.CUSTOMER,
            notification_type="order",
            title="Order shipped",
            message="On the way",
            action_url="/account/orders/",
        )
        n2 = create_in_app_notification(
            user=self.other,
            audience=NotificationAudience.CUSTOMER,
            notification_type="order",
            title="Other order",
            message="Private",
            action_url="/account/orders/",
        )
        # External link rejected
        with self.assertRaises(ValidationError):
            validate_internal_path("https://evil.example/")
        with self.assertRaises(ValidationError):
            validate_internal_path("//evil.example/")

        self.client.force_login(self.customer)
        # Header and dashboard show unread count = 1
        dash = self.client.get(reverse("customer:dashboard"))
        self.assertEqual(dash.context["unread_notification_count"], 1)
        self.assertContains(dash, reverse("notifications:list"))

        list_res = self.client.get(reverse("notifications:list"))
        self.assertContains(list_res, "Order shipped")
        self.assertNotContains(list_res, "Other order")

        # IDOR: customer cannot mark other customer's notification read
        idor = self.client.post(reverse("notifications:mark_read", args=[n2.pk]))
        self.assertEqual(idor.status_code, 404)
        n2.refresh_from_db()
        self.assertFalse(n2.is_read)

        # Mark own notification read
        self.client.post(reverse("notifications:mark_read", args=[n1.pk]))
        n1.refresh_from_db()
        self.assertTrue(n1.is_read)

        # Mark all as read
        create_in_app_notification(
            user=self.customer,
            audience=NotificationAudience.CUSTOMER,
            notification_type="order",
            title="Another",
            message="Test",
        )
        self.client.post(reverse("notifications:mark_all_read"))
        self.assertEqual(
            Notification.objects.filter(user=self.customer, is_read=False).count(),
            0,
        )

    def test_studio_email_administration_permissions_and_safe_retry(self):
        failed_log = EmailNotification.objects.create(
            user=self.customer,
            recipient_email=self.customer.email,
            category=NotificationCategory.TRANSACTIONAL,
            event_type="order.placed",
            subject="Order received: P3D-1",
            template_name="order_event",
            context_data={"order_number": "P3D-1", "headline": "Received", "body_message": "Thanks"},
            status=DeliveryStatus.FAILED,
            attempt_count=5,
            max_attempts=5,
            last_error="OSError: Temporary outage",
            is_retryable=True,
        )
        sec_log = EmailNotification.objects.create(
            user=self.customer,
            recipient_email=self.customer.email,
            category=NotificationCategory.SECURITY,
            event_type="account.password_reset",
            subject="Reset your Pocket3D password",
            template_name="password_reset",
            context_data={},
            status=DeliveryStatus.FAILED,
            attempt_count=1,
            max_attempts=1,
            is_retryable=False,
        )

        list_url = reverse("dashboard:email_log_list")
        retry_url = reverse("dashboard:email_log_retry", args=[failed_log.pk])

        # Guest -> 302, customer -> 403, staff without perm -> 403
        self.assertEqual(self.client.get(list_url).status_code, 302)
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(list_url).status_code, 403)
        self.client.force_login(self.staff_no_perm)
        self.assertEqual(self.client.get(list_url).status_code, 403)

        # View-only staff can inspect, cannot retry
        self.client.force_login(self.staff_view_only)
        self.assertEqual(self.client.get(list_url).status_code, 200)
        self.assertEqual(self.client.post(retry_url).status_code, 403)

        # Admin can retry transactional email, CANNOT retry security token email
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(retry_url).status_code, 405)
        res = self.client.post(retry_url)
        self.assertRedirects(res, reverse("dashboard:email_log_detail", args=[failed_log.pk]))
        failed_log.refresh_from_db()
        self.assertEqual(failed_log.status, DeliveryStatus.SENT)

        sec_res = self.client.post(reverse("dashboard:email_log_retry", args=[sec_log.pk]), follow=True)
        self.assertContains(sec_res, "cannot be manually retried")

        # Staff operational alerts view works & sidebar renders Email Logs once
        alert = create_in_app_notification(
            user=self.admin,
            audience=NotificationAudience.STAFF,
            notification_type="low_stock",
            title="Low stock alert",
            message="2 left",
            action_url="/studio/products/",
        )
        alerts_res = self.client.get(reverse("dashboard:staff_notifications"))
        self.assertContains(alerts_res, "Low stock alert")
        self.client.post(reverse("dashboard:staff_notification_read", args=[alert.pk]))
        alert.refresh_from_db()
        self.assertTrue(alert.is_read)

        sidebar_html = render_to_string(
            "dashboard/components/sidebar.html",
            {
                "perms": {"notifications": {"view_emailnotification": True}},
                "request": SimpleNamespace(
                    user=self.admin,
                    resolver_match=SimpleNamespace(namespace="dashboard", url_name="email_log_list"),
                ),
            },
        )
        self.assertEqual(sidebar_html.count(list_url), 1)
