from django.test import TestCase
from apps.catalog.models import Category, Product, ProductVariant
from apps.catalog.selectors.product_selector import get_products, get_product_statistics


class InventoryDisplayTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name="Stock", slug="stock")
        self.product = Product.objects.create(category=category, name="Stock", slug="stock", sku="ST", price=10, stock_quantity=20, status="active")

    def variant(self, active=True, stock=2):
        return ProductVariant.objects.create(product=self.product, sku="V", color="Black", size="M", stock_quantity=stock, is_active=active)

    def test_base(self):
        self.assertEqual(self.product.available_stock, 20)

    def test_variant(self):
        self.variant()
        self.assertEqual(self.product.available_stock, 2)
        self.assertEqual(get_products(stock="low").get().sellable_quantity, 2)
        self.assertEqual(get_product_statistics()["low_stock"], 1)

    def test_disabled(self):
        self.variant(False)
        self.assertFalse(self.product.is_in_stock)
        self.assertEqual(self.product.stock_label, "Unavailable")
        self.assertEqual(get_products(stock="out").count(), 1)

    def test_made_to_order(self):
        self.product.fulfillment_type = "made_to_order"
        self.assertEqual(self.product.stock_label, "Made to order")
        self.variant(False)
        self.assertFalse(self.product.is_in_stock)
