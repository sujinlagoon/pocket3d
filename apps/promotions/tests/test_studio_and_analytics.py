from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook
from PIL import Image

from apps.addresses.models import CustomerAddress
from apps.cart.models import Cart
from apps.cart.services import add_to_cart
from apps.catalog.models import Category, Product
from apps.orders.constants import OrderStatus, PaymentStatus
from apps.orders.models import Order
from apps.orders.services import create_order
from apps.payments.models import PaymentMethod
from apps.promotions.constants import BannerLocation, DiscountType, EligibilityScope, RedemptionStatus
from apps.promotions.models import Coupon, CouponRedemption, PromotionalBanner

User = get_user_model()


def make_png_bytes():
    buf = BytesIO()
    Image.new("RGB", (200, 100), color=(23, 23, 23)).save(buf, format="PNG")
    return buf.getvalue()


@override_settings(
    CHECKOUT_CURRENCY="INR",
    CHECKOUT_STANDARD_SHIPPING="49.00",
    CHECKOUT_FREE_SHIPPING_THRESHOLD="999.00",
)
class StudioPromotionsAndAnalyticsTests(TestCase):
    PASSWORD = "StrongPocket3D!2026"

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            email="studio-promo-admin@example.com",
            password=cls.PASSWORD,
        )
        cls.staff_no_perms = User.objects.create_user(
            email="staff-noperm@example.com",
            password=cls.PASSWORD,
            role="staff",
            is_staff=True,
        )
        cls.staff_view_only = User.objects.create_user(
            email="staff-view@example.com",
            password=cls.PASSWORD,
            role="staff",
            is_staff=True,
        )
        cls.staff_view_only.user_permissions.add(
            Permission.objects.get(codename="view_coupon"),
            Permission.objects.get(codename="view_promotionalbanner"),
        )
        cls.customer = User.objects.create_user(
            email="analytics-buyer@example.com",
            password=cls.PASSWORD,
            role="customer",
        )
        cls.category = Category.objects.create(name="StudioCat", slug="studiocat", is_active=True)
        cls.product = Product.objects.create(
            category=cls.category,
            name="Analytic Vase",
            slug="analytic-vase",
            sku="ANA-1",
            price=Decimal("500.00"),
            stock_quantity=50,
            status="active",
        )
        cls.address = CustomerAddress.objects.create(
            user=cls.customer,
            full_name="Buyer",
            phone_number="9876543210",
            address_line_1="10 St",
            city="Chennai",
            state="TN",
            postal_code="600001",
        )

    def test_studio_permissions_and_destructive_delete_protection(self):
        urls = [
            reverse("dashboard:coupon_list"),
            reverse("dashboard:coupon_create"),
            reverse("dashboard:banner_list"),
            reverse("dashboard:banner_create"),
        ]
        # Guest redirected
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 302)

        # Customer denied
        self.client.force_login(self.customer)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403)

        # Staff without perms denied
        self.client.force_login(self.staff_no_perms)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403)

        # View-only staff can list, cannot create
        self.client.force_login(self.staff_view_only)
        self.assertEqual(self.client.get(reverse("dashboard:coupon_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:coupon_create")).status_code, 403)

        # Admin can create, toggle, edit, and cannot delete referenced coupon
        self.client.force_login(self.admin)
        create_res = self.client.post(
            reverse("dashboard:coupon_create"),
            {
                "code": "STUDIO20",
                "name": "Studio 20%",
                "discount_type": DiscountType.PERCENTAGE,
                "discount_value": "20.00",
                "minimum_purchase_amount": "0.00",
                "eligibility_scope": EligibilityScope.ALL,
                "is_active": True,
            },
        )
        coupon = Coupon.objects.get(code="STUDIO20")
        self.assertRedirects(create_res, reverse("dashboard:coupon_detail", args=[coupon.pk]))

        # Toggle requires POST
        toggle_url = reverse("dashboard:coupon_toggle", args=[coupon.pk])
        self.assertEqual(self.client.get(toggle_url).status_code, 405)
        self.client.post(toggle_url, {"action": "deactivate"})
        coupon.refresh_from_db()
        self.assertFalse(coupon.is_active)
        self.client.post(toggle_url, {"action": "activate"})
        coupon.refresh_from_db()
        self.assertTrue(coupon.is_active)

        # Unused coupon CAN be deleted
        unused = Coupon.objects.create(
            code="UNUSED1",
            name="Unused",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("10.00"),
        )
        self.client.post(reverse("dashboard:coupon_delete", args=[unused.pk]))
        self.assertFalse(Coupon.objects.filter(pk=unused.pk).exists())

        # Create order referencing STUDIO20 -> destructive deletion blocked
        cart = Cart.objects.create(user=self.customer, applied_coupon=coupon)
        add_to_cart(cart=cart, product_id=self.product.pk, quantity=1)
        create_order(user=self.customer, address_id=self.address.pk, idempotency_key=uuid4())

        del_res = self.client.post(reverse("dashboard:coupon_delete", args=[coupon.pk]))
        self.assertRedirects(del_res, reverse("dashboard:coupon_detail", args=[coupon.pk]))
        self.assertTrue(Coupon.objects.filter(pk=coupon.pk).exists())

    def test_sidebar_replaces_discounts_placeholder_without_duplicates(self):
        html = render_to_string(
            "dashboard/components/sidebar.html",
            {
                "perms": {
                    "promotions": {"view_coupon": True, "view_promotionalbanner": True},
                    "orders": {"view_order": True},
                    "catalog": {"view_product": True, "view_category": True},
                    "payments": {"change_paymentmethod": True},
                },
                "request": SimpleNamespace(
                    user=self.admin,
                    resolver_match=SimpleNamespace(namespace="dashboard", url_name="coupon_list"),
                ),
            },
        )
        self.assertNotIn('<span class="nav-link disabled">Discounts</span>', html)
        self.assertEqual(html.count(reverse("dashboard:coupon_list")), 1)
        self.assertEqual(html.count(reverse("dashboard:banner_list")), 1)

    def test_rendered_banners_and_desktop_mobile_ui(self):
        self.client.force_login(self.admin)
        img = SimpleUploadedFile("banner.png", make_png_bytes(), content_type="image/png")
        res = self.client.post(
            reverse("dashboard:banner_create"),
            {
                "title": "Festive Print Sale",
                "description": "Up to 25% off custom decor",
                "cta_text": "Shop Sale",
                "destination_url": "/shop/",
                "location": BannerLocation.HOMEPAGE,
                "display_priority": 10,
                "is_active": True,
                "image": img,
            },
        )
        self.assertEqual(res.status_code, 302)
        banner = PromotionalBanner.objects.get(title="Festive Print Sale")

        PromotionalBanner.objects.create(
            title="Free Shipping Over 999",
            cta_text="Browse",
            destination_url="/shop/",
            location=BannerLocation.ANNOUNCEMENT,
            display_priority=5,
            is_active=True,
        )
        PromotionalBanner.objects.create(
            title="Old Expired Announcement",
            location=BannerLocation.ANNOUNCEMENT,
            ends_at=timezone.now() - timedelta(minutes=5),
            display_priority=99,
            is_active=True,
        )

        self.client.logout()
        home_res = self.client.get(reverse("storefront:home"))
        self.assertEqual(home_res.status_code, 200)
        html = home_res.content.decode()
        # No duplicate announcement bars or hero sections
        self.assertEqual(html.count('class="announcement-bar"'), 1)
        self.assertEqual(html.count('class="hero-section"'), 1)
        self.assertContains(home_res, "Free Shipping Over 999")
        self.assertNotContains(home_res, "Old Expired Announcement")
        self.assertContains(home_res, "Festive Print Sale")
        self.assertContains(home_res, 'name="viewport"')

        # Cart & Checkout responsive views render coupon controls cleanly
        self.client.force_login(self.customer)
        cart = Cart.objects.create(user=self.customer)
        add_to_cart(cart=cart, product_id=self.product.pk, quantity=1)
        cart_res = self.client.get(reverse("cart:detail"))
        self.assertContains(cart_res, reverse("cart:apply_coupon"))
        self.assertContains(cart_res, "cart.css")

        checkout_res = self.client.get(reverse("checkout:detail"))
        self.assertContains(checkout_res, reverse("checkout:apply_coupon"))
        self.assertContains(checkout_res, "checkout.css")

        banner.image.delete(save=False)

    def test_marketing_analytics_status_separation_and_exports(self):
        PaymentMethod.objects.update_or_create(code="cod", defaults={"enabled": True, "cod_fee": Decimal("0.00")})
        c_paid = Coupon.objects.create(
            code="POPULAR1",
            name="Popular",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("50.00"),
        )
        c_reserved = Coupon.objects.create(
            code="PENDINGONLY",
            name="Pending only",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("40.00"),
        )
        cart = Cart.objects.create(user=self.customer)

        # 1) Paid order with POPULAR1
        cart.applied_coupon = c_paid
        cart.save()
        add_to_cart(cart=cart, product_id=self.product.pk, quantity=1)
        o_paid = create_order(user=self.customer, address_id=self.address.pk, idempotency_key=uuid4())
        Order.objects.filter(pk=o_paid.pk).update(
            status=OrderStatus.CONFIRMED,
            payment_status=PaymentStatus.PAID,
            inventory_status="committed",
        )
        CouponRedemption.objects.filter(order=o_paid).update(
            status=RedemptionStatus.REDEEMED,
            redeemed_at=timezone.now(),
        )
        cart.items.all().delete()

        # 2) Refunded order with POPULAR1
        add_to_cart(cart=cart, product_id=self.product.pk, quantity=1)
        o_refund = create_order(user=self.customer, address_id=self.address.pk, idempotency_key=uuid4())
        Order.objects.filter(pk=o_refund.pk).update(
            status=OrderStatus.CANCELLED,
            payment_status=PaymentStatus.REFUNDED,
            inventory_status="released",
        )
        CouponRedemption.objects.filter(order=o_refund).update(
            status=RedemptionStatus.REDEEMED,
            redeemed_at=timezone.now(),
        )
        cart.items.all().delete()

        # 3) Reserved/pending order with PENDINGONLY (must NOT count as completed redemption!)
        cart.applied_coupon = c_reserved
        cart.save()
        add_to_cart(cart=cart, product_id=self.product.pk, quantity=1)
        o_pending = create_order(user=self.customer, address_id=self.address.pk, idempotency_key=uuid4())

        self.client.force_login(self.admin)
        res = self.client.get(reverse("dashboard:analytics"), {"period": "today"})
        self.assertEqual(res.status_code, 200)
        # Only o_paid + o_refund are REDEEMED (2); o_pending is RESERVED (1)
        self.assertEqual(res.context["coupon_completed_count"], 2)
        self.assertEqual(res.context["coupon_reserved_count"], 1)
        # Paid revenue excludes refunded & pending
        self.assertEqual(res.context["coupon_paid_revenue"], o_paid.total)
        self.assertEqual(res.context["coupon_paid_discounts"], Decimal("50.00"))
        self.assertEqual(res.context["coupon_refunded_count"], 1)
        self.assertEqual(res.context["coupon_pending_count"], 1)
        # Popular coupons excludes PENDINGONLY
        popular_codes = [row["coupon_code"] for row in res.context["popular_coupons"]]
        self.assertEqual(popular_codes, ["POPULAR1"])

        # CSV export includes coupon columns
        csv_res = self.client.get(reverse("dashboard:analytics"), {"period": "today", "export": "csv"})
        self.assertEqual(csv_res.status_code, 200)
        csv_text = csv_res.content.decode("utf-8")
        self.assertIn("Coupon code", csv_text)
        self.assertIn("POPULAR1", csv_text)

        # XLSX export includes coupon columns & Coupons sheet
        xlsx_res = self.client.get(reverse("dashboard:analytics"), {"period": "today", "export": "xlsx"})
        self.assertEqual(xlsx_res.status_code, 200)
        wb = load_workbook(BytesIO(xlsx_res.content))
        self.assertIn("Coupons", wb.sheetnames)
        self.assertEqual(wb["Coupons"]["A2"].value, "POPULAR1")
        self.assertEqual(wb["Orders"]["I1"].value, "Coupon code")
