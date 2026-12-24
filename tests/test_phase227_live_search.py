from decimal import Decimal
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.catalog.constants import ProductStatus
from apps.catalog.models import Category, Product, ProductImage, ProductVariant
from apps.storefront.search import search_suggestions


class SmartLiveSearchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.parent = Category.objects.create(name="Christmas Gifts", slug="christmas-gifts")
        cls.child = Category.objects.create(name="Ornaments", slug="ornaments", parent=cls.parent)
        cls.hidden_parent = Category.objects.create(
            name="Christmas Hidden", slug="christmas-hidden", is_active=False
        )
        cls.hidden_child = Category.objects.create(
            name="Christmas Hidden Child", slug="christmas-hidden-child", parent=cls.hidden_parent
        )
        cls.hidden = Category.objects.create(
            name="Christmas Disabled", slug="christmas-disabled", is_active=False
        )
        cls.offer = cls.product("Christmas Tree", "tree", offer_price=Decimal("249.00"))
        cls.variant = cls.product("Christmas Star", "star")
        ProductVariant.objects.create(
            product=cls.variant, sku="VAR-1", color="Red", price_override=Decimal("199.00")
        )
        ProductVariant.objects.create(
            product=cls.variant, sku="VAR-2", color="Green", price_override=Decimal("299.00")
        )
        ProductVariant.objects.create(
            product=cls.variant, sku="VAR-3", color="Black", price_override=Decimal("99.00"),
            is_active=False,
        )
        cls.inactive_variant = cls.product("Christmas Unavailable", "unavailable")
        ProductVariant.objects.create(product=cls.inactive_variant, sku="VAR-4", is_active=False)
        cls.product("Christmas Draft", "draft", status=ProductStatus.DRAFT)
        cls.product("Christmas Archived", "archived", status=ProductStatus.ARCHIVED)
        cls.product("Christmas Hidden Product", "hidden", category=cls.hidden)
        cls.product("Christmas Hidden Child Product", "hidden-child", category=cls.hidden_child)
        cls.product("Desk Organizer", "organizer", short_description="A Christmas desk gift")
        ProductImage.objects.create(product=cls.offer, image="catalog/products/second.jpg", sort_order=2)
        ProductImage.objects.create(product=cls.offer, image="catalog/products/first.jpg", sort_order=1)

    @classmethod
    def product(cls, name, slug, **kwargs):
        defaults = {
            "category": cls.child, "price": Decimal("399.00"),
            "status": ProductStatus.ACTIVE, "stock_quantity": 4,
        }
        defaults.update(kwargs)
        return Product.objects.create(name=name, slug=slug, sku=f"SEARCH-{slug}", **defaults)

    def get(self, query):
        return self.client.get(reverse("storefront:search_suggestions"), {"q": query})

    def test_public_visibility_and_existing_price_logic(self):
        response = self.get("christmas")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response["X-Robots-Tag"], "noindex")
        data = response.json()
        products = {p["name"]: p for p in data["products"]}
        self.assertEqual(set(products), {
            "Christmas Tree", "Christmas Star", "Christmas Unavailable", "Desk Organizer",
        })
        self.assertEqual(products["Christmas Tree"]["price"], "₹249.00")
        self.assertEqual(products["Christmas Star"]["price"], "₹199.00 – ₹299.00")
        self.assertEqual(products["Christmas Unavailable"]["price"], "Unavailable")
        self.assertEqual(products["Christmas Tree"]["url"], reverse("storefront:product_detail", args=["tree"]))
        self.assertEqual(set(products["Christmas Tree"]), {
            "name", "category", "price", "url", "image", "image_fallback",
        })
        categories = {c["name"]: c for c in data["categories"]}
        self.assertEqual(set(categories), {"Christmas Gifts", "Ornaments"})
        self.assertEqual(categories["Ornaments"]["parent"], "Christmas Gifts")
        self.assertEqual(categories["Ornaments"]["url"], reverse("storefront:shop") + "?category=ornaments")

    def test_rank_and_result_limits(self):
        for index in range(12):
            self.product(f"Christmas Tree {index}", f"extra-{index}")
            Category.objects.create(name=f"Christmas Category {index}", slug=f"extra-cat-{index}")
        response = self.get("Christmas Tree").json()
        self.assertEqual(len(response["products"]), 6)
        self.assertEqual(response["products"][0]["name"], "Christmas Tree")
        self.assertEqual(len(self.get("Christmas").json()["categories"]), 4)

    def test_offer_expiry_uses_regular_price(self):
        Product.objects.filter(pk=self.offer.pk).update(offer_ends_at=timezone.now())
        self.assertEqual(self.get("Christmas Tree").json()["products"][0]["price"], "₹399.00")

    def test_thumbnail_uses_first_image_without_generating(self):
        with patch("apps.storefront.search.resolve_variant_urls", return_value={
            "webp_url": "/media/cache/opt/thumb/first.webp",
            "fallback_url": "/media/catalog/products/first.jpg",
        }) as resolver:
            data = self.get("Christmas Tree").json()
        self.assertEqual(data["products"][0]["image"], "/media/cache/opt/thumb/first.webp")
        self.assertEqual(resolver.call_count, 1)
        args, kwargs = resolver.call_args
        self.assertEqual(args[0].name, "catalog/products/first.jpg")
        self.assertEqual(kwargs["preset_name"], "thumb")

    def test_short_and_oversized_queries_do_not_access_database(self):
        factory = RequestFactory()
        for query in ("", "a", "  ", "x" * 81):
            with self.assertNumQueries(0):
                response = search_suggestions(factory.get("/search/suggestions/", {"q": query}))
            self.assertJSONEqual(response.content, {"products": [], "categories": []})

    def test_two_bounded_queries_no_n_plus_one(self):
        factory = RequestFactory()
        reverse("storefront:search_suggestions")
        with self.assertNumQueries(2):
            response = search_suggestions(factory.get("/search/suggestions/", {"q": "Christmas"}))
        self.assertEqual(response.status_code, 200)

    def test_empty_results_and_read_only(self):
        self.assertEqual(self.get("NoSuchName123").json(), {"products": [], "categories": []})
        response = self.client.post(reverse("storefront:search_suggestions"), {"q": "christmas"})
        self.assertEqual(response.status_code, 405)
