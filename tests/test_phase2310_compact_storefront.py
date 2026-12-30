"""Ensure the storefront refresh preserves URLs, catalog data and actions."""
from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Category, Product
from apps.cms.models import CmsPage


class CompactStorefrontTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.description = (
            "Discover a creative collection of unique 3D printed gifts at Pocket3D. "
            "Find something special for birthdays, celebrations and everyday surprises. "
            "Choose imaginative designs from our collection of keepsakes and accessories."
        )
        cls.cat = Category.objects.create(
            name="Gifts", slug="compact-gifts", description=cls.description
        )
        Category.objects.create(name="Home Decor", slug="compact-home")
        cls.product = Product.objects.create(
            category=cls.cat, name="Little Cat Keychain", slug="compact-cat", sku="COMPACT-CAT",
            price="119.00", status="active", fulfillment_type="made_to_order", stock_quantity=0,
        )
        cls.related = Product.objects.create(
            category=cls.cat, name="Small Bunny Keychain", slug="compact-bunny", sku="COMPACT-BUNNY",
            price="149.00", status="active", fulfillment_type="made_to_order", stock_quantity=0,
        )

    def test_home_categories_and_product_card_actions(self):
        res = self.client.get(reverse("storefront:home"))
        self.assertContains(res, "storefront_compact.css")
        self.assertContains(res, "p3d-category-label")
        self.assertContains(res, "?category=compact-gifts")
        self.assertContains(res, self.cat.name)
        self.assertContains(res, self.product.name)
        self.assertContains(res, "data-quick-view")
        self.assertContains(res, "data-wishlist-heart")

    def test_shop_and_search_keep_product_data(self):
        for params in ({}, {"search": "Little Cat"}, {"category": self.cat.slug}):
            with self.subTest(params=params):
                res = self.client.get(reverse("storefront:shop"), params)
                self.assertContains(res, "storefront_compact.css")
                self.assertContains(res, "shop-product-grid")
                self.assertContains(res, self.product.name)
                self.assertContains(res, "119.00")
                self.assertContains(res, "data-quick-view")
                self.assertContains(res, "data-wishlist-heart")
                self.assertContains(res, reverse("storefront:product_detail", args=[self.product.slug]))
        self.assertEqual(Product.objects.count(), 2)

    def test_long_category_description_remains_available(self):
        res = self.client.get(reverse("storefront:shop"), {"category": self.cat.slug})
        self.assertContains(res, '<h1>Gifts</h1>', html=True)
        self.assertContains(res, 'class="shop-category-description"')
        self.assertContains(res, self.description)
        self.assertContains(res, "Read more")
        self.assertContains(res, "Read less")
        self.cat.refresh_from_db()
        self.assertEqual(self.cat.description, self.description)

    def test_short_category_description_is_not_collapsed(self):
        Category.objects.filter(pk=self.cat.pk).update(description="Beautiful little gifts.")
        res = self.client.get(reverse("storefront:shop"), {"category": self.cat.slug})
        self.assertContains(res, "<p>Beautiful little gifts.</p>", html=True)
        self.assertNotContains(res, 'class="shop-category-description"')

    def test_related_products_keep_shared_grid_and_detail_actions(self):
        res = self.client.get(reverse("storefront:product_detail", args=[self.product.slug]))
        self.assertContains(res, "storefront_compact.css")
        self.assertContains(res, self.related.name)
        self.assertContains(res, 'data-quick-group="You may also like"')
        self.assertContains(res, "data-quick-view")

    def test_public_cms_content_preserved(self):
        page = CmsPage.objects.get(slug="about-us")
        CmsPage.objects.filter(pk=page.pk).update(
            content="<h2>Our story</h2><p>Original studio story.</p>",
            status="published", requires_business_review=False,
        )
        res = self.client.get(page.get_absolute_url())
        self.assertContains(res, "storefront_compact.css")
        self.assertContains(res, "Original studio story.")
        self.assertContains(res, "Our story")

    def test_empty_search(self):
        res = self.client.get(reverse("storefront:shop"), {"search": "no-results-2310"})
        self.assertContains(res, "empty-state")
        self.assertNotContains(res, "data-quick-view")
