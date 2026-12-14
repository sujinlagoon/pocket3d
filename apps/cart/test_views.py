from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, Client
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

from .models import Cart, CartItem

from .constants import CART_SESSION_KEY

from .services import add_to_cart

from .exceptions import InvalidVariantError


User = get_user_model()


class CartViewTests(TestCase):

    PASSWORD = "StrongPocket3D!2026"

    AJAX = {
        "HTTP_X_REQUESTED_WITH": "XMLHttpRequest",
    }

    @classmethod
    def setUpTestData(cls):

        cls.category = Category.objects.create(
            name="Home Decor",
            slug="home-decor",
            is_active=True,
        )

        cls.product = Product.objects.create(
            category=cls.category,
            name="Geometric Planter",
            slug="geometric-planter",
            sku="UI-001",
            price=Decimal("399.00"),
            offer_price=Decimal("349.00"),
            stock_quantity=10,
            status=ProductStatus.ACTIVE,
            fulfillment_type=FulfillmentType.READY_STOCK,
        )

        cls.customer = User.objects.create_user(
            email="cartui@example.com",
            password=cls.PASSWORD,
            role="customer",
        )

        cls.other_customer = User.objects.create_user(
            email="otherui@example.com",
            password=cls.PASSWORD,
            role="customer",
        )

    def add_product(self, quantity=1, **extra):

        data = {
            "product_id": self.product.pk,
            "quantity": quantity,
        }

        data.update(extra)

        return self.client.post(
            reverse("cart:add"),
            data,
            **self.AJAX,
        )

    def get_guest_cart(self):

        token = self.client.session[CART_SESSION_KEY]

        return Cart.objects.get(
            guest_token=token,
        )

    def test_empty_cart_page(self):

        response = self.client.get(
            reverse("cart:detail"),
        )

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            "Your bag is empty.",
        )

        self.assertFalse(Cart.objects.exists())

    def test_product_page_contains_cart_form(self):

        response = self.client.get(
            reverse(
                "storefront:product_detail",
                args=[self.product.slug],
            ),
        )

        self.assertContains(
            response,
            'data-add-cart-form',
        )

    def test_ajax_add_product(self):

        response = self.add_product(quantity=2)

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertTrue(data["success"])

        self.assertEqual(data["cart_count"], 2)

        self.assertEqual(data["total"], "698.00")

    def test_regular_form_redirect(self):

        response = self.client.post(
            reverse("cart:add"),
            {
                "product_id": self.product.pk,
                "quantity": 1,
            },
        )

        self.assertRedirects(
            response,
            reverse("cart:detail"),
        )

    def test_cart_page_displays_product(self):

        self.add_product()

        response = self.client.get(
            reverse("cart:detail"),
        )

        self.assertContains(
            response,
            self.product.name,
        )

    def test_guest_cart_reused(self):

        self.add_product()
        self.add_product()

        cart = self.get_guest_cart()

        self.assertEqual(
            cart.items.get().quantity,
            2,
        )

        self.assertEqual(Cart.objects.count(), 1)

    def test_header_cart_count(self):

        self.add_product(quantity=3)

        response = self.client.get(
            reverse("storefront:home"),
        )

        self.assertEqual(
            response.context["cart_count"],
            3,
        )

    def test_ajax_quantity_update(self):

        self.add_product()

        item = self.get_guest_cart().items.get()

        response = self.client.post(
            reverse(
                "cart:update",
                args=[item.pk],
            ),
            {"quantity": 4},
            **self.AJAX,
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json()["cart_count"],
            4,
        )

        self.assertEqual(
            response.json()["total"],
            "1396.00",
        )

    def test_ajax_remove_item(self):

        self.add_product()

        item = self.get_guest_cart().items.get()

        response = self.client.post(
            reverse(
                "cart:remove",
                args=[item.pk],
            ),
            **self.AJAX,
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json()["cart_count"],
            0,
        )

        self.assertFalse(
            CartItem.objects.filter(pk=item.pk).exists()
        )

    def test_ajax_clear_cart(self):

        self.add_product(quantity=3)

        response = self.client.post(
            reverse("cart:clear"),
            **self.AJAX,
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json()["cart_count"],
            0,
        )

    def test_invalid_quantity_rejected(self):

        response = self.add_product(quantity=0)

        self.assertEqual(response.status_code, 400)

        self.assertFalse(response.json()["success"])

        self.assertFalse(CartItem.objects.exists())

    def test_insufficient_stock_rejected(self):

        response = self.add_product(quantity=11)

        self.assertEqual(response.status_code, 400)

        self.assertFalse(response.json()["success"])

        self.assertFalse(CartItem.objects.exists())

    def test_client_price_is_ignored(self):

        response = self.add_product(
            quantity=2,
            price="1.00",
            total="2.00",
        )

        self.assertEqual(
            response.json()["total"],
            "698.00",
        )

    def test_add_requires_post(self):

        response = self.client.get(
            reverse("cart:add"),
        )

        self.assertEqual(response.status_code, 405)

    def test_clear_requires_post(self):

        self.add_product()

        response = self.client.get(
            reverse("cart:clear"),
        )

        self.assertEqual(response.status_code, 405)

        self.assertTrue(CartItem.objects.exists())

    def test_update_and_remove_require_post(self):

        self.add_product()

        item = self.get_guest_cart().items.get()

        for name in ["cart:update", "cart:remove"]:

            with self.subTest(name=name):

                response = self.client.get(
                    reverse(name, args=[item.pk]),
                )

                self.assertEqual(
                    response.status_code,
                    405,
                )

        self.assertTrue(CartItem.objects.exists())

    def test_cart_mutation_requires_csrf(self):

        client = Client(
            enforce_csrf_checks=True,
        )

        response = client.post(
            reverse("cart:add"),
            {
                "product_id": self.product.pk,
                "quantity": 1,
            },
        )

        self.assertEqual(response.status_code, 403)

    def test_customer_cart_is_persistent(self):

        self.client.force_login(self.customer)

        response = self.add_product(quantity=2)

        self.assertEqual(response.status_code, 200)

        cart = Cart.objects.get(
            user=self.customer,
        )

        self.assertEqual(
            cart.items.get().quantity,
            2,
        )

        another_client = Client()

        another_client.force_login(self.customer)

        response = another_client.get(
            reverse("cart:detail"),
        )

        self.assertEqual(
            response.context["summary"].item_count,
            2,
        )

    def test_other_customer_item_update_rejected(self):

        other_cart = Cart.objects.create(
            user=self.other_customer,
        )

        item = add_to_cart(
            other_cart,
            self.product.pk,
        )

        self.client.force_login(self.customer)

        Cart.objects.create(
            user=self.customer,
        )

        response = self.client.post(
            reverse("cart:update", args=[item.pk]),
            {"quantity": 5},
            **self.AJAX,
        )

        self.assertEqual(response.status_code, 404)

        item.refresh_from_db()

        self.assertEqual(item.quantity, 1)

    def test_other_customer_item_remove_rejected(self):

        other_cart = Cart.objects.create(
            user=self.other_customer,
        )

        item = add_to_cart(
            other_cart,
            self.product.pk,
        )

        self.client.force_login(self.customer)

        Cart.objects.create(
            user=self.customer,
        )

        response = self.client.post(
            reverse("cart:remove", args=[item.pk]),
            **self.AJAX,
        )

        self.assertEqual(response.status_code, 404)

        self.assertTrue(
            CartItem.objects.filter(pk=item.pk).exists()
        )

    def test_guest_cart_merges_on_login(self):

        self.add_product(quantity=2)

        response = self.client.post(
            reverse("customer:login"),
            {
                "email": self.customer.email,
                "password": self.PASSWORD,
            },
        )

        self.assertEqual(response.status_code, 302)

        cart = Cart.objects.get(
            user=self.customer,
        )

        self.assertEqual(
            cart.items.get().quantity,
            2,
        )

        self.assertNotIn(
            CART_SESSION_KEY,
            self.client.session,
        )

    def test_all_disabled_variants_reject_base_product(self):

        ProductVariant.objects.create(
            product=self.product,
            sku="UI-001-BLK",
            color="Black",
            material="pla",
            stock_quantity=5,
            is_active=False,
        )

        cart = Cart.objects.create(
            user=self.customer,
        )

        with self.assertRaises(InvalidVariantError):

            add_to_cart(
                cart,
                self.product.pk,
            )

    def test_all_disabled_variants_unavailable_on_storefront(self):

        ProductVariant.objects.create(
            product=self.product,
            sku="UI-001-WHT",
            color="White",
            material="pla",
            stock_quantity=5,
            is_active=False,
        )

        response = self.client.get(
            reverse(
                "storefront:product_detail",
                args=[self.product.slug],
            ),
        )

        self.assertFalse(
            response.context["available"],
        )

    def test_variant_add_with_price_override(self):

        variant = ProductVariant.objects.create(
            product=self.product,
            sku="UI-001-RED",
            color="Red",
            material="pla",
            price_override=Decimal("449.00"),
            stock_quantity=5,
            is_active=True,
        )

        response = self.add_product(
            quantity=2,
            variant_id=variant.pk,
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json()["total"],
            "898.00",
        )

    def test_admin_cannot_add_to_customer_cart(self):

        admin = User.objects.create_superuser(
            email="adminui@example.com",
            password=self.PASSWORD,
        )

        self.client.force_login(admin)

        response = self.add_product()

        self.assertEqual(response.status_code, 403)

        self.assertFalse(CartItem.objects.exists())