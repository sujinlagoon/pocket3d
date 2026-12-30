"""Compact collection dock markup and its unchanged storefront navigation."""
from django.test import TestCase
from django.urls import reverse
from apps.catalog.models import Category


class CollectionDockTests(TestCase):
    def test_compact_navigation_keeps_all_category_links(self):
        for name, slug in [
            ("Gifts", "gifts"),
            ("Keychains & Accessories", "keychains-accessories"),
            ("Home Decor", "home-decor"),
        ]:
            Category.objects.create(name=name, slug=slug)
        response = self.client.get(reverse("storefront:home"))
        self.assertContains(response, "home_categories.css?v=2314")
        self.assertContains(response, 'class="p3d-collections-title"')
        self.assertContains(response, 'class="text-link p3d-collections-all"')
        self.assertContains(response, 'class="p3d-category-tile"', count=3)
        for slug in ["gifts", "keychains-accessories", "home-decor"]:
            url = reverse("storefront:shop") + "?category=" + slug
            self.assertContains(response, url)
            self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(Category.objects.count(), 3)
