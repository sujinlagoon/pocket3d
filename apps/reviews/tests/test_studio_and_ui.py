from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from apps.addresses.models import CustomerAddress
from apps.cart.models import Cart
from apps.cart.services import add_to_cart
from apps.catalog.constants import ProductStatus
from apps.catalog.models import Category, Product
from apps.orders.constants import InventoryStatus, OrderStatus, PaymentStatus
from apps.orders.models import Order
from apps.orders.services import create_order
from apps.reviews.constants import ReviewStatus
from apps.reviews.models import ProductReview
from apps.reviews.services import create_review, moderate_review

User = get_user_model()


class StorefrontAndStudioReviewTests(TestCase):
    PASSWORD = "StrongPocket3D!2026"

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            email="rev-studio-admin@example.com",
            password=cls.PASSWORD,
        )
        cls.staff_no_perm = User.objects.create_user(
            email="rev-staff-noperm@example.com",
            password=cls.PASSWORD,
            role="staff",
            is_staff=True,
        )
        cls.staff_view_only = User.objects.create_user(
            email="rev-staff-view@example.com",
            password=cls.PASSWORD,
            role="staff",
            is_staff=True,
        )
        cls.staff_view_only.user_permissions.add(
            Permission.objects.get(codename="view_productreview")
        )
        cls.customer = User.objects.create_user(
            email="rev-ui-buyer@example.com",
            password=cls.PASSWORD,
            first_name="Meera",
            last_name="Nair",
            role="customer",
        )
        cls.other_customer = User.objects.create_user(
            email="rev-ui-other@example.com",
            password=cls.PASSWORD,
            first_name="Arjun",
            role="customer",
        )
        cls.category = Category.objects.create(name="Home", slug="home", is_active=True)
        cls.product = Product.objects.create(
            category=cls.category,
            name="Geometric Vase",
            slug="geometric-vase",
            sku="GEO-1",
            price=Decimal("450.00"),
            stock_quantity=20,
            status=ProductStatus.ACTIVE,
            is_featured=True,
        )
        cls.address = CustomerAddress.objects.create(
            user=cls.customer,
            full_name="Meera Nair",
            phone_number="9876543210",
            address_line_1="10 Beach Rd",
            city="Chennai",
            state="TN",
            postal_code="600001",
        )
        cart = Cart.objects.create(user=cls.customer)
        add_to_cart(cart=cart, product_id=cls.product.pk, quantity=1)
        cls.delivered_order = create_order(
            user=cls.customer,
            address_id=cls.address.pk,
            idempotency_key=uuid4(),
        )
        Order.objects.filter(pk=cls.delivered_order.pk).update(
            status=OrderStatus.DELIVERED,
            payment_status=PaymentStatus.PAID,
            inventory_status=InventoryStatus.COMMITTED,
        )

    def test_public_visibility_privacy_and_product_card_compatibility(self):
        # Product card works cleanly with 0 reviews
        home_0 = self.client.get(reverse("storefront:home"))
        self.assertEqual(home_0.status_code, 200)
        self.assertContains(home_0, "Geometric Vase")
        self.assertNotContains(home_0, 'class="product-card-rating"')

        # Customer submits review via POST -> starts PENDING, hidden publicly
        self.client.force_login(self.customer)
        sub_res = self.client.post(
            reverse("reviews:submit", args=[self.product.pk]),
            {
                "rating": 5,
                "title": "Stunning finish",
                "description": "Looks wonderful on my desk.",
            },
        )
        self.assertEqual(sub_res.status_code, 302)
        review = ProductReview.objects.get()
        self.assertEqual(review.status, ReviewStatus.PENDING)

        # Public (guest) does NOT see pending review or private customer email
        self.client.logout()
        detail_pending = self.client.get(
            reverse("storefront:product_detail", args=[self.product.slug])
        )
        self.assertNotContains(detail_pending, "Stunning finish")
        self.assertNotContains(detail_pending, self.customer.email)
        self.assertContains(detail_pending, "No reviews yet.")

        # Approve with official merchant response -> visible on product detail, shop, and home cards
        moderate_review(
            review_id=review.pk,
            actor=self.admin,
            action="approve",
            merchant_response="Thank you for choosing Pocket3D!",
        )

        detail_approved = self.client.get(
            reverse("storefront:product_detail", args=[self.product.slug])
        )
        self.assertContains(detail_approved, "Stunning finish")
        self.assertContains(detail_approved, "Verified Purchase")
        self.assertContains(detail_approved, "Pocket3D Response")
        self.assertContains(detail_approved, "Thank you for choosing Pocket3D!")
        self.assertContains(detail_approved, "Meera N.")
        self.assertNotContains(detail_approved, self.customer.email)
        self.assertContains(detail_approved, 'name="viewport"')

        shop_res = self.client.get(reverse("storefront:shop"))
        self.assertContains(shop_res, 'class="product-card-rating"')
        self.assertContains(shop_res, "5.0")

        home_res = self.client.get(reverse("storefront:home"))
        self.assertContains(home_res, 'class="product-card-rating"')

    def test_customer_order_detail_and_account_my_reviews_and_idor(self):
        self.client.force_login(self.customer)
        order_res = self.client.get(
            reverse("orders:detail", args=[self.delivered_order.pk])
        )
        self.assertContains(order_res, "Write a review")

        review = create_review(
            user=self.customer,
            product=self.product,
            rating=4,
            title="Solid stand",
            description="Sturdy build.",
        )
        order_res_after = self.client.get(
            reverse("orders:detail", args=[self.delivered_order.pk])
        )
        self.assertContains(order_res_after, "Review: Pending")

        dash_res = self.client.get(reverse("customer:dashboard"))
        self.assertContains(dash_res, reverse("reviews:my_reviews"))

        my_res = self.client.get(reverse("reviews:my_reviews"))
        self.assertContains(my_res, "Solid stand")

        # IDOR: other customer cannot edit Meera's review via POST
        self.client.force_login(self.other_customer)
        idor_res = self.client.post(
            reverse("reviews:edit", args=[review.pk]),
            {"rating": 1, "title": "Spoof", "description": "Spoof"},
        )
        self.assertEqual(idor_res.status_code, 404)
        review.refresh_from_db()
        self.assertEqual(review.title, "Solid stand")

    def test_studio_moderation_permissions_immutability_sidebar_and_analytics(self):
        review = create_review(
            user=self.customer,
            product=self.product,
            rating=5,
            title="Original title",
            description="Original description",
        )

        list_url = reverse("dashboard:review_list")
        detail_url = reverse("dashboard:review_detail", args=[review.pk])
        mod_url = reverse("dashboard:review_moderate", args=[review.pk])

        # Guest -> 302
        self.assertEqual(self.client.get(list_url).status_code, 302)
        # Customer -> 403
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(list_url).status_code, 403)
        # Staff without perm -> 403
        self.client.force_login(self.staff_no_perm)
        self.assertEqual(self.client.get(list_url).status_code, 403)
        # View-only staff -> 200 on list/detail, 403 on moderate
        self.client.force_login(self.staff_view_only)
        self.assertEqual(self.client.get(list_url).status_code, 200)
        self.assertEqual(self.client.get(detail_url).status_code, 200)
        self.assertEqual(self.client.post(mod_url, {"action": "approve"}).status_code, 403)

        # Admin moderates; customer-authored fields remain untouched even if extra POST params are injected
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(mod_url).status_code, 405)
        mod_res = self.client.post(
            mod_url,
            {
                "action": "approve",
                "moderation_reason": "Looks great",
                "merchant_response": "Thank you!",
                "title": "Tampered by staff",
                "description": "Tampered body",
                "rating": 1,
            },
        )
        self.assertRedirects(mod_res, detail_url)
        review.refresh_from_db()
        self.assertEqual(review.status, ReviewStatus.APPROVED)
        self.assertEqual(review.title, "Original title")
        self.assertEqual(review.description, "Original description")
        self.assertEqual(review.rating, 5)
        self.assertEqual(review.moderation_audits.count(), 1)

        # Sidebar renders Reviews link once when permitted, hidden when unpermitted
        sidebar_ok = render_to_string(
            "dashboard/components/sidebar.html",
            {
                "perms": {"reviews": {"view_productreview": True}},
                "request": SimpleNamespace(
                    user=self.admin,
                    resolver_match=SimpleNamespace(namespace="dashboard", url_name="review_list"),
                ),
            },
        )
        self.assertEqual(sidebar_ok.count(list_url), 1)
        sidebar_no = render_to_string(
            "dashboard/components/sidebar.html",
            {
                "perms": {"reviews": {"view_productreview": False}},
                "request": SimpleNamespace(
                    user=self.staff_no_perm,
                    resolver_match=SimpleNamespace(namespace="dashboard", url_name="overview"),
                ),
            },
        )
        self.assertNotIn(list_url, sidebar_no)

        # Analytics includes review summary & XLSX Reviews sheet
        ana_res = self.client.get(reverse("dashboard:analytics"), {"period": "today"})
        self.assertEqual(ana_res.status_code, 200)
        self.assertEqual(ana_res.context["review_approved_count"], 1)
        self.assertEqual(ana_res.context["review_avg_rating"], Decimal("5.00"))
        self.assertContains(ana_res, "Product rating summary")

        xlsx_res = self.client.get(reverse("dashboard:analytics"), {"period": "today", "export": "xlsx"})
        wb = load_workbook(BytesIO(xlsx_res.content))
        self.assertIn("Reviews", wb.sheetnames)
        self.assertEqual(wb["Reviews"]["A2"].value, "Geometric Vase")
