from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core import signing
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.addresses.models import CustomerAddress
from apps.cart.models import Cart
from apps.cart.services import add_to_cart, update_cart_item
from apps.catalog.constants import ProductStatus
from apps.catalog.models import Category, Product, ProductVariant
from apps.orders import cancellation
from apps.orders.constants import OrderStatus, PaymentStatus
from apps.orders.models import Order, OrderActivity, OrderItem
from apps.orders.services import cancel_order, create_order, expire_order
from apps.payments import cashfree_lifecycle, refunds
from apps.payments.gateways.session_adapters import GatewayContractError, build_request
from apps.payments.models import PaymentAttempt, PaymentMethod
from apps.promotions.constants import DiscountType, RedemptionStatus
from apps.promotions.models import Coupon, CouponRedemption

User = get_user_model()


@override_settings(
    CHECKOUT_CURRENCY="INR",
    CHECKOUT_STANDARD_SHIPPING="49.00",
    CHECKOUT_FREE_SHIPPING_THRESHOLD="999.00",
    ORDER_RESERVATION_MINUTES=15,
)
class CartCheckoutOrderCouponTests(TestCase):
    PASSWORD = "StrongPocket3D!2026"
    AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}

    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            email="ccflow@example.com",
            password=cls.PASSWORD,
            first_name="Flow",
            role="customer",
        )
        cls.returning_customer = User.objects.create_user(
            email="returning@example.com",
            password=cls.PASSWORD,
            first_name="Return",
            role="customer",
        )
        cls.category = Category.objects.create(name="Cases", slug="cases", is_active=True)
        cls.product = Product.objects.create(
            category=cls.category,
            name="Studio Case",
            slug="studio-case",
            sku="CASE-1",
            price=Decimal("600.00"),
            offer_price=Decimal("500.00"),
            stock_quantity=30,
            status=ProductStatus.ACTIVE,
        )
        cls.variant_product = Product.objects.create(
            category=cls.category,
            name="Modular Tray",
            slug="modular-tray",
            sku="TRAY-1",
            price=Decimal("1000.00"),
            stock_quantity=0,
            status=ProductStatus.ACTIVE,
        )
        cls.var_large = ProductVariant.objects.create(
            product=cls.variant_product,
            sku="TRAY-1-LG",
            color="Black",
            size="Large",
            price_override=Decimal("1100.00"),
            stock_quantity=10,
            is_active=True,
        )
        cls.var_small = ProductVariant.objects.create(
            product=cls.variant_product,
            sku="TRAY-1-SM",
            color="White",
            size="Small",
            price_override=Decimal("400.00"),
            stock_quantity=10,
            is_active=True,
        )
        cls.address = CustomerAddress.objects.create(
            user=cls.customer,
            full_name="Flow Customer",
            phone_number="9876543210",
            address_line_1="100 Main St",
            city="Chennai",
            state="TN",
            postal_code="600001",
            default_owner=cls.customer.pk,
        )

    def setUp(self):
        PaymentMethod.objects.update_or_create(
            code="cod",
            defaults={
                "enabled": True,
                "cod_fee": Decimal("15.00"),
                "cod_min": Decimal("100.00"),
                "cod_max": Decimal("5000.00"),
            },
        )
        PaymentMethod.objects.update_or_create(
            code="cashfree",
            defaults={"enabled": True, "mode": "test"},
        )

    def test_cart_ajax_coupon_apply_remove_and_no_stacking(self):
        c1 = Coupon.objects.create(
            code="SAVE50",
            name="Save 50",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("50.00"),
        )
        c2 = Coupon.objects.create(
            code="SAVE100",
            name="Save 100",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("100.00"),
        )
        # Add 2 units of product (original 1200, offer 1000 -> product_discount 200)
        self.client.post(
            reverse("cart:add"),
            {"product_id": self.product.pk, "quantity": 2},
            **self.AJAX,
        )
        res = self.client.post(
            reverse("cart:apply_coupon"),
            {"code": "save50"},
            **self.AJAX,
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["coupon_code"], "SAVE50")
        self.assertEqual(data["product_discount"], "200.00")
        self.assertEqual(data["coupon_discount"], "50.00")
        self.assertEqual(data["total"], "950.00")
        self.assertIn("SAVE50", data["html"])
        self.assertIn("Product discount", data["html"])

        # Applying second coupon replaces first (no stacking)
        res2 = self.client.post(
            reverse("cart:apply_coupon"),
            {"code": c2.code},
            **self.AJAX,
        )
        self.assertEqual(res2.json()["coupon_code"], "SAVE100")
        self.assertEqual(res2.json()["coupon_discount"], "100.00")
        self.assertEqual(res2.json()["total"], "900.00")

        # Remove coupon
        res3 = self.client.post(reverse("cart:remove_coupon"), **self.AJAX)
        self.assertEqual(res3.json()["coupon_code"], "")
        self.assertEqual(res3.json()["coupon_discount"], "0.00")
        self.assertEqual(res3.json()["total"], "1000.00")

    def test_quantity_and_variant_changes_revalidate_coupon(self):
        Coupon.objects.create(
            code="MIN800",
            name="Min 800",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("100.00"),
            minimum_purchase_amount=Decimal("800.00"),
        )
        self.client.force_login(self.customer)
        cart = Cart.objects.create(user=self.customer)
        item = add_to_cart(cart=cart, product_id=self.variant_product.pk, variant_id=self.var_large.pk, quantity=1)
        res = self.client.post(reverse("cart:apply_coupon"), {"code": "MIN800"}, **self.AJAX)
        self.assertEqual(res.json()["coupon_discount"], "100.00")

        # Remove large variant, add small variant (400 < 800) -> coupon automatically invalidated
        self.client.post(reverse("cart:remove", args=[item.pk]), **self.AJAX)
        add_res = self.client.post(
            reverse("cart:add"),
            {"product_id": self.variant_product.pk, "variant_id": self.var_small.pk, "quantity": 1},
            **self.AJAX,
        )
        self.assertEqual(add_res.json()["coupon_code"], "")
        self.assertEqual(add_res.json()["coupon_discount"], "0.00")

        # Re-apply at qty 2 (800 >= 800), then lower qty to 1 -> auto-removed with notice
        small_item = cart.items.get()
        update_cart_item(cart=cart, item_id=small_item.pk, quantity=2)
        self.client.post(reverse("cart:apply_coupon"), {"code": "MIN800"}, **self.AJAX)
        upd_res = self.client.post(
            reverse("cart:update", args=[small_item.pk]),
            {"quantity": 1},
            **self.AJAX,
        )
        self.assertEqual(upd_res.json()["coupon_code"], "")
        self.assertIn("MIN800", upd_res.json()["coupon_notice"])

    def test_guest_coupon_preview_and_login_merge_revalidation(self):
        Coupon.objects.create(
            code="FIRST50",
            name="First order 50",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("50.00"),
            first_order_only=True,
        )
        # Returning customer already has a confirmed order
        Order.objects.create(
            user=self.returning_customer,
            order_number="P3D-PRIOR-1",
            idempotency_key=uuid4(),
            status=OrderStatus.CONFIRMED,
            payment_status=PaymentStatus.PAID,
            inventory_status="committed",
            subtotal=Decimal("500.00"),
            product_discount=Decimal("0.00"),
            coupon_discount=Decimal("0.00"),
            discount=Decimal("0.00"),
            merchandise_total=Decimal("500.00"),
            shipping_charge=Decimal("49.00"),
            payment_fee=Decimal("0.00"),
            total=Decimal("549.00"),
            item_count=1,
            customer_email=self.returning_customer.email,
            shipping_full_name="R",
            shipping_phone_number="9876543210",
            shipping_address_line_1="1 St",
            shipping_city="C",
            shipping_state="TN",
            shipping_postal_code="600001",
            shipping_country="IN",
            expires_at=timezone.now(),
        )
        # Guest adds product & previews FIRST50
        self.client.post(reverse("cart:add"), {"product_id": self.product.pk, "quantity": 1}, **self.AJAX)
        preview = self.client.post(reverse("cart:apply_coupon"), {"code": "FIRST50"}, **self.AJAX)
        self.assertTrue(preview.json()["success"])
        self.assertEqual(preview.json()["coupon_discount"], "50.00")

        # Guest logs in as returning_customer -> FIRST50 is rejected/removed during merge
        login_res = self.client.post(
            reverse("customer:login"),
            {"email": self.returning_customer.email, "password": self.PASSWORD},
            follow=True,
        )
        self.assertEqual(login_res.status_code, 200)
        cust_cart = Cart.objects.get(user=self.returning_customer)
        self.assertIsNone(cust_cart.applied_coupon)
        self.assertContains(login_res, "FIRST50")

    def test_cod_order_consistency_post_coupon_shipping_and_stale_token(self):
        # 2 units * 500 = 1000 (qualifies for free shipping >= 999 without coupon!)
        # With SAVE100 coupon -> post-coupon merchandise = 900 (< 999 -> shipping 49 applies!)
        Coupon.objects.create(
            code="SAVE100",
            name="Save 100",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("100.00"),
        )
        self.client.force_login(self.customer)
        cart = Cart.objects.create(user=self.customer)
        add_to_cart(cart=cart, product_id=self.product.pk, quantity=2)

        # Render checkout BEFORE coupon -> get stale COD token
        before_res = self.client.get(reverse("checkout:detail"))
        stale_cod_token = before_res.context["cod_token"]

        # Apply coupon on checkout
        self.client.post(reverse("checkout:apply_coupon"), {"code": "SAVE100"})

        # Using stale COD token must fail cleanly without creating order
        stale_res = self.client.post(
            reverse("checkout:place_cod"),
            {"cod_token": stale_cod_token, "payment_preview": "cod"},
        )
        self.assertRedirects(stale_res, reverse("checkout:detail"))
        self.assertEqual(Order.objects.count(), 0)

        # Fresh checkout has post-coupon shipping=49, merchandise=900, cod_fee=15, total=964
        after_res = self.client.get(reverse("checkout:detail"))
        summary = after_res.context["summary"]
        self.assertEqual(summary.subtotal, Decimal("1200.00"))
        self.assertEqual(summary.product_discount, Decimal("200.00"))
        self.assertEqual(summary.coupon_discount, Decimal("100.00"))
        self.assertEqual(summary.merchandise_total, Decimal("900.00"))
        self.assertEqual(summary.shipping_charge, Decimal("49.00"))
        self.assertEqual(summary.total, Decimal("949.00"))

        fresh_cod_token = after_res.context["cod_token"]
        place_res = self.client.post(
            reverse("checkout:place_cod"),
            {"cod_token": fresh_cod_token, "payment_preview": "cod"},
        )
        order = Order.objects.get()
        self.assertRedirects(place_res, reverse("checkout:success", args=[order.order_number]))
        self.assertEqual(order.subtotal, Decimal("1200.00"))
        self.assertEqual(order.product_discount, Decimal("200.00"))
        self.assertEqual(order.coupon_discount, Decimal("100.00"))
        self.assertEqual(order.discount, Decimal("300.00"))
        self.assertEqual(order.merchandise_total, Decimal("900.00"))
        self.assertEqual(order.shipping_charge, Decimal("49.00"))
        self.assertEqual(order.payment_fee, Decimal("15.00"))
        self.assertEqual(order.total, Decimal("964.00"))
        self.assertEqual(order.coupon_code, "SAVE100")

        # COD order is immediately REDEEMED
        redemption = CouponRedemption.objects.get(order=order)
        self.assertEqual(redemption.status, RedemptionStatus.REDEEMED)

        # Coupon snapshot remains immutable even if coupon changes later
        Coupon.objects.filter(code="SAVE100").update(discount_value=Decimal("250.00"), name="Changed")
        order.refresh_from_db()
        self.assertEqual(order.coupon_discount, Decimal("100.00"))
        self.assertEqual(order.coupon_name, "Save 100")

        # Order detail & document PDF reflect coupon breakdown
        detail_res = self.client.get(reverse("orders:detail", args=[order.pk]))
        self.assertContains(detail_res, "SAVE100")
        doc_res = self.client.get(reverse("orders:document", args=[order.pk]))
        self.assertContains(doc_res, "SAVE100")
        pdf_res = self.client.get(reverse("orders:document", args=[order.pk]) + "?format=pdf")
        self.assertTrue(pdf_res.content.startswith(b"%PDF"))

    @override_settings(DEBUG=True)
    @patch("apps.checkout.cashfree_views.credentials_ready", return_value=True)
    @patch("apps.payments.gateways.config.credentials_ready", return_value=True)
    def test_cashfree_reservation_duplicate_callbacks_and_expiry_release(self, *_):
        coupon = Coupon.objects.create(
            code="CF100",
            name="Cashfree 100",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("100.00"),
            global_usage_limit=1,
        )
        self.client.force_login(self.customer)
        cart = Cart.objects.create(user=self.customer, applied_coupon=coupon)
        add_to_cart(cart=cart, product_id=self.product.pk, quantity=1)

        # Returning customer also has CF100 applied in cart before customer checks out
        other_cart = Cart.objects.create(user=self.returning_customer, applied_coupon=coupon)
        add_to_cart(cart=other_cart, product_id=self.product.pk, quantity=1)
        other_addr = CustomerAddress.objects.create(
            user=self.returning_customer,
            full_name="Other",
            phone_number="9876543211",
            address_line_1="2 St",
            city="Chennai",
            state="TN",
            postal_code="600001",
        )

        with patch("apps.payments.gateways.config.config", return_value="secret"):
            checkout_res = self.client.get(reverse("checkout:detail"))
            cf_token = checkout_res.context["cashfree_token"]
            self.assertTrue(cf_token)

            start_res = self.client.post(reverse("checkout:cashfree_start"), {"token": cf_token})
            order = Order.objects.get()
            self.assertRedirects(
                start_res,
                reverse("checkout:cashfree_session", args=[order.order_number]),
                fetch_redirect_response=False,
            )

        # Merchandise 500 - 100 = 400, shipping 49 -> total 449
        self.assertEqual(order.total, Decimal("449.00"))
        redemption = CouponRedemption.objects.get(order=order)
        self.assertEqual(redemption.status, RedemptionStatus.RESERVED)

        # Returning customer CANNOT create order with reserved CF100
        with self.assertRaises(Exception):
            create_order(user=self.returning_customer, address_id=other_addr.pk, idempotency_key=uuid4())

        # Create payment attempt and simulate PAID + duplicate callback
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
        cashfree_lifecycle.apply_state(attempt.pk, paid_payload)
        cashfree_lifecycle.apply_state(attempt.pk, paid_payload)  # duplicate callback
        redemption.refresh_from_db()
        self.assertEqual(redemption.status, RedemptionStatus.REDEEMED)
        self.assertEqual(CouponRedemption.objects.filter(coupon=coupon).count(), 1)

    @override_settings(DEBUG=True)
    def test_expired_and_cancelled_orders_policy(self):
        coupon = Coupon.objects.create(
            code="POLICY1",
            name="Policy",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("50.00"),
            global_usage_limit=1,
        )
        cart = Cart.objects.create(user=self.customer, applied_coupon=coupon)
        add_to_cart(cart=cart, product_id=self.product.pk, quantity=1)

        # 1) Pending non-cashfree order cancelled -> reservation released, coupon reusable
        o1 = create_order(user=self.customer, address_id=self.address.pk, idempotency_key=uuid4())
        self.assertEqual(CouponRedemption.objects.get(order=o1).status, RedemptionStatus.RESERVED)
        cancel_order(user=self.customer, order_id=o1.pk)
        self.assertEqual(CouponRedemption.objects.get(order=o1).status, RedemptionStatus.RELEASED)

        # 2) Pending order expires -> reservation released, coupon reusable
        o2 = create_order(user=self.customer, address_id=self.address.pk, idempotency_key=uuid4())
        Order.objects.filter(pk=o2.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertTrue(expire_order(order_id=o2.pk))
        self.assertEqual(CouponRedemption.objects.get(order=o2).status, RedemptionStatus.RELEASED)

        # 3) Cashfree EXPIRED state -> reservation released
        o3 = create_order(user=self.customer, address_id=self.address.pk, idempotency_key=uuid4())
        Order.objects.filter(pk=o3.pk).update(payment_method="cashfree")
        att = PaymentAttempt.objects.create(
            order=o3,
            gateway="cashfree",
            request_key=uuid4(),
            amount=o3.total,
            currency="INR",
            provider_order_id="p3d_" + o3.idempotency_key.hex,
        )
        cashfree_lifecycle.apply_state(
            att.pk,
            {
                "order_id": att.provider_order_id,
                "order_currency": "INR",
                "order_amount": float(o3.total),
                "order_status": "EXPIRED",
            },
        )
        self.assertEqual(CouponRedemption.objects.get(order=o3).status, RedemptionStatus.RELEASED)

        # 4) Confirmed COD order cancelled after confirmation -> completed redemption NOT restored
        o4 = create_order(
            user=self.customer,
            address_id=self.address.pk,
            idempotency_key=uuid4(),
            cod=True,
            quote=[self.address.pk, [[self.product.pk, 0, 1, "500.00"]], "514.00", "POLICY1"],
        )
        self.assertEqual(CouponRedemption.objects.get(order=o4).status, RedemptionStatus.REDEEMED)
        admin = User.objects.create_superuser(email="policy-admin@example.com", password=self.PASSWORD)
        cancellation.request_cancellation(o4.pk, self.customer, "Changed mind")
        cancellation.decide(Order.objects.get(pk=o4.pk), admin, True)
        self.assertEqual(CouponRedemption.objects.get(order=o4).status, RedemptionStatus.REDEEMED)

        # 5) Refunded Cashfree order -> completed redemption NOT restored
        o5_coupon = Coupon.objects.create(
            code="REFUNDKEEP",
            name="Refund keep",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("50.00"),
            global_usage_limit=1,
        )
        cart.applied_coupon = o5_coupon
        cart.save()
        add_to_cart(cart=cart, product_id=self.product.pk, quantity=1)
        o5 = create_order(user=self.customer, address_id=self.address.pk, idempotency_key=uuid4())
        Order.objects.filter(pk=o5.pk).update(
            payment_method="cashfree",
            status="confirmed",
            payment_status="paid",
            inventory_status="committed",
        )
        CouponRedemption.objects.filter(order=o5).update(status=RedemptionStatus.REDEEMED, redeemed_at=timezone.now())
        att5 = PaymentAttempt.objects.create(
            order=o5,
            gateway="cashfree",
            status="paid",
            request_key=uuid4(),
            amount=o5.total,
            currency="INR",
            provider_order_id="p3d_" + o5.idempotency_key.hex,
        )
        cancellation.request_cancellation(o5.pk, self.customer, "Defective")
        OrderActivity.objects.create(order=o5, actor=admin, action="refund_start", before="requested", after="initiated")
        pid, rid, _ = refunds.identity(o5)
        refunds.apply_result(
            o5.pk,
            admin,
            {
                "order_id": pid,
                "refund_id": rid,
                "refund_currency": "INR",
                "refund_amount": str(o5.total),
                "refund_status": "SUCCESS",
            },
        )
        self.assertEqual(CouponRedemption.objects.get(order=o5).status, RedemptionStatus.REDEEMED)

    @override_settings(CHECKOUT_FREE_SHIPPING_THRESHOLD="0.00", CHECKOUT_STANDARD_SHIPPING="0.00", DEBUG=True)
    def test_zero_value_gateway_session_blocked(self):
        Coupon.objects.create(
            code="FREE100",
            name="100% off",
            discount_type=DiscountType.PERCENTAGE,
            discount_value=Decimal("100.00"),
        )
        self.client.force_login(self.customer)
        cart = Cart.objects.create(user=self.customer, applied_coupon=Coupon.objects.get(code="FREE100"))
        add_to_cart(cart=cart, product_id=self.product.pk, quantity=1)

        with patch("apps.payments.gateways.config.config", return_value="secret"):
            res = self.client.get(reverse("checkout:detail"))
        self.assertEqual(res.context["cashfree_token"], "")
        self.assertEqual(res.context["cod_token"], "")
        self.assertContains(res, "Payable order total must exceed ₹0.00")

        with self.assertRaises(Exception):
            create_order(user=self.customer, address_id=self.address.pk, idempotency_key=uuid4())

        # Session adapter contract also rejects zero-total orders
        zero_order = type("O", (), {"total": Decimal("0.00"), "currency": "INR", "order_number": "P3D-0", "user_id": 1, "shipping_phone_number": "9876543210"})()
        with self.assertRaises(GatewayContractError):
            build_request("cashfree", zero_order)
        with self.assertRaises(GatewayContractError):
            build_request("razorpay", zero_order)

    def test_historical_order_without_coupon_compatible(self):
        cart = Cart.objects.create(user=self.customer)
        add_to_cart(cart=cart, product_id=self.product.pk, quantity=1)
        order = create_order(user=self.customer, address_id=self.address.pk, idempotency_key=uuid4())
        self.assertEqual(order.product_discount, Decimal("100.00"))
        self.assertEqual(order.coupon_discount, Decimal("0.00"))
        self.assertEqual(order.discount, Decimal("100.00"))
        self.assertIsNone(order.coupon)
        self.assertEqual(order.coupon_code, "")
