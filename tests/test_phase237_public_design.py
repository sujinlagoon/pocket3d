"""Regression checks for the new tiles and opt-in public page design."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.cms.models import BusinessSettings, CmsPage
from apps.cms.page_defaults import PAGE_DEFAULTS
from apps.cms.page_suggestions import PAGE_SUGGESTIONS


class PublicDesignTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser(
            email="design237@example.com", password="ExamplePassword123!", first_name="Admin"
        )
        cls.biz, _ = BusinessSettings.objects.get_or_create(
            pk=1, defaults={"store_name": "Pocket3D"}
        )
        BusinessSettings.objects.filter(pk=cls.biz.pk).update(
            support_email="help237@example.com", support_phone="+91 9000000000",
            whatsapp_number="+919000000001", business_hours="Mon–Sat",
            legal_name="Pocket3D Example", grievance_name="Example Officer",
        )

    def publish(self, slug, content):
        page = CmsPage.objects.get(slug=slug)
        CmsPage.objects.filter(pk=page.pk).update(
            content=content, status="published", requires_business_review=False
        )
        return page.get_absolute_url()

    def test_public_layout_preserves_content_and_uses_safe_heading_navigation(self):
        url = self.publish("privacy-policy", "<p>Original policy text.</p><h2>One</h2><h2>Two</h2>")
        self.client.force_login(self.admin)
        response = self.client.get(url)
        self.assertContains(response, "Original policy text.")
        self.assertContains(response, "data-cms-toc")
        self.assertContains(response, "cms_navigation.js")
        self.assertContains(response, "help237@example.com")
        self.assertNotContains(response, "p3d-full-contact-card")
        self.assertNotContains(response, "Legal business name")

    def test_contact_shows_admin_configured_fields(self):
        url = self.publish("contact-us", "<p>Contact page copy.</p>")
        self.client.force_login(self.admin)
        response = self.client.get(url)
        self.assertContains(response, "p3d-cms-contact-layout")
        self.assertContains(response, "Contact page copy.")
        self.assertContains(response, "mailto:help237@example.com")
        self.assertContains(response, "tel:+919000000000")
        self.assertContains(response, "https://wa.me/919000000001")
        self.assertContains(response, "Example Officer")
        self.assertContains(response, "Mon–Sat")

    def test_suggestions_never_change_saved_content_until_save(self):
        self.publish("about-us", "<p>My saved business story.</p>")
        page = CmsPage.objects.get(slug="about-us")
        self.client.force_login(self.admin)
        url = reverse("dashboard:cms_page_update", args=[page.pk]) + "?suggested=1"
        response = self.client.get(url)
        self.assertContains(response, "For gifts, homes and local shops")
        page.refresh_from_db()
        self.assertEqual(page.content, "<p>My saved business story.</p>")
        self.assertNotEqual(PAGE_SUGGESTIONS["about-us"]["content"], PAGE_DEFAULTS["about-us"]["content"])
        self.assertEqual(set(PAGE_SUGGESTIONS), set(PAGE_DEFAULTS))

    def test_home_has_new_category_grid_and_preserves_quick_view(self):
        response = self.client.get(reverse("storefront:home"))
        self.assertContains(response, "p3d-category-grid")
        self.assertContains(response, "home_categories.css")
        self.assertContains(response, "home_product_grid.css")
        self.assertContains(response, 'data-quick-group="New arrivals"')
