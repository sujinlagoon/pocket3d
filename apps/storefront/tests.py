from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from apps.catalog.constants import (
    ProductStatus,
    FulfillmentType,
)

from apps.catalog.models import (
    Category,
    Product,
    ProductVariant,
    PrintSpecification,
)

from apps.storefront.selectors import (
    get_public_products,
    get_shop_products,
)


class StorefrontTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.category = Category.objects.create(
            name="Home Decor",
            slug="home-decor",
            is_active=True,
        )

        cls.inactive_category = Category.objects.create(
            name="Hidden Category",
            slug="hidden-category",
            is_active=False,
        )

        cls.active_product = Product.objects.create(
            name="Geometric Planter",
            slug="geometric-planter",
            sku="STORE-001",
            category=cls.category,
            price=Decimal("399.00"),
            offer_price=Decimal("349.00"),
            stock_quantity=10,
            status=ProductStatus.ACTIVE,
            is_featured=True,
        )

        cls.draft_product = Product.objects.create(
            name="Hidden Draft Product",
            slug="hidden-draft-product",
            sku="STORE-002",
            category=cls.category,
            price=Decimal("299.00"),
            status=ProductStatus.DRAFT,
        )

        cls.archived_product = Product.objects.create(
            name="Archived Product",
            slug="archived-product",
            sku="STORE-003",
            category=cls.category,
            price=Decimal("499.00"),
            status=ProductStatus.ARCHIVED,
        )

        cls.hidden_product = Product.objects.create(
            name="Inactive Category Product",
            slug="inactive-category-product",
            sku="STORE-004",
            category=cls.inactive_category,
            price=Decimal("199.00"),
            status=ProductStatus.ACTIVE,
        )

        cls.second_product = Product.objects.create(
            name="Desk Organizer",
            slug="desk-organizer",
            sku="STORE-005",
            category=cls.category,
            price=Decimal("599.00"),
            stock_quantity=5,
            status=ProductStatus.ACTIVE,
        )

    def test_homepage_loads(self):

        response = self.client.get(
            reverse("storefront:home")
        )

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            "Geometric Planter",
        )

    def test_shop_loads(self):

        response = self.client.get(
            reverse("storefront:shop")
        )

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            self.active_product.name,
        )

    def test_public_products_only(self):

        products = get_public_products()

        self.assertIn(
            self.active_product,
            products,
        )

        self.assertNotIn(
            self.draft_product,
            products,
        )

        self.assertNotIn(
            self.archived_product,
            products,
        )

        self.assertNotIn(
            self.hidden_product,
            products,
        )

    def test_product_detail_loads(self):

        response = self.client.get(
            reverse(
                "storefront:product_detail",
                args=[self.active_product.slug],
            )
        )

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            self.active_product.name,
        )

    def test_draft_product_returns_404(self):

        response = self.client.get(
            reverse(
                "storefront:product_detail",
                args=[self.draft_product.slug],
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_archived_product_returns_404(self):

        response = self.client.get(
            reverse(
                "storefront:product_detail",
                args=[self.archived_product.slug],
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_inactive_category_product_returns_404(self):

        response = self.client.get(
            reverse(
                "storefront:product_detail",
                args=[self.hidden_product.slug],
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_inactive_parent_hides_products(self):

        child = Category.objects.create(
            name="Hidden Child",
            slug="hidden-child",
            parent=self.inactive_category,
            is_active=True,
        )

        product = Product.objects.create(
            name="Child Product",
            slug="child-product",
            sku="STORE-006",
            category=child,
            price=Decimal("100.00"),
            status=ProductStatus.ACTIVE,
        )

        self.assertNotIn(
            product,
            get_public_products(),
        )

    def test_search_filter(self):

        products = get_shop_products(
            search="Planter"
        )

        self.assertEqual(products.count(), 1)

        self.assertEqual(
            products.first(),
            self.active_product,
        )

    def test_category_filter(self):

        products = get_shop_products(
            category=self.category.slug
        )

        self.assertEqual(products.count(), 2)

    def test_offer_price_filter(self):

        products = get_shop_products(
            min_price="300",
            max_price="350",
        )

        self.assertEqual(products.count(), 1)

        self.assertEqual(
            products.first(),
            self.active_product,
        )

    def test_invalid_price_filter(self):

        products = get_shop_products(
            min_price="NaN",
            max_price="invalid",
        )

        self.assertEqual(products.count(), 2)

    def test_price_sorting(self):

        products = list(
            get_shop_products(sort="price_low")
        )

        self.assertEqual(
            products[0],
            self.active_product,
        )

        self.assertEqual(
            products[1],
            self.second_product,
        )

    def test_disabled_variants_not_public(self):

        active_variant = ProductVariant.objects.create(
            product=self.active_product,
            sku="STORE-001-BLK",
            color="Black",
            stock_quantity=5,
            is_active=True,
        )

        ProductVariant.objects.create(
            product=self.active_product,
            sku="STORE-001-WHT",
            color="Hidden White",
            is_active=False,
        )

        response = self.client.get(
            reverse(
                "storefront:product_detail",
                args=[self.active_product.slug],
            )
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            list(response.context["variants"]),
            [active_variant],
        )

        self.assertNotContains(
            response,
            "Hidden White",
        )

    def test_private_production_notes_not_exposed(self):

        PrintSpecification.objects.create(
            product=self.active_product,
            production_notes="PRIVATE INTERNAL NOTES",
            filament_cost=Decimal("96.00"),
        )

        response = self.client.get(
            reverse(
                "storefront:product_detail",
                args=[self.active_product.slug],
            )
        )

        self.assertNotContains(
            response,
            "PRIVATE INTERNAL NOTES",
        )

    def test_variant_stock_availability(self):

        ProductVariant.objects.create(
            product=self.active_product,
            sku="STORE-001-RED",
            color="Red",
            stock_quantity=0,
            is_active=True,
        )

        response = self.client.get(
            reverse(
                "storefront:product_detail",
                args=[self.active_product.slug],
            )
        )

        self.assertFalse(
            response.context["available"]
        )

    def test_made_to_order_availability(self):

        self.active_product.fulfillment_type = (
            FulfillmentType.MADE_TO_ORDER
        )

        self.active_product.stock_quantity = 0
        self.active_product.save()

        response = self.client.get(
            reverse(
                "storefront:product_detail",
                args=[self.active_product.slug],
            )
        )

        self.assertTrue(
            response.context["available"]
        )

    def test_shop_pagination(self):

        for index in range(13):

            Product.objects.create(
                name=f"Sample Product {index}",
                slug=f"sample-product-{index}",
                sku=f"SAMPLE-{index}",
                category=self.category,
                price=Decimal("100.00"),
                status=ProductStatus.ACTIVE,
            )

        response = self.client.get(
            reverse("storefront:shop")
        )

        page = response.context["page_obj"]

        self.assertEqual(len(page.object_list), 12)
        self.assertEqual(page.paginator.count, 15)
        self.assertTrue(page.has_next())