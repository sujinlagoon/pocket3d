from django.test import TestCase
from apps.catalog.models import Category, Product, ProductVariant
from apps.storefront.selectors import get_shop_products


class PricingDisplayTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name="Price", slug="price")
        self.product = Product.objects.create(category=category, name="Price", slug="price", sku="PRICE", price=150, offer_price=100, status="active")

    def variant(self, sku, price, active=True):
        return ProductVariant.objects.create(product=self.product, sku=sku, color=sku, price_override=price, is_active=active)

    def test_base(self):
        self.assertEqual(get_shop_products().get().price_label, "₹100.00")
        self.assertTrue(self.product.show_base_discount)

    def test_override(self):
        self.variant("A", 1)
        self.assertEqual(get_shop_products().get().price_label, "₹1.00")
        self.assertFalse(self.product.show_base_discount)
        self.assertEqual(get_shop_products(max_price="2").count(), 1)

    def test_range_and_gap(self):
        self.variant("A", 1)
        self.variant("B", None)
        self.variant("C", 999, False)
        self.assertEqual(get_shop_products().get().price_label, "₹1.00 – ₹100.00")
        self.assertEqual(get_shop_products(min_price="20", max_price="50").count(), 0)
        self.assertEqual(get_shop_products(min_price="90", max_price="110").count(), 1)

    def test_disabled(self):
        self.variant("A", 1, False)
        self.assertEqual(get_shop_products().get().price_label, "Unavailable")
        self.assertEqual(get_shop_products(max_price="200").count(), 0)

    def test_shop_rendered_variant_price(self):
        self.variant("A", 1)
        response = self.client.get("/shop/")
        self.assertContains(response, "₹1.00")
        self.assertNotContains(response, "₹150.00")
        self.assertNotContains(response, 'class="discount-label"')
        self.assertContains(response, 'data-pricing-version="68a2-fix1"')
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_home_rendered_variant_price(self):
        self.variant("A", 1)
        response = self.client.get("/")
        self.assertContains(response, "₹1.00")
        self.assertNotContains(response, 'class="discount-label"')

    def test_shop_rendered_base_discount(self):
        response = self.client.get("/shop/")
        self.assertContains(response, "₹100.00")
        self.assertContains(response, "₹150.00")
        self.assertContains(response, 'class="discount-label"')

    def test_shop_rendered_disabled_variant(self):
        self.variant("A", 1, False)
        response = self.client.get("/shop/")
        self.assertContains(response, "Unavailable")
        self.assertNotContains(response, 'class="discount-label"')
