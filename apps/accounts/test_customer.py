from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse


User = get_user_model()


class CustomerAccountTests(TestCase):

    PASSWORD = "StrongPocket3D!2026"

    @classmethod
    def setUpTestData(cls):

        cls.customer = User.objects.create_user(
            email="customer@example.com",
            password=cls.PASSWORD,
            first_name="Test",
            last_name="Customer",
            role="customer",
        )

        cls.admin = User.objects.create_superuser(
            email="admin@example.com",
            password=cls.PASSWORD,
        )

    def registration_data(self, **overrides):

        data = {
            "first_name": "New",
            "last_name": "Customer",
            "email": "new@example.com",
            "password1": self.PASSWORD,
            "password2": self.PASSWORD,
        }

        data.update(overrides)

        return data

    def test_registration_page_loads(self):

        response = self.client.get(
            reverse("customer:register")
        )

        self.assertEqual(response.status_code, 200)

    def test_customer_registration(self):

        response = self.client.post(
            reverse("customer:register"),
            self.registration_data(),
        )

        self.assertRedirects(
            response,
            reverse("customer:login"),
        )

        user = User.objects.get(
            email="new@example.com"
        )

        self.assertEqual(user.role, "customer")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

        self.assertTrue(
            user.check_password(self.PASSWORD)
        )

    def test_registration_prevents_role_escalation(self):

        response = self.client.post(
            reverse("customer:register"),
            self.registration_data(
                role="admin",
                is_staff=True,
                is_superuser=True,
            ),
        )

        self.assertEqual(response.status_code, 302)

        user = User.objects.get(
            email="new@example.com"
        )

        self.assertEqual(user.role, "customer")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_duplicate_email_rejected(self):

        response = self.client.post(
            reverse("customer:register"),
            self.registration_data(
                email="CUSTOMER@example.com"
            ),
        )

        self.assertEqual(response.status_code, 200)

        self.assertIn(
            "email",
            response.context["form"].errors,
        )

    def test_password_mismatch_rejected(self):

        response = self.client.post(
            reverse("customer:register"),
            self.registration_data(
                password2="DifferentPassword!123"
            ),
        )

        self.assertEqual(response.status_code, 200)

        self.assertIn(
            "password2",
            response.context["form"].errors,
        )

    def test_weak_password_rejected(self):

        response = self.client.post(
            reverse("customer:register"),
            self.registration_data(
                password1="123",
                password2="123",
            ),
        )

        self.assertIn(
            "password1",
            response.context["form"].errors,
        )

    def test_customer_login(self):

        response = self.client.post(
            reverse("customer:login"),
            {
                "email": self.customer.email,
                "password": self.PASSWORD,
            },
        )

        self.assertRedirects(
            response,
            reverse("customer:dashboard"),
        )

        self.assertEqual(
            int(self.client.session["_auth_user_id"]),
            self.customer.pk,
        )

    def test_invalid_password_rejected(self):

        response = self.client.post(
            reverse("customer:login"),
            {
                "email": self.customer.email,
                "password": "incorrect",
            },
        )

        self.assertEqual(response.status_code, 200)

        self.assertNotIn(
            "_auth_user_id",
            self.client.session,
        )

    def test_admin_cannot_use_customer_login(self):

        response = self.client.post(
            reverse("customer:login"),
            {
                "email": self.admin.email,
                "password": self.PASSWORD,
            },
        )

        self.assertEqual(response.status_code, 200)

        self.assertNotIn(
            "_auth_user_id",
            self.client.session,
        )

    def test_dashboard_requires_login(self):

        response = self.client.get(
            reverse("customer:dashboard")
        )

        self.assertEqual(response.status_code, 302)

        self.assertTrue(
            response.url.startswith(
                reverse("customer:login")
            )
        )

    def test_customer_dashboard_loads(self):

        self.client.force_login(self.customer)

        response = self.client.get(
            reverse("customer:dashboard")
        )

        self.assertEqual(response.status_code, 200)

    def test_admin_cannot_access_customer_dashboard(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("customer:dashboard")
        )

        self.assertEqual(response.status_code, 403)

    def test_customer_profile_update(self):

        self.client.force_login(self.customer)

        response = self.client.post(
            reverse("customer:profile"),
            {
                "first_name": "Updated",
                "last_name": "Customer",
                "phone_number": "9876543210",
                "email": "changed@example.com",
                "is_staff": True,
            },
        )

        self.assertRedirects(
            response,
            reverse("customer:profile"),
        )

        self.customer.refresh_from_db()

        self.assertEqual(
            self.customer.first_name,
            "Updated",
        )

        self.assertEqual(
            self.customer.email,
            "customer@example.com",
        )

        self.assertFalse(self.customer.is_staff)

    def test_logout_requires_post(self):

        self.client.force_login(self.customer)

        response = self.client.get(
            reverse("customer:logout")
        )

        self.assertEqual(response.status_code, 405)

    def test_customer_logout(self):

        self.client.force_login(self.customer)

        response = self.client.post(
            reverse("customer:logout")
        )

        self.assertRedirects(
            response,
            reverse("storefront:home"),
        )

        self.assertNotIn(
            "_auth_user_id",
            self.client.session,
        )

    def test_external_redirect_rejected(self):

        response = self.client.post(
            reverse("customer:login"),
            {
                "email": self.customer.email,
                "password": self.PASSWORD,
                "next": "https://example.org/",
            },
        )

        self.assertRedirects(
            response,
            reverse("customer:dashboard"),
        )

    def test_internal_redirect_allowed(self):

        response = self.client.post(
            reverse("customer:login"),
            {
                "email": self.customer.email,
                "password": self.PASSWORD,
                "next": reverse("storefront:shop"),
            },
        )

        self.assertRedirects(
            response,
            reverse("storefront:shop"),
        )

    def test_registration_requires_csrf(self):

        client = Client(enforce_csrf_checks=True)

        response = client.post(
            reverse("customer:register"),
            self.registration_data(),
        )

        self.assertEqual(response.status_code, 403)

    def test_inactive_customer_cannot_login(self):

        self.customer.is_active = False

        self.customer.save(
            update_fields=["is_active"]
        )

        response = self.client.post(
            reverse("customer:login"),
            {
                "email": self.customer.email,
                "password": self.PASSWORD,
            },
        )

        self.assertEqual(response.status_code, 200)

        self.assertNotIn(
            "_auth_user_id",
            self.client.session,
        )