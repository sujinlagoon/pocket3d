import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.customer_services import make_email_verification_token
from apps.notifications.models import EmailNotification

User = get_user_model()


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_VERIFICATION_MAX_AGE=3600,
    EMAIL_VERIFICATION_RESEND_COOLDOWN=60,
    EMAIL_VERIFICATION_MAX_PER_HOUR=2,
)
class AccountSecurityEmailTests(TestCase):
    PASSWORD = "StrongPocket3D!2026"

    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            email="sec-cust@example.com",
            password=cls.PASSWORD,
            first_name="Kiran",
            role="customer",
        )
        cls.admin = User.objects.create_superuser(
            email="sec-admin@example.com",
            password=cls.PASSWORD,
        )

    def test_registration_sends_verification_and_existing_unverified_can_login(self):
        with self.captureOnCommitCallbacks(execute=True):
            res = self.client.post(
                reverse("customer:register"),
                {
                    "first_name": "Neha",
                    "last_name": "Patel",
                    "email": "neha@example.com",
                    "password1": self.PASSWORD,
                    "password2": self.PASSWORD,
                },
            )
        self.assertRedirects(res, reverse("customer:login"))
        user = User.objects.get(email="neha@example.com")
        self.assertFalse(user.is_email_verified)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("verify your", mail.outbox[0].subject.lower())

        # Unverified customer can still sign in safely without being locked out
        login_res = self.client.post(
            reverse("customer:login"),
            {"email": "neha@example.com", "password": self.PASSWORD},
        )
        self.assertRedirects(login_res, reverse("customer:dashboard"))
        user.refresh_from_db()
        self.assertFalse(user.is_email_verified)

        # Extract token URL and verify
        match = re.search(r"/account/verify-email/([^/\s]+)/", mail.outbox[0].body)
        self.assertIsNotNone(match)
        verify_url = reverse("customer:verify_email", kwargs={"token": match.group(1)})
        v_res = self.client.get(verify_url)
        self.assertEqual(v_res.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.is_email_verified)

        # Reuse of verification link cannot re-verify
        reuse_res = self.client.get(verify_url)
        self.assertContains(reuse_res, "Already verified")

    def test_verification_token_expiry_and_tampering(self):
        token = make_email_verification_token(self.customer)
        # Tampered token rejected
        bad_res = self.client.get(reverse("customer:verify_email", kwargs={"token": token + "x"}))
        self.assertContains(bad_res, "invalid or has expired")
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.is_email_verified)

        # Expired token rejected
        with override_settings(EMAIL_VERIFICATION_MAX_AGE=-1):
            exp_res = self.client.get(reverse("customer:verify_email", kwargs={"token": token}))
        self.assertContains(exp_res, "invalid or has expired")
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.is_email_verified)

    def test_resend_verification_rate_limiting_and_enumeration_prevention(self):
        self.client.force_login(self.customer)
        with self.captureOnCommitCallbacks(execute=True):
            r1 = self.client.post(reverse("customer:resend_verification"))
        self.assertRedirects(r1, reverse("customer:profile"))
        self.assertEqual(len(mail.outbox), 1)

        # Immediate second resend hits cooldown
        with self.captureOnCommitCallbacks(execute=True):
            r2 = self.client.post(reverse("customer:resend_verification"), follow=True)
        self.assertEqual(len(mail.outbox), 1)
        self.assertContains(r2, "Please wait")

        # Age the log beyond cooldown, test hourly cap (=2)
        EmailNotification.objects.filter(recipient_email=self.customer.email).update(
            created_at=timezone.now() - timedelta(minutes=5)
        )
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("customer:resend_verification"))
        self.assertEqual(len(mail.outbox), 2)

        EmailNotification.objects.filter(recipient_email=self.customer.email).update(
            created_at=timezone.now() - timedelta(minutes=3)
        )
        with self.captureOnCommitCallbacks(execute=True):
            r3 = self.client.post(reverse("customer:resend_verification"), follow=True)
        self.assertEqual(len(mail.outbox), 2)
        self.assertContains(r3, "Too many verification requests")

        # Anonymous resend gives identical non-enumerating response for unknown & known emails
        self.client.logout()
        anon_unknown = self.client.post(
            reverse("customer:resend_verification"),
            {"email": "nonexistent@example.com"},
            follow=True,
        )
        anon_known = self.client.post(
            reverse("customer:resend_verification"),
            {"email": self.customer.email},
            follow=True,
        )
        self.assertContains(anon_unknown, "If an eligible unverified account exists")
        self.assertContains(anon_known, "If an eligible unverified account exists")

    def test_password_reset_enumeration_prevention_and_single_use(self):
        # Unknown email and admin email produce identical redirect & zero emails
        with self.captureOnCommitCallbacks(execute=True):
            r_unknown = self.client.post(
                reverse("customer:password_reset"),
                {"email": "unknown@example.com"},
            )
            r_admin = self.client.post(
                reverse("customer:password_reset"),
                {"email": self.admin.email},
            )
        self.assertRedirects(r_unknown, reverse("customer:password_reset_done"))
        self.assertRedirects(r_admin, reverse("customer:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

        # Valid customer receives reset email
        with self.captureOnCommitCallbacks(execute=True):
            r_valid = self.client.post(
                reverse("customer:password_reset"),
                {"email": self.customer.email},
            )
        self.assertRedirects(r_valid, reverse("customer:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

        # Security token is NOT stored in EmailNotification DB logs
        log = EmailNotification.objects.get(event_type="account.password_reset")
        self.assertEqual(log.context_data, {})
        self.assertFalse(log.is_retryable)

        match = re.search(r"/account/password-reset/confirm/([^/]+)/([^/\s]+)/", mail.outbox[0].body)
        self.assertIsNotNone(match)
        confirm_url = reverse(
            "customer:password_reset_confirm",
            kwargs={"uidb64": match.group(1), "token": match.group(2)},
        )

        # Set new password -> sends confirmation email & invalidates reset token
        new_pw = "NewStrongPocket3D!2026"
        with self.captureOnCommitCallbacks(execute=True):
            c_res = self.client.post(
                confirm_url,
                {"new_password1": new_pw, "new_password2": new_pw},
            )
        self.assertRedirects(c_res, reverse("customer:password_reset_complete"))
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.check_password(new_pw))
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("password was changed", mail.outbox[1].subject.lower())

        # Token cannot be reused after password change
        reuse_res = self.client.get(confirm_url)
        self.assertContains(reuse_res, "Reset link expired")

    def test_authenticated_password_change_confirmation(self):
        self.client.force_login(self.customer)
        new_pw = "ChangedPass3D!2026"
        with self.captureOnCommitCallbacks(execute=True):
            res = self.client.post(
                reverse("customer:password_change"),
                {
                    "old_password": self.PASSWORD,
                    "new_password1": new_pw,
                    "new_password2": new_pw,
                },
            )
        self.assertRedirects(res, reverse("customer:profile"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("password was changed", mail.outbox[0].subject.lower())
