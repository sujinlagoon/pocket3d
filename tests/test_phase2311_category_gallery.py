"""Regression coverage for the redesigned home collection gallery."""
from html.parser import HTMLParser

from django.test import TestCase
from django.urls import reverse
from apps.catalog.models import Category


class CollectionLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and "p3d-category-tile" in attrs.get("class", "").split():
            self.links.append(attrs["href"])


class CategoryGalleryTests(TestCase):
    def gallery(self):
        response = self.client.get(reverse("storefront:home"))
        self.assertEqual(response.status_code, 200)
        parser = CollectionLinks()
        parser.feed(response.content.decode())
        return response, parser.links

    def test_category_gallery_links_preserve_sort_visibility_and_limit(self):
        for index in range(7):
            Category.objects.create(
                name=f"Gallery Category {index}", slug=f"gallery-{index}",
                sort_order=index,
            )
        Category.objects.create(name="Hidden", slug="gallery-hidden", is_active=False)
        parent = Category.objects.get(slug="gallery-0")
        Category.objects.create(name="Nested", slug="gallery-nested", parent=parent)
        before = list(Category.objects.order_by("pk").values())
        response, links = self.gallery()
        self.assertEqual(
            links,
            [reverse("storefront:shop") + f"?category=gallery-{index}" for index in range(6)],
        )
        self.assertContains(response, 'aria-labelledby="collections-heading"')
        self.assertContains(response, "home_categories.css?v=2314")
        self.assertEqual(before, list(Category.objects.order_by("pk").values()))
        for link in links:
            self.assertEqual(self.client.get(link).status_code, 200)

    def test_image_and_missing_image_use_accessible_card_names(self):
        Category.objects.create(name="Gifts", slug="gallery-gifts", image="categories/supplied-gift.png")
        Category.objects.create(name="Keychains & Accessories", slug="gallery-keychains")
        response, links = self.gallery()
        self.assertEqual(len(links), 2)
        self.assertContains(response, "supplied-gift.png")
        self.assertContains(response, "<h3>Gifts</h3>", html=True)
        self.assertContains(response, "<h3>Keychains &amp; Accessories</h3>", html=True)
        self.assertContains(response, '<span class="p3d-category-initial">K</span>', html=True)
        self.assertContains(response, 'class="p3d-category-art" aria-hidden="true"')
        self.assertNotContains(response, 'class="p3d-category-arrow"')

    def test_empty_gallery_keeps_no_collection_state(self):
        response, links = self.gallery()
        self.assertEqual(links, [])
        self.assertContains(response, "New collections are coming soon.")
