import re
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core import mail
from django.core.exceptions import PermissionDenied, ValidationError
from django.template.loader import render_to_string
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.constants import UserRole
from apps.accounts.models import AccountAuditLog
from apps.accounts.studio_services import (
    create_staff_account,
    save_permission_group,
    toggle_staff_active_status,
    update_staff_account,
)
from apps.addresses.models import CustomerAddress
from apps.cart.models import Cart
from apps.cart.services import add_to_cart
from apps.catalog.models import Category, Product
from apps.orders.constants import InventoryStatus, OrderStatus, PaymentStatus
from apps.orders.models import Order
from apps.orders.services import create_order

User = get_user_model()


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    HIGH_VALUE_CUSTOMER_THRESHOLD="700.00",
    INACTIVE_CUSTOMER_DAYS=90,
)
class StudioCustomerAndStaffTests(TestCase):
    PASSWORD = "StrongPocket3D!2026"

    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_superuser(
            email="super@pocket3d.local",
            password=cls.PASSWORD,
            first_name="Super",
        )
        cls.support_staff = User.objects.create_user(
            email="support@pocket3d.local",
            password=cls.PASSWORD,
            first_name="Support",
            role=UserRole.STAFF,
            is_staff=True,
        )
        cls.support_staff.user_permissions.add(
            Permission.objects.get(codename="view_customer_account"),
            Permission.objects.get(codename="manage_customer_account"),
        )
        cls.hr_staff = User.objects.create_user(
            email="hr@pocket3d.local",
            password=cls.PASSWORD,
            first_name="HR",
            role=UserRole.STAFF,
            is_staff=True,
        )
        cls.hr_staff.user_permissions.add(
            Permission.objects.get(codename="view_staff_account"),
            Permission.objects.get(codename="manage_staff_account"),
            Permission.objects.get(codename="view_customer_account"),
            Permission.objects.get(codename="view_group"),
            Permission.objects.get(codename="add_group"),
            Permission.objects.get(codename="change_group"),
        )

        cls.c_new = User.objects.create_user(
            email="cnew@example.com",
            password=cls.PASSWORD,
            first_name="Ananya",
            last_name="Verma",
            phone_number="9988776655",
            role=UserRole.CUSTOMER,
        )
        cls.c_vip = User.objects.create_user(
            email="cvip@example.com",
            password=cls.PASSWORD,
            first_name="Dev",
            last_name="Mehta",
            phone_number="9111222333",
            role=UserRole.CUSTOMER,
            is_email_verified=True,
        )
        cls.c_old = User.objects.create_user(
            email="cold@example.com",
            password=cls.PASSWORD,
            first_name="Old",
            role=UserRole.CUSTOMER,
        )
        User.objects.filter(pk=cls.c_old.pk).update(
            date_joined=timezone.now() - timedelta(days=120)
        )

        cls.category = Category.objects.create(name="CustCat", slug="custcat")
        cls.product = Product.objects.create(
            category=cls.category,
            name="CustProd",
            slug="custprod",
            sku="CST-1",
            price=Decimal("400.00"),
            stock_quantity=50,
            status="active",
        )
        cls.vip_addr = CustomerAddress.objects.create(
            user=cls.c_vip,
            full_name="Dev Mehta",
            phone_number="9111222333",
            address_line_1="10 MG Road",
            city="Bengaluru",
            state="KA",
            postal_code="560001",
        )
        cart = Cart.objects.create(user=cls.c_vip)
        for _ in range(2):
            add_to_cart(cart=cart, product_id=cls.product.pk, quantity=1)
            order = create_order(
                user=cls.c_vip,
                address_id=cls.vip_addr.pk,
                idempotency_key=uuid4(),
            )
            Order.objects.filter(pk=order.pk).update(
                status=OrderStatus.CONFIRMED,
                payment_status=PaymentStatus.PAID,
                inventory_status=InventoryStatus.COMMITTED,
            )
            cart.items.all().delete()

    def test_customer_list_search_segmentation_and_permissions(self):
        url = reverse("dashboard:customer_list")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.c_new)
        self.assertEqual(self.client.get(url).status_code, 403)

        # Support staff can view/search customers and segment filters
        self.client.force_login(self.support_staff)
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Ananya Verma")
        self.assertContains(res, "Dev Mehta")

        # Search by phone
        phone_res = self.client.get(url, {"search": "9111222333"})
        self.assertContains(phone_res, "cvip@example.com")
        self.assertNotContains(phone_res, "cnew@example.com")

        # Segmentation filters
        self.assertEqual(
            list(self.client.get(url, {"segment": "high_value"}).context["page_obj"]),
            [self.c_vip],
        )
        self.assertEqual(
            list(self.client.get(url, {"segment": "returning"}).context["page_obj"]),
            [self.c_vip],
        )
        self.assertEqual(
            list(self.client.get(url, {"segment": "inactive"}).context["page_obj"]),
            [self.c_old],
        )
        self.assertIn(self.c_new, list(self.client.get(url, {"segment": "new"}).context["page_obj"]))

        # Address & order details hidden without addresses.view_customeraddress / orders.view_order
        detail_url = reverse("dashboard:customer_detail", args=[self.c_vip.pk])
        detail_support = self.client.get(detail_url)
        self.assertNotContains(detail_support, "10 MG Road")
        self.assertNotContains(detail_support, self.c_vip.password)

        # Superuser sees addresses and orders, and never password hash
        self.client.force_login(self.superuser)
        detail_super = self.client.get(detail_url)
        self.assertContains(detail_super, "10 MG Road")
        self.assertContains(detail_super, "P3D-")
        self.assertNotContains(detail_super, self.c_vip.password)

    def test_customer_deactivation_preserves_orders_and_blocks_login(self):
        self.client.force_login(self.support_staff)
        toggle_url = reverse("dashboard:customer_toggle", args=[self.c_vip.pk])
        self.assertEqual(self.client.get(toggle_url).status_code, 405)

        res = self.client.post(toggle_url, {"action": "deactivate"})
        self.assertRedirects(res, reverse("dashboard:customer_detail", args=[self.c_vip.pk]))
        self.c_vip.refresh_from_db()
        self.assertFalse(self.c_vip.is_active)
        self.assertEqual(Order.objects.filter(user=self.c_vip).count(), 2)
        self.assertTrue(
            AccountAuditLog.objects.filter(
                actor=self.support_staff,
                target_user=self.c_vip,
                action="customer_deactivate",
            ).exists()
        )

        # Deactivated customer cannot sign in
        self.client.logout()
        login_res = self.client.post(
            reverse("customer:login"),
            {"email": self.c_vip.email, "password": self.PASSWORD},
        )
        self.assertEqual(login_res.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

        # Cannot target staff account via customer toggle
        self.client.force_login(self.support_staff)
        self.client.post(
            reverse("dashboard:customer_toggle", args=[self.superuser.pk]),
            {"action": "deactivate"},
        )
        self.superuser.refresh_from_db()
        self.assertTrue(self.superuser.is_active)

    def test_staff_creation_setup_workflow_and_escalation_prevention(self):
        # Support staff cannot access staff management
        self.client.force_login(self.support_staff)
        self.assertEqual(self.client.get(reverse("dashboard:staff_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:staff_create")).status_code, 403)

        # HR staff cannot grant permissions they do not hold (e.g. orders.change_order)
        perm_unheld = Permission.objects.get(codename="change_order")
        with self.assertRaises(PermissionDenied):
            create_staff_account(
                actor=self.hr_staff,
                email="escalate1@pocket3d.local",
                first_name="Esc",
                role=UserRole.STAFF,
                permissions=[perm_unheld],
            )

        # HR staff cannot create ADMIN / superuser
        with self.assertRaises(PermissionDenied):
            create_staff_account(
                actor=self.hr_staff,
                email="escalate2@pocket3d.local",
                first_name="Esc2",
                role=UserRole.ADMIN,
                is_superuser=True,
            )

        # HR staff cannot create a Group with unheld permissions
        self.client.force_login(self.hr_staff)
        bad_group_res = self.client.post(
            reverse("dashboard:group_create"),
            {"name": "IllegalGroup", "permissions": [perm_unheld.pk]},
        )
        self.assertEqual(bad_group_res.status_code, 200)
        self.assertFalse(Group.objects.filter(name="IllegalGroup").exists())

        # HR staff CAN create Group & Staff with held permissions (e.g. view_customer_account)
        perm_held = Permission.objects.get(codename="view_customer_account")
        grp_res = self.client.post(
            reverse("dashboard:group_create"),
            {"name": "CustomerReaders", "permissions": [perm_held.pk]},
        )
        self.assertRedirects(grp_res, reverse("dashboard:group_list"))
        grp = Group.objects.get(name="CustomerReaders")

        with self.captureOnCommitCallbacks(execute=True):
            staff_res = self.client.post(
                reverse("dashboard:staff_create"),
                {
                    "email": "newstaff@pocket3d.local",
                    "first_name": "Sam",
                    "last_name": "Lee",
                    "role": UserRole.STAFF,
                    "is_active": True,
                    "groups": [grp.pk],
                    "send_invite": True,
                },
            )
        new_staff = User.objects.get(email="newstaff@pocket3d.local")
        self.assertRedirects(staff_res, reverse("dashboard:staff_detail", args=[new_staff.pk]))
        self.assertFalse(new_staff.has_usable_password())
        self.assertTrue(new_staff.has_perm("accounts.view_customer_account"))
        self.assertEqual(len(mail.outbox), 1)

        # New staff sets password via invitation link and logs into Studio
        match = re.search(r"/studio/setup-password/([^/]+)/([^/\s]+)/", mail.outbox[0].body)
        self.assertIsNotNone(match)
        setup_url = reverse(
            "dashboard:staff_setup_password",
            kwargs={"uidb64": match.group(1), "token": match.group(2)},
        )
        self.client.logout()
        pw = "StaffPass3D!2026"
        set_res = self.client.post(setup_url, {"new_password1": pw, "new_password2": pw})
        self.assertRedirects(set_res, reverse("dashboard:login"))
        login_res = self.client.post(
            reverse("dashboard:login"),
            {"email": "newstaff@pocket3d.local", "password": pw},
        )
        self.assertRedirects(login_res, reverse("dashboard:overview"))

        # HR staff cannot modify superuser account
        self.client.force_login(self.hr_staff)
        self.assertEqual(
            self.client.get(reverse("dashboard:staff_update", args=[self.superuser.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("dashboard:staff_toggle", args=[self.superuser.pk]),
                {"action": "deactivate"},
            ).status_code,
            403,
        )

    def test_last_active_superuser_and_self_protection(self):
        # Cannot deactivate self
        with self.assertRaises(ValidationError):
            toggle_staff_active_status(
                actor=self.superuser,
                staff_id=self.superuser.pk,
                is_active=False,
            )

        # Second superuser exists -> still cannot remove last remaining active superuser
        other_admin = create_staff_account(
            actor=self.superuser,
            email="admin2@pocket3d.local",
            first_name="Admin2",
            role=UserRole.ADMIN,
            is_superuser=True,
            send_invite=False,
        )
        # Deactivating admin2 succeeds because superuser is still active
        toggle_staff_active_status(actor=self.superuser, staff_id=other_admin.pk, is_active=False)
        other_admin.refresh_from_db()
        self.assertFalse(other_admin.is_active)

        # Now superuser is the last active superuser -> cannot demote self or remove superuser via other actor
        with self.assertRaises(ValidationError):
            update_staff_account(
                actor=self.superuser,
                staff_id=self.superuser.pk,
                first_name="Super",
                role=UserRole.ADMIN,
                is_active=True,
                is_superuser=False,
            )

    def test_sidebar_replaces_customers_placeholder_and_matches_permissions(self):
        html_full = render_to_string(
            "dashboard/components/sidebar.html",
            {
                "perms": {
                    "accounts": {
                        "view_customer_account": True,
                        "view_staff_account": True,
                    },
                    "auth": {"view_group": True},
                },
                "request": SimpleNamespace(
                    user=self.superuser,
                    resolver_match=SimpleNamespace(namespace="dashboard", url_name="customer_list"),
                ),
            },
        )
        self.assertNotIn('<span class="nav-link disabled">Customers</span>', html_full)
        self.assertEqual(html_full.count(reverse("dashboard:customer_list")), 1)
        self.assertEqual(html_full.count(reverse("dashboard:staff_list")), 1)
        self.assertEqual(html_full.count(reverse("dashboard:group_list")), 1)

        html_restricted = render_to_string(
            "dashboard/components/sidebar.html",
            {
                "perms": {
                    "accounts": {
                        "view_customer_account": True,
                        "view_staff_account": False,
                    },
                    "auth": {"view_group": False},
                },
                "request": SimpleNamespace(
                    user=self.support_staff,
                    resolver_match=SimpleNamespace(namespace="dashboard", url_name="customer_list"),
                ),
            },
        )
        self.assertIn(reverse("dashboard:customer_list"), html_restricted)
        self.assertNotIn(reverse("dashboard:staff_list"), html_restricted)
        self.assertNotIn(reverse("dashboard:group_list"), html_restricted)

        # Analytics includes customer segmentation
        self.client.force_login(self.superuser)
        ana = self.client.get(reverse("dashboard:analytics"))
        self.assertContains(ana, "Customer segmentation")
