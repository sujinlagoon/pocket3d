from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.addresses.models import CustomerAddress
from apps.cart.models import Cart
from apps.cart.services import add_to_cart
from apps.catalog.constants import ProductStatus
from apps.catalog.models import Category, Product, ProductVariant
from apps.orders.models import Order
from apps.orders.services import create_order
from apps.promotions.constants import BannerLocation, DiscountType, EligibilityScope, RedemptionStatus
from apps.promotions.exceptions import CouponValidationError
from apps.promotions.forms import CouponForm, PromotionalBannerForm
from apps.promotions.models import Coupon, CouponRedemption, PromotionalBanner
from apps.promotions.selectors import get_active_banners, get_announcement_banner
from apps.promotions.services import evaluate_coupon
from apps.storefront.selectors import get_shop_products

from io import BytesIO
from PIL import Image
from uuid import uuid4

User = get_user_model()


def make_image_bytes(fmt="PNG", size=(120, 60)):
    buf = BytesIO()
    Image.new("RGB", size, color=(255, 107, 53)).save(buf, format=fmt)
    return buf.getvalue()


class CouponModelAndPricingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            email="promo-cust@example.com",
            password="TestPassword123!",
            role="customer",
        )
        cls.other = User.objects.create_user(
            email="promo-other@example.com",
            password="TestPassword123!",
            role="customer",
        )
        cls.parent_cat = Category.objects.create(name="Decor", slug="decor", is_active=True)
        cls.child_cat = Category.objects.create(
            name="Planters",
            slug="planters",
            parent=cls.parent_cat,
            is_active=True,
        )
        cls.other_cat = Category.objects.create(name="Gadgets", slug="gadgets", is_active=True)

        cls.p_planter = Product.objects.create(
            category=cls.child_cat,
            name="Hex Planter",
            slug="hex-planter",
            sku="PROMO-1",
            price=Decimal("500.00"),
            offer_price=Decimal("400.00"),
            stock_quantity=20,
            status=ProductStatus.ACTIVE,
        )
        cls.p_gadget = Product.objects.create(
            category=cls.other_cat,
            name="Cable Clip",
            slug="cable-clip",
            sku="PROMO-2",
            price=Decimal("200.00"),
            stock_quantity=20,
            status=ProductStatus.ACTIVE,
        )
        cls.address = CustomerAddress.objects.create(
            user=cls.customer,
            full_name="Promo Buyer",
            phone_number="9876543210",
            address_line_1="10 Market Road",
            city="Chennai",
            state="TN",
            postal_code="600001",
        )

    def _line(self, product, unit_price, quantity):
        return SimpleNamespace(product=product, unit_price=Decimal(unit_price), quantity=quantity)

    def test_case_insensitive_unique_code_and_normalization(self):
        c1 = Coupon.objects.create(
            code=" save10 ",
            name="Save 10%",
            discount_type=DiscountType.PERCENTAGE,
            discount_value=Decimal("10.00"),
        )
        self.assertEqual(c1.code, "SAVE10")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Coupon.objects.create(
                code="Save10",
                name="Duplicate",
                discount_type=DiscountType.FIXED,
                discount_value=Decimal("20.00"),
            )

        form = CouponForm(
            data={
                "code": "save10",
                "name": "Dup form",
                "discount_type": DiscountType.FIXED,
                "discount_value": "20.00",
                "minimum_purchase_amount": "0.00",
                "eligibility_scope": EligibilityScope.ALL,
                "is_active": True,
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("code", form.errors)

    def test_coupon_model_and_form_reject_invalid_configs(self):
        # Percentage > 100
        c = Coupon(
            code="BADPCT",
            name="Bad",
            discount_type=DiscountType.PERCENTAGE,
            discount_value=Decimal("101.00"),
        )
        with self.assertRaises(ValidationError):
            c.full_clean()

        # Negative / zero discount
        c2 = Coupon(
            code="NEG",
            name="Neg",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("-10.00"),
        )
        with self.assertRaises(ValidationError):
            c2.full_clean()

        # Contradictory dates
        now = timezone.now()
        c3 = Coupon(
            code="BADDATE",
            name="Bad dates",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("50.00"),
            starts_at=now + timedelta(days=2),
            expires_at=now + timedelta(days=1),
        )
        with self.assertRaises(ValidationError):
            c3.full_clean()

        # Missing scope targets in form
        form = CouponForm(
            data={
                "code": "PRODONLY",
                "name": "Prod only",
                "discount_type": DiscountType.FIXED,
                "discount_value": "50.00",
                "minimum_purchase_amount": "0.00",
                "eligibility_scope": EligibilityScope.PRODUCTS,
                "is_active": True,
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("eligible_products", form.errors)

    def test_percentage_discount_with_min_purchase_and_max_cap(self):
        coupon = Coupon.objects.create(
            code="PCT20",
            name="20% off up to 100",
            discount_type=DiscountType.PERCENTAGE,
            discount_value=Decimal("20.00"),
            minimum_purchase_amount=Decimal("500.00"),
            maximum_discount_amount=Decimal("100.00"),
        )
        # Below min purchase (effective offer price 400 < 500)
        with self.assertRaises(CouponValidationError):
            evaluate_coupon(coupon, [self._line(self.p_planter, "400.00", 1)])

        # 2 units = 800 -> 20% = 160 -> capped at 100
        ev = evaluate_coupon(coupon, [self._line(self.p_planter, "400.00", 2)])
        self.assertEqual(ev.discount_amount, Decimal("100.00"))
        self.assertEqual(ev.eligible_merchandise, Decimal("800.00"))

    def test_fixed_discount_capped_at_eligible_merchandise(self):
        coupon = Coupon.objects.create(
            code="FLAT500",
            name="Flat 500",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("500.00"),
            eligibility_scope=EligibilityScope.PRODUCTS,
        )
        coupon.eligible_products.add(self.p_gadget)
        ev = evaluate_coupon(
            coupon,
            [
                self._line(self.p_planter, "400.00", 1),
                self._line(self.p_gadget, "200.00", 1),
            ],
        )
        # Only gadget (200) is eligible -> capped at 200.00
        self.assertEqual(ev.eligible_merchandise, Decimal("200.00"))
        self.assertEqual(ev.discount_amount, Decimal("200.00"))

    def test_category_scope_includes_subcategories(self):
        coupon = Coupon.objects.create(
            code="DECOR10",
            name="Decor 10%",
            discount_type=DiscountType.PERCENTAGE,
            discount_value=Decimal("10.00"),
            eligibility_scope=EligibilityScope.CATEGORIES,
        )
        coupon.eligible_categories.add(self.parent_cat)
        ev = evaluate_coupon(
            coupon,
            [
                self._line(self.p_planter, "400.00", 1),
                self._line(self.p_gadget, "200.00", 1),
            ],
        )
        # Only p_planter (under child_cat of parent_cat) qualifies
        self.assertEqual(ev.eligible_merchandise, Decimal("400.00"))
        self.assertEqual(ev.discount_amount, Decimal("40.00"))

    def test_date_time_boundaries_and_inactive(self):
        now = timezone.now()
        coupon = Coupon.objects.create(
            code="WINDOW",
            name="Window",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("50.00"),
            starts_at=now + timedelta(minutes=10),
            expires_at=now + timedelta(minutes=20),
        )
        lines = [self._line(self.p_planter, "400.00", 1)]
        with self.assertRaises(CouponValidationError):
            evaluate_coupon(coupon, lines, now=now)
        # Exactly at starts_at -> active
        ev = evaluate_coupon(coupon, lines, now=coupon.starts_at)
        self.assertEqual(ev.discount_amount, Decimal("50.00"))
        # Exactly at expires_at -> expired
        with self.assertRaises(CouponValidationError):
            evaluate_coupon(coupon, lines, now=coupon.expires_at)

        coupon.is_active = False
        coupon.save()
        with self.assertRaises(CouponValidationError):
            evaluate_coupon(coupon, lines, now=coupon.starts_at)

    def test_first_order_and_usage_limits(self):
        coupon = Coupon.objects.create(
            code="WELCOME50",
            name="Welcome",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("50.00"),
            first_order_only=True,
            per_customer_usage_limit=1,
            global_usage_limit=2,
        )
        lines = [self._line(self.p_planter, "400.00", 1)]
        # Guest preview allowed
        ev_guest = evaluate_coupon(coupon, lines, user=None, enforce_customer=False)
        self.assertEqual(ev_guest.discount_amount, Decimal("50.00"))

        # First-time customer allowed
        ev = evaluate_coupon(coupon, lines, user=self.customer)
        self.assertEqual(ev.discount_amount, Decimal("50.00"))

        # Prior expired order does NOT disqualify first-order
        expired_order = Order.objects.create(
            user=self.customer,
            order_number="P3D-EXP-1",
            idempotency_key=uuid4(),
            status="expired",
            payment_status="pending",
            inventory_status="released",
            subtotal=Decimal("400.00"),
            product_discount=Decimal("0.00"),
            coupon_discount=Decimal("0.00"),
            discount=Decimal("0.00"),
            merchandise_total=Decimal("400.00"),
            shipping_charge=Decimal("49.00"),
            payment_fee=Decimal("0.00"),
            total=Decimal("449.00"),
            item_count=1,
            customer_email=self.customer.email,
            shipping_full_name="A",
            shipping_phone_number="9876543210",
            shipping_address_line_1="1 St",
            shipping_city="C",
            shipping_state="TN",
            shipping_postal_code="600001",
            shipping_country="IN",
            expires_at=timezone.now(),
        )
        self.assertEqual(
            evaluate_coupon(coupon, lines, user=self.customer).discount_amount,
            Decimal("50.00"),
        )

        # Confirmed order DOES disqualify first-order
        Order.objects.filter(pk=expired_order.pk).update(status="confirmed", inventory_status="committed")
        with self.assertRaises(CouponValidationError):
            evaluate_coupon(coupon, lines, user=self.customer)

    def test_scheduled_product_offer_shared_across_storefront_cart_and_orders(self):
        now = timezone.now()
        scheduled = Product.objects.create(
            category=self.parent_cat,
            name="Timed Lamp",
            slug="timed-lamp",
            sku="TIMED-1",
            price=Decimal("600.00"),
            offer_price=Decimal("450.00"),
            offer_starts_at=now + timedelta(hours=1),
            offer_ends_at=now + timedelta(hours=2),
            stock_quantity=10,
            status=ProductStatus.ACTIVE,
        )
        # Future offer -> not active yet, price is 600
        self.assertFalse(scheduled.is_offer_active)
        self.assertEqual(scheduled.effective_price, Decimal("600.00"))
        self.assertEqual(get_shop_products().get(pk=scheduled.pk).display_price, Decimal("600.00"))

        # Active window -> price is 450 across storefront, cart, order
        scheduled.offer_starts_at = now - timedelta(minutes=10)
        scheduled.save()
        scheduled.refresh_from_db()
        self.assertTrue(scheduled.is_offer_active)
        self.assertEqual(scheduled.effective_price, Decimal("450.00"))
        self.assertEqual(get_shop_products().get(pk=scheduled.pk).display_price, Decimal("450.00"))

        cart = Cart.objects.create(user=self.customer)
        add_to_cart(cart=cart, product_id=scheduled.pk, quantity=1)
        self.assertEqual(cart.items.get().unit_price, Decimal("450.00"))
        order = create_order(user=self.customer, address_id=self.address.pk, idempotency_key=uuid4())
        self.assertEqual(order.items.get().unit_price, Decimal("450.00"))
        self.assertEqual(order.product_discount, Decimal("150.00"))

        # Expired window -> reverts to 600
        scheduled.offer_ends_at = now - timedelta(minutes=1)
        scheduled.save()
        scheduled.refresh_from_db()
        self.assertFalse(scheduled.is_offer_active)
        self.assertEqual(scheduled.effective_price, Decimal("600.00"))
        self.assertEqual(get_shop_products().get(pk=scheduled.pk).display_price, Decimal("600.00"))

    def test_banner_validation_scheduling_and_priority(self):
        now = timezone.now()
        # Reject unsafe destination URLs
        for bad_url in ("javascript:alert(1)", "http://example.com", "//evil.com"):
            form = PromotionalBannerForm(
                data={
                    "title": "Sale",
                    "destination_url": bad_url,
                    "cta_text": "Go",
                    "location": BannerLocation.HOMEPAGE,
                    "display_priority": 1,
                    "is_active": True,
                }
            )
            self.assertFalse(form.is_valid(), f"Expected rejection for {bad_url}")

        # Reject invalid image format (text file masquerading) and oversized image
        bad_img = SimpleUploadedFile("bad.txt", b"not-an-image", content_type="text/plain")
        form_bad_img = PromotionalBannerForm(
            data={
                "title": "Img test",
                "location": BannerLocation.HOMEPAGE,
                "display_priority": 1,
                "is_active": True,
            },
            files={"image": bad_img},
        )
        self.assertFalse(form_bad_img.is_valid())

        good_img = SimpleUploadedFile("ok.png", make_image_bytes("PNG"), content_type="image/png")
        form_good = PromotionalBannerForm(
            data={
                "title": "Valid Banner",
                "description": "Save big",
                "cta_text": "Shop",
                "destination_url": "/shop/",
                "location": BannerLocation.HOMEPAGE,
                "display_priority": 10,
                "is_active": True,
            },
            files={"image": good_img},
        )
        self.assertTrue(form_good.is_valid(), form_good.errors)
        b_high = form_good.save()

        # Expired banner automatically excluded
        PromotionalBanner.objects.create(
            title="Expired Banner",
            location=BannerLocation.ANNOUNCEMENT,
            starts_at=now - timedelta(days=2),
            ends_at=now - timedelta(minutes=1),
            display_priority=99,
            is_active=True,
        )
        # Future scheduled banner automatically excluded
        PromotionalBanner.objects.create(
            title="Future Banner",
            location=BannerLocation.ANNOUNCEMENT,
            starts_at=now + timedelta(hours=1),
            display_priority=99,
            is_active=True,
        )
        b_ann = PromotionalBanner.objects.create(
            title="Active Announcement",
            destination_url="https://pocket3d.example/offers",
            cta_text="View",
            location=BannerLocation.ANNOUNCEMENT,
            display_priority=5,
            is_active=True,
        )
        self.assertEqual(get_announcement_banner(now=now), b_ann)
        self.assertEqual(list(get_active_banners(BannerLocation.HOMEPAGE, now=now)), [b_high])
        b_high.image.delete(save=False)
