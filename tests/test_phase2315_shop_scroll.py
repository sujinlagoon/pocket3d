"""Continuous shop listing uses the existing safe, bounded catalog pagination."""
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from apps.catalog.models import Category, Product
from apps.wishlist.models import WishlistItem


class ShopScrollTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gifts = Category.objects.create(name="Gifts", slug="scroll-gifts")
        cls.other = Category.objects.create(name="Decor", slug="scroll-decor")
        for index in range(25):
            Product.objects.create(
                name=f"Scroll gift {index:02d}", slug=f"scroll-gift-{index:02d}",
                sku=f"SCROLL-GIFT-{index:02d}", category=cls.gifts,
                price=100 + index, status="active", fulfillment_type="made_to_order",
            )
        Product.objects.create(name="Other decor", slug="scroll-decor-item", sku="SCROLL-OTHER",
                               category=cls.other, price=99, status="active")
        Product.objects.create(name="Draft gift", slug="scroll-draft", sku="SCROLL-DRAFT",
                               category=cls.gifts, price=111, status="draft")
        cls.url = reverse("storefront:shop")

    def test_html_has_real_crawlable_links_and_first_batch(self):
        response = self.client.get(self.url, {"category": self.gifts.slug, "sort": "name"})
        self.assertContains(response, 'data-shop-grid')
        self.assertContains(response, 'data-shop-next')
        self.assertContains(response, 'data-shop-progress hidden')
        self.assertContains(response, 'class="product-card"', count=12)
        self.assertContains(response, "shop_scroll.js")
        self.assertContains(response, "category=scroll-gifts&amp;sort=name&amp;page=2")
        self.assertNotContains(response, "Scroll gift 12")
        regular_second = self.client.get(self.url, {"category": self.gifts.slug, "page": 2})
        self.assertContains(regular_second, "Product pagination")
        self.assertContains(regular_second, "Page 2 of 3")

    def test_fragment_batches_cover_filtered_catalog_without_repeats(self):
        params = {"category": self.gifts.slug, "search": "Scroll gift", "sort": "price_low",
                  "min_price": "100", "max_price": "124"}
        url = self.url
        observed = set()
        for number, size in [(1, 12), (2, 12), (3, 1)]:
            response = self.client.get(url, params if number == 1 else None,
                                       HTTP_X_POCKET3D_SHOP_PAGE="1")
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response.headers["Cache-Control"])
            self.assertIn("X-Pocket3D-Shop-Page", response.headers["Vary"])
            data = response.json()
            self.assertEqual(data["page"], number)
            self.assertEqual(data["total"], 25)
            self.assertEqual(data["html"].count('class="product-card"'), size)
            self.assertNotIn("Other decor", data["html"])
            self.assertNotIn("Draft gift", data["html"])
            self.assertNotIn("<html", data["html"])
            for index in range((number - 1) * 12, min(number * 12, 25)):
                slug = f"scroll-gift-{index:02d}"
                self.assertIn(reverse("storefront:product_detail", args=[slug]), data["html"])
                self.assertNotIn(slug, observed)
                observed.add(slug)
            if number < 3:
                url = data["next_url"]
                parsed = parse_qs(urlsplit(url).query)
                self.assertEqual(parsed["page"], [str(number + 1)])
                for key, value in params.items():
                    self.assertEqual(parsed[key], [value])
            else:
                self.assertEqual(data["next_url"], "")
        self.assertEqual(len(observed), 25)
        self.assertEqual(Product.objects.count(), 27)

    def test_fragment_wishlist_and_csrf_render_for_customer(self):
        customer = get_user_model().objects.create_user(
            email="scroll-test@example.com", password="test-password-123", first_name="Test", role="customer"
        )
        product = Product.objects.get(slug="scroll-gift-12")
        WishlistItem.objects.create(user=customer, product=product)
        client = Client(enforce_csrf_checks=True)
        client.force_login(customer)
        data = client.get(self.url, {"category": self.gifts.slug, "sort": "name", "page": 2},
                          HTTP_X_POCKET3D_SHOP_PAGE="1").json()
        self.assertIn('class="wishlist-heart is-saved"', data["html"])
        self.assertIn('name="csrfmiddlewaretoken"', data["html"])
        self.assertIn('data-quick-view', data["html"])

    def test_empty_and_final_page_have_no_autoload(self):
        empty = self.client.get(self.url, {"search": "nothing-here-2315"})
        self.assertNotContains(empty, "data-shop-progress")
        self.assertContains(empty, "No products found")
        final = self.client.get(self.url, {"category": self.gifts.slug, "page": 3})
        self.assertNotContains(final, "data-shop-next")
        self.assertContains(final, 'class="product-card"', count=1)
