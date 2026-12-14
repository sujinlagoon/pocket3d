from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase, RequestFactory
from django.urls import reverse

from apps.catalog.models import (
    Category,
    Product,
    ProductVariant,
)

from apps.catalog.constants import (
    ProductStatus,
    FulfillmentType,
)

from .constants import CART_SESSION_KEY

from .models import Cart, CartItem

from .exceptions import (
    ProductUnavailableError,
    InvalidVariantError,
    InvalidQuantityError,
    InsufficientStockError,
    CartItemNotFoundError,
    CartOwnershipError,
)

from .services import (
    add_to_cart,
    update_cart_item,
    remove_cart_item,
    clear_cart,
    merge_guest_cart,
)

from .selectors import (
    get_cart_count,
    get_cart_summary,
)

from .session import get_request_cart


User = get_user_model()


class CartTests(TestCase):

    PASSWORD = "StrongPocket3D!2026"

    @classmethod
    def setUpTestData(cls):

        cls.customer = User.objects.create_user(
            email="cartcustomer@example.com",
            password=cls.PASSWORD,
            first_name="Cart",
            role="customer",
        )

        cls.other_customer = User.objects.create_user(
            email="othercart@example.com",
            password=cls.PASSWORD,
            role="customer",
        )

        cls.category = Category.objects.create(
            name="Home Decor",
            slug="home-decor",
            is_active=True,
        )

        cls.product = Product.objects.create(
            category=cls.category,
            name="Geometric Planter",
            slug="geometric-planter",
            sku="CART-001",
            price=Decimal("399.00"),
            offer_price=Decimal("349.00"),
            stock_quantity=10,
            status=ProductStatus.ACTIVE,
            fulfillment_type=FulfillmentType.READY_STOCK,
        )

        cls.variant_product = Product.objects.create(
            category=cls.category,
            name="Custom Keychain",
            slug="custom-keychain",
            sku="CART-002",
            price=Decimal("199.00"),
            stock_quantity=20,
            status=ProductStatus.ACTIVE,
            fulfillment_type=FulfillmentType.READY_STOCK,
        )

        cls.variant = ProductVariant.objects.create(
            product=cls.variant_product,
            sku="CART-002-BLK",
            color="Black",
            color_hex="#000000",
            material="pla",
            stock_quantity=5,
            price_override=Decimal("249.00"),
            is_active=True,
        )

        cls.cart = Cart.objects.create(
            user=cls.customer,
        )

    def test_create_customer_cart(self):

        self.assertEqual(
            self.cart.user_id,
            self.customer.pk,
        )

        self.assertFalse(self.cart.is_guest)

    def test_create_guest_cart(self):

        cart = Cart.objects.create(
            guest_token=uuid4(),
        )

        self.assertTrue(cart.is_guest)

        self.assertIsNotNone(cart.guest_token)

    def test_add_product(self):

        item = add_to_cart(
            self.cart,
            self.product.pk,
            quantity=2,
        )

        self.assertEqual(item.quantity, 2)

        self.assertEqual(
            item.line_total,
            Decimal("698.00"),
        )

    def test_duplicate_product_increases_quantity(self):

        first = add_to_cart(
            self.cart,
            self.product.pk,
            quantity=2,
        )

        second = add_to_cart(
            self.cart,
            self.product.pk,
            quantity=3,
        )

        self.assertEqual(first.pk, second.pk)

        self.assertEqual(second.quantity, 5)

        self.assertEqual(
            self.cart.items.count(),
            1,
        )

    def test_variant_price_override(self):

        item = add_to_cart(
            self.cart,
            self.variant_product.pk,
            quantity=2,
            variant_id=self.variant.pk,
        )

        self.assertEqual(
            item.unit_price,
            Decimal("249.00"),
        )

        self.assertEqual(
            item.line_total,
            Decimal("498.00"),
        )

    def test_variant_required(self):

        with self.assertRaises(InvalidVariantError):

            add_to_cart(
                self.cart,
                self.variant_product.pk,
            )

    def test_wrong_product_variant_rejected(self):

        with self.assertRaises(InvalidVariantError):

            add_to_cart(
                self.cart,
                self.product.pk,
                variant_id=self.variant.pk,
            )

    def test_disabled_variant_rejected(self):

        self.variant.is_active = False

        self.variant.save(
            update_fields=["is_active"],
        )

        with self.assertRaises(InvalidVariantError):

            add_to_cart(
                self.cart,
                self.variant_product.pk,
                variant_id=self.variant.pk,
            )

    def test_insufficient_product_stock(self):

        with self.assertRaises(InsufficientStockError):

            add_to_cart(
                self.cart,
                self.product.pk,
                quantity=11,
            )

    def test_insufficient_variant_stock(self):

        with self.assertRaises(InsufficientStockError):

            add_to_cart(
                self.cart,
                self.variant_product.pk,
                quantity=6,
                variant_id=self.variant.pk,
            )

    def test_combined_quantity_stock_validation(self):

        add_to_cart(
            self.cart,
            self.product.pk,
            quantity=8,
        )

        with self.assertRaises(InsufficientStockError):

            add_to_cart(
                self.cart,
                self.product.pk,
                quantity=3,
            )

        self.assertEqual(
            self.cart.items.get().quantity,
            8,
        )

    def test_invalid_quantities_rejected(self):

        for quantity in [0, -1, 101, 1.5, True]:

            with self.subTest(quantity=quantity):

                with self.assertRaises(
                    InvalidQuantityError,
                ):

                    add_to_cart(
                        self.cart,
                        self.product.pk,
                        quantity=quantity,
                    )

    def test_draft_product_rejected(self):

        self.product.status = ProductStatus.DRAFT

        self.product.save(
            update_fields=["status"],
        )

        with self.assertRaises(ProductUnavailableError):

            add_to_cart(
                self.cart,
                self.product.pk,
            )

    def test_archived_product_rejected(self):

        self.product.status = ProductStatus.ARCHIVED

        self.product.save(
            update_fields=["status"],
        )

        with self.assertRaises(ProductUnavailableError):

            add_to_cart(
                self.cart,
                self.product.pk,
            )

    def test_inactive_category_rejected(self):

        self.category.is_active = False

        self.category.save(
            update_fields=["is_active"],
        )

        with self.assertRaises(ProductUnavailableError):

            add_to_cart(
                self.cart,
                self.product.pk,
            )

    def test_made_to_order_without_stock(self):

        self.product.stock_quantity = 0

        self.product.fulfillment_type = (
            FulfillmentType.MADE_TO_ORDER
        )

        self.product.save(
            update_fields=[
                "stock_quantity",
                "fulfillment_type",
            ],
        )

        item = add_to_cart(
            self.cart,
            self.product.pk,
            quantity=3,
        )

        self.assertEqual(item.quantity, 3)

    def test_update_quantity(self):

        item = add_to_cart(
            self.cart,
            self.product.pk,
        )

        updated = update_cart_item(
            self.cart,
            item.pk,
            quantity=4,
        )

        self.assertEqual(updated.quantity, 4)

    def test_remove_item(self):

        item = add_to_cart(
            self.cart,
            self.product.pk,
        )

        remove_cart_item(
            self.cart,
            item.pk,
        )

        self.assertFalse(
            self.cart.items.exists(),
        )

    def test_clear_cart(self):

        add_to_cart(
            self.cart,
            self.product.pk,
        )

        clear_cart(self.cart)

        self.assertEqual(
            get_cart_count(self.cart),
            0,
        )

    def test_other_customer_item_cannot_be_updated(self):

        item = add_to_cart(
            self.cart,
            self.product.pk,
        )

        other_cart = Cart.objects.create(
            user=self.other_customer,
        )

        with self.assertRaises(CartItemNotFoundError):

            update_cart_item(
                other_cart,
                item.pk,
                quantity=2,
            )

    def test_other_customer_item_cannot_be_removed(self):

        item = add_to_cart(
            self.cart,
            self.product.pk,
        )

        other_cart = Cart.objects.create(
            user=self.other_customer,
        )

        with self.assertRaises(CartItemNotFoundError):

            remove_cart_item(
                other_cart,
                item.pk,
            )

        self.assertTrue(
            CartItem.objects.filter(
                pk=item.pk,
            ).exists(),
        )

    def test_cart_summary(self):

        add_to_cart(
            self.cart,
            self.product.pk,
            quantity=2,
        )

        summary = get_cart_summary(self.cart)

        self.assertEqual(summary.item_count, 2)

        self.assertEqual(
            summary.subtotal,
            Decimal("798.00"),
        )

        self.assertEqual(
            summary.discount,
            Decimal("100.00"),
        )

        self.assertEqual(
            summary.total,
            Decimal("698.00"),
        )

    def test_current_price_is_used(self):

        add_to_cart(
            self.cart,
            self.product.pk,
            quantity=2,
        )

        self.product.offer_price = Decimal("299.00")

        self.product.save(
            update_fields=["offer_price"],
        )

        summary = get_cart_summary(self.cart)

        self.assertEqual(
            summary.total,
            Decimal("598.00"),
        )

    def test_stock_change_marks_item_unavailable(self):

        add_to_cart(
            self.cart,
            self.product.pk,
            quantity=5,
        )

        self.product.stock_quantity = 2

        self.product.save(
            update_fields=["stock_quantity"],
        )

        summary = get_cart_summary(self.cart)

        self.assertTrue(
            summary.has_unavailable_items,
        )

    def test_add_does_not_deduct_inventory(self):

        add_to_cart(
            self.cart,
            self.product.pk,
            quantity=3,
        )

        self.product.refresh_from_db()

        self.assertEqual(
            self.product.stock_quantity,
            10,
        )

    def test_guest_cart_merge(self):

        guest = Cart.objects.create(
            guest_token=uuid4(),
        )

        add_to_cart(
            guest,
            self.product.pk,
            quantity=3,
        )

        add_to_cart(
            self.cart,
            self.product.pk,
            quantity=2,
        )

        result = merge_guest_cart(
            self.customer,
            guest.guest_token,
        )

        self.assertEqual(
            self.cart.items.get().quantity,
            5,
        )

        self.assertEqual(
            result.merged_quantity,
            3,
        )

        self.assertFalse(
            Cart.objects.filter(pk=guest.pk).exists(),
        )

    def test_merge_respects_stock(self):

        guest = Cart.objects.create(
            guest_token=uuid4(),
        )

        add_to_cart(
            guest,
            self.product.pk,
            quantity=5,
        )

        add_to_cart(
            self.cart,
            self.product.pk,
            quantity=8,
        )

        result = merge_guest_cart(
            self.customer,
            guest.guest_token,
        )

        self.assertEqual(
            self.cart.items.get().quantity,
            10,
        )

        self.assertEqual(result.merged_quantity, 2)

        self.assertEqual(result.skipped_quantity, 3)

    def test_login_merges_guest_cart(self):

        guest = Cart.objects.create(
            guest_token=uuid4(),
        )

        add_to_cart(
            guest,
            self.product.pk,
            quantity=2,
        )

        session = self.client.session

        session[CART_SESSION_KEY] = str(
            guest.guest_token,
        )

        session.save()

        response = self.client.post(
            reverse("customer:login"),
            {
                "email": self.customer.email,
                "password": self.PASSWORD,
            },
        )

        self.assertEqual(response.status_code, 302)

        self.assertEqual(
            self.cart.items.get().quantity,
            2,
        )

        self.assertNotIn(
            CART_SESSION_KEY,
            self.client.session,
        )

    def test_guest_session_reuses_cart(self):

        request = RequestFactory().get("/")

        request.user = AnonymousUser()

        request.session = {}

        first = get_request_cart(
            request,
            create=True,
        )

        second = get_request_cart(
            request,
            create=True,
        )

        self.assertEqual(first.pk, second.pk)

    def test_read_does_not_create_guest_cart(self):

        request = RequestFactory().get("/")

        request.user = AnonymousUser()

        request.session = {}

        cart = get_request_cart(
            request,
            create=False,
        )

        self.assertIsNone(cart)

        self.assertNotIn(
            CART_SESSION_KEY,
            request.session,
        )

    def test_admin_cannot_create_customer_cart(self):

        admin = User.objects.create_superuser(
            email="cartadmin@example.com",
            password=self.PASSWORD,
        )

        request = RequestFactory().get("/")

        request.user = admin

        request.session = {}

        with self.assertRaises(CartOwnershipError):

            get_request_cart(
                request,
                create=True,
            )

    def test_empty_cart_summary(self):

        summary = get_cart_summary(None)

        self.assertEqual(summary.item_count, 0)

        self.assertEqual(
            summary.total,
            Decimal("0.00"),
        )

        self.assertFalse(
            summary.has_unavailable_items,
        )