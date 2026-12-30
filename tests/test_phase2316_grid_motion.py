"""Product grid entry motion is progressive enhancement; catalog layout stays intact."""
from pathlib import Path

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Category, Product


class GridMotionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        category = Category.objects.create(name="Motion gifts", slug="motion-gifts")
        cls.item = Product.objects.create(
            category=category, name="Motion product", slug="motion-product",
            sku="MOTION-01", price=149, status="active",
            fulfillment_type="made_to_order", is_featured=True,
        )
        Product.objects.create(
            category=category, name="Motion related", slug="motion-related",
            sku="MOTION-02", price=169, status="active", fulfillment_type="made_to_order",
        )

    def test_public_grids_include_motion_without_parent_double_reveal(self):
        home = self.client.get(reverse("storefront:home"))
        self.assertContains(home, "storefront/js/grid_motion.js")
        self.assertContains(home, 'class="product-grid home-product-grid" data-quick-group=')
        self.assertNotContains(home, 'class="product-grid home-product-grid" data-reveal')
        self.assertContains(home, "Motion product")
        shop = self.client.get(reverse("storefront:shop"))
        self.assertContains(shop, "storefront/js/grid_motion.js")
        self.assertContains(shop, 'data-shop-grid')
        detail = self.client.get(reverse("storefront:product_detail", args=[self.item.slug]))
        self.assertContains(detail, "storefront/js/grid_motion.js")
        self.assertContains(detail, 'data-quick-group="You may also like"')
        self.assertContains(detail, "Motion related")

    def test_non_catalog_purchase_and_account_pages_unaffected(self):
        for route in ("customer:login", "cart:detail"):
            response = self.client.get(reverse(route))
            self.assertNotContains(response, "grid_motion.js")

    def test_motion_is_capped_and_listens_for_infinite_scroll(self):
        js = (Path(settings.BASE_DIR) / "static/storefront/js/grid_motion.js").read_text(encoding="utf-8")
        for statement in ('p3d:shop-cards-added', 'prefers-reduced-motion: reduce',
                          'Math.min(index', 'observer.unobserve(card)', 'focusin',
                          'opacity: .78', 'duration: compact ? 260 : 320'):
            self.assertIn(statement, js)
        self.assertNotIn("preventDefault", js)
        self.assertNotIn("fetch(", js)
