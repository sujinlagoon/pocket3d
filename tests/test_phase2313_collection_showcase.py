"""Collection runway uses saved art and navigation without modifying catalog data."""
from pathlib import Path
from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from apps.catalog.models import Category


class CollectionShowcaseTests(TestCase):
    def test_runway_preserves_existing_art_and_catalog(self):
        Category.objects.create(name="Gifts", slug="gifts", image="categories/gift.png")
        Category.objects.create(name="Keychains & Accessories", slug="keychains")
        Category.objects.create(name="Home Decor", slug="home-decor", image="categories/decor.png")
        before = list(Category.objects.order_by("pk").values())
        response = self.client.get(reverse("storefront:home"))
        self.assertContains(response, "home_categories.css?v=2314")
        self.assertContains(response, "categories/gift.png")
        self.assertContains(response, "categories/decor.png")
        self.assertContains(response, 'class="p3d-category-tile"', count=3)
        self.assertNotContains(response, 'class="p3d-category-arrow"')
        self.assertContains(response, '<span class="p3d-category-initial">K</span>', html=True)
        for category in Category.objects.all():
            self.assertContains(response, reverse("storefront:shop") + "?category=" + category.slug)
        self.assertEqual(before, list(Category.objects.order_by("pk").values()))

    def test_responsive_runway_styles(self):
        stylesheet = Path(settings.BASE_DIR) / "static/storefront/css/home_categories.css"
        css = stylesheet.read_text(encoding="utf-8")
        for rule in ("align-items: flex-end", "overflow-x: auto", "--panel-height: 112px",
                     "--panel-height: 144px", "--panel-height: 127px",
                     "@media (max-width: 599px)", "prefers-reduced-motion", ":focus-visible"):
            self.assertIn(rule, css)
        self.assertIn("object-fit: contain", css)
        self.assertNotIn("p3d-category-arrow", css)
        label = css.split(".home-collections-section .p3d-category-label {", 1)[1].split("}", 1)[0]
        self.assertIn("text-align: center", label)
        self.assertIn("grid-template-columns: minmax(0,1fr)", label)
