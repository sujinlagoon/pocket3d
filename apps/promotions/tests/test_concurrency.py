from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connections
from django.test import TransactionTestCase, override_settings, skipUnlessDBFeature

from apps.addresses.models import CustomerAddress
from apps.cart.models import Cart
from apps.cart.services import add_to_cart
from apps.catalog.models import Category, Product
from apps.orders.exceptions import OrderError
from apps.orders.models import Order
from apps.orders.services import create_order
from apps.promotions.constants import DiscountType, RedemptionStatus
from apps.promotions.models import Coupon, CouponRedemption

User = get_user_model()


@override_settings(
    CHECKOUT_CURRENCY="INR",
    CHECKOUT_STANDARD_SHIPPING="49.00",
    CHECKOUT_FREE_SHIPPING_THRESHOLD="999.00",
)
class ConcurrentCouponRedemptionTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_global_usage_limit_enforced(self):
        user1 = User.objects.create_user(
            email="cc1@example.com", password="TestPassword123!", role="customer"
        )
        user2 = User.objects.create_user(
            email="cc2@example.com", password="TestPassword123!", role="customer"
        )
        cat = Category.objects.create(name="Concurrent", slug="concurrent")
        product = Product.objects.create(
            category=cat,
            name="Concurrent Item",
            slug="concurrent-item",
            sku="CC-1",
            price=Decimal("500.00"),
            stock_quantity=20,
            status="active",
        )
        coupon = Coupon.objects.create(
            code="SINGLEGLOBAL",
            name="Only 1 globally",
            discount_type=DiscountType.FIXED,
            discount_value=Decimal("50.00"),
            global_usage_limit=1,
        )
        addr1 = CustomerAddress.objects.create(
            user=user1,
            full_name="U1",
            phone_number="9876543210",
            address_line_1="1 Rd",
            city="Chennai",
            state="TN",
            postal_code="600001",
        )
        addr2 = CustomerAddress.objects.create(
            user=user2,
            full_name="U2",
            phone_number="9876543211",
            address_line_1="2 Rd",
            city="Chennai",
            state="TN",
            postal_code="600001",
        )
        cart1 = Cart.objects.create(user=user1, applied_coupon=coupon)
        cart2 = Cart.objects.create(user=user2, applied_coupon=coupon)
        add_to_cart(cart=cart1, product_id=product.pk, quantity=1)
        add_to_cart(cart=cart2, product_id=product.pk, quantity=1)

        barrier = Barrier(2)

        def worker(pair):
            close_old_connections()
            try:
                user = User.objects.get(pk=pair[0])
                barrier.wait(timeout=10)
                try:
                    create_order(
                        user=user,
                        address_id=pair[1],
                        idempotency_key=uuid4(),
                    )
                    return "success"
                except OrderError:
                    return "rejected"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(worker, pair)
                for pair in [(user1.pk, addr1.pk), (user2.pk, addr2.pk)]
            ]
            results = [f.result(timeout=60) for f in futures]

        self.assertCountEqual(results, ["success", "rejected"])
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(
            CouponRedemption.objects.filter(
                coupon=coupon,
                status__in=[RedemptionStatus.RESERVED, RedemptionStatus.REDEEMED],
            ).count(),
            1,
        )
