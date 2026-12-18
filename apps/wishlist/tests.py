from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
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

from apps.cart.models import Cart, CartItem

from .models import WishlistItem

from .services import add_to_wishlist


User = get_user_model()


class WishlistTests(TestCase):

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
            sku="WL-001",
            price=Decimal("399.00"),
            offer_price=Decimal("349.00"),
            stock_quantity=10,
            status=ProductStatus.ACTIVE,
            fulfillment_type=FulfillmentType.READY_STOCK,
        )

        cls.customer = User.objects.create_user(
            email="wishlist@example.com",
            password=cls.PASSWORD,
            role="customer",
        )

        cls.other_customer = User.objects.create_user(
            email="otherwishlist@example.com",
            password=cls.PASSWORD,
            role="customer",
        )

        cls.admin = User.objects.create_superuser(
            email="wishlistadmin@example.com",
            password=cls.PASSWORD,
        )

    def setUp(self):

        self.client.force_login(
            self.customer
        )

    def add_product(self):

        return self.client.post(
            reverse(
                "wishlist:add",
                args=[self.product.pk],
            ),
            **self.AJAX,
        )

    def remove_product(self):

        return self.client.post(
            reverse(
                "wishlist:remove",
                args=[self.product.pk],
            ),
            **self.AJAX,
        )

    def move_product(self):

        return self.client.post(
            reverse(
                "wishlist:move",
                args=[self.product.pk],
            ),
            **self.AJAX,
        )

    def test_empty_wishlist_page(self):

        response = self.client.get(
            reverse("wishlist:detail")
        )

        self.assertContains(
            response,
            "Your wishlist is empty.",
        )

    def test_wishlist_page_reuses_loaded_ids_without_cross_customer_cache(self):
        add_to_wishlist(self.other_customer, self.product.pk)

        # Both empty and nonempty pages must avoid a second ID query.
        with patch(
            "apps.wishlist.context_processors.get_wishlist_product_ids",
            side_effect=AssertionError("Wishlist IDs should already be loaded"),
        ):
            response = self.client.get(reverse("wishlist:detail"))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.context["wishlist_product_ids"], set())
            self.assertEqual(response.context["wishlist_count"], 0)

            self.client.force_login(self.other_customer)
            response = self.client.get(reverse("wishlist:detail"))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.context["wishlist_product_ids"], {self.product.pk})
            self.assertEqual(response.context["wishlist_count"], 1)
            self.assertContains(response, 'aria-pressed="true"')

            self.client.force_login(self.customer)
            response = self.client.get(reverse("wishlist:detail"))
            self.assertEqual(response.context["wishlist_product_ids"], set())
            self.assertEqual(response.context["wishlist_count"], 0)

    def test_guest_requires_login(self):

        self.client.logout()

        response = self.client.get(
            reverse("wishlist:detail")
        )

        self.assertEqual(
            response.status_code,
            302,
        )

        self.assertIn(
            reverse("customer:login"),
            response.url,
        )

    def test_guest_ajax_add_requires_login(self):

        self.client.logout()

        response = self.add_product()

        self.assertEqual(
            response.status_code,
            401,
        )

        self.assertIn(
            "login_url",
            response.json(),
        )

        self.assertFalse(
            WishlistItem.objects.exists()
        )

    def test_admin_cannot_access_wishlist(self):

        self.client.force_login(
            self.admin
        )

        response = self.client.get(
            reverse("wishlist:detail")
        )

        self.assertEqual(
            response.status_code,
            403,
        )

    def test_admin_cannot_add_wishlist(self):

        self.client.force_login(
            self.admin
        )

        response = self.add_product()

        self.assertEqual(
            response.status_code,
            403,
        )

    def test_add_product(self):

        response = self.add_product()

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertTrue(
            response.json()["saved"]
        )

        self.assertEqual(
            response.json()["wishlist_count"],
            1,
        )

        self.assertTrue(
            WishlistItem.objects.filter(
                user=self.customer,
                product=self.product,
            ).exists()
        )

    def test_duplicate_add_is_idempotent(self):

        self.add_product()
        self.add_product()

        self.assertEqual(
            WishlistItem.objects.count(),
            1,
        )

    def test_database_unique_constraint(self):

        add_to_wishlist(
            self.customer,
            self.product.pk,
        )

        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                WishlistItem.objects.create(
                    user=self.customer,
                    product=self.product,
                )

    def test_remove_product(self):

        self.add_product()

        response = self.remove_product()

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertFalse(
            response.json()["saved"]
        )

        self.assertFalse(
            WishlistItem.objects.exists()
        )

    def test_remove_is_idempotent(self):

        response = self.remove_product()

        self.assertEqual(
            response.status_code,
            200,
        )

    def test_other_customer_item_not_removed(self):

        add_to_wishlist(
            self.other_customer,
            self.product.pk,
        )

        self.remove_product()

        self.assertTrue(
            WishlistItem.objects.filter(
                user=self.other_customer,
                product=self.product,
            ).exists()
        )

    def test_other_customer_item_not_displayed(self):

        add_to_wishlist(
            self.other_customer,
            self.product.pk,
        )

        response = self.client.get(
            reverse("wishlist:detail")
        )

        self.assertEqual(
            len(response.context["items"]),
            0,
        )

    def test_wishlist_persists_across_sessions(self):

        self.add_product()

        another_client = Client()

        another_client.force_login(
            self.customer
        )

        response = another_client.get(
            reverse("wishlist:detail")
        )

        self.assertEqual(
            response.context["wishlist_count"],
            1,
        )

    def test_header_wishlist_count(self):

        self.add_product()

        response = self.client.get(
            reverse("storefront:home")
        )

        self.assertEqual(
            response.context["wishlist_count"],
            1,
        )

    def test_product_detail_heart_is_saved(self):

        self.add_product()

        response = self.client.get(
            reverse(
                "storefront:product_detail",
                args=[self.product.slug],
            )
        )

        self.assertContains(
            response,
            'aria-pressed="true"',
        )

    def test_shop_card_contains_wishlist_form(self):

        response = self.client.get(
            reverse("storefront:shop")
        )

        self.assertContains(
            response,
            "data-wishlist-heart",
        )

    def test_draft_product_rejected(self):

        self.product.status = ProductStatus.DRAFT

        self.product.save(
            update_fields=["status"]
        )

        response = self.add_product()

        self.assertEqual(
            response.status_code,
            400,
        )

        self.assertFalse(
            WishlistItem.objects.exists()
        )

    def test_archived_product_rejected(self):

        self.product.status = ProductStatus.ARCHIVED

        self.product.save(
            update_fields=["status"]
        )

        response = self.add_product()

        self.assertEqual(
            response.status_code,
            400,
        )

    def test_inactive_category_rejected(self):

        self.category.is_active = False

        self.category.save(
            update_fields=["is_active"]
        )

        response = self.add_product()

        self.assertEqual(
            response.status_code,
            400,
        )

    def test_out_of_stock_product_can_be_saved(self):

        self.product.stock_quantity = 0

        self.product.save(
            update_fields=["stock_quantity"]
        )

        response = self.add_product()

        self.assertEqual(
            response.status_code,
            200,
        )

    def test_archived_saved_product_is_unavailable(self):

        self.add_product()

        self.product.status = ProductStatus.ARCHIVED

        self.product.save(
            update_fields=["status"]
        )

        response = self.client.get(
            reverse("wishlist:detail")
        )

        self.assertContains(
            response,
            "Product unavailable",
        )

    def test_move_to_cart(self):

        self.add_product()

        response = self.move_product()

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertEqual(
            response.json()["cart_count"],
            1,
        )

        self.assertFalse(
            WishlistItem.objects.exists()
        )

        cart = Cart.objects.get(
            user=self.customer
        )

        item = cart.items.get()

        self.assertEqual(
            item.product_id,
            self.product.pk,
        )

        self.assertEqual(
            item.quantity,
            1,
        )

    def test_move_to_cart_respects_stock(self):

        self.add_product()

        self.product.stock_quantity = 0

        self.product.save(
            update_fields=["stock_quantity"]
        )

        response = self.move_product()

        self.assertEqual(
            response.status_code,
            400,
        )

        self.assertTrue(
            WishlistItem.objects.exists()
        )

        self.assertFalse(
            CartItem.objects.exists()
        )

    def test_move_variant_product_requires_selection(self):

        ProductVariant.objects.create(
            product=self.product,
            sku="WL-001-BLK",
            color="Black",
            material="pla",
            stock_quantity=5,
            is_active=True,
        )

        self.add_product()

        response = self.move_product()

        self.assertEqual(
            response.status_code,
            400,
        )

        self.assertTrue(
            WishlistItem.objects.exists()
        )

        self.assertFalse(
            CartItem.objects.exists()
        )

    def test_move_other_customer_item_rejected(self):

        add_to_wishlist(
            self.other_customer,
            self.product.pk,
        )

        response = self.move_product()

        self.assertEqual(
            response.status_code,
            404,
        )

        self.assertTrue(
            WishlistItem.objects.filter(
                user=self.other_customer,
                product=self.product,
            ).exists()
        )

        self.assertFalse(
            CartItem.objects.exists()
        )

    def test_mutations_require_post(self):

        for name in [
            "wishlist:add",
            "wishlist:remove",
            "wishlist:move",
        ]:

            with self.subTest(name=name):

                response = self.client.get(
                    reverse(
                        name,
                        args=[self.product.pk],
                    )
                )

                self.assertEqual(
                    response.status_code,
                    405,
                )

    def test_mutation_requires_csrf(self):

        client = Client(
            enforce_csrf_checks=True
        )

        client.force_login(
            self.customer
        )

        response = client.post(
            reverse(
                "wishlist:add",
                args=[self.product.pk],
            )
        )

        self.assertEqual(
            response.status_code,
            403,
        )

    def test_external_redirect_rejected(self):

        response = self.client.post(
            reverse(
                "wishlist:add",
                args=[self.product.pk],
            ),
            {
                "next": "https://example.com",
            },
        )

        self.assertRedirects(
            response,
            reverse("wishlist:detail"),
        )

    def test_regular_form_redirect(self):

        response = self.client.post(
            reverse(
                "wishlist:add",
                args=[self.product.pk],
            ),
            {
                "next": reverse("storefront:shop"),
            },
        )

        self.assertRedirects(
            response,
            reverse("storefront:shop"),
        )

    def test_move_does_not_deduct_inventory(self):

        self.add_product()

        response = self.move_product()

        self.assertEqual(
            response.status_code,
            200,
        )

        self.product.refresh_from_db()

        self.assertEqual(
            self.product.stock_quantity,
            10,
        )