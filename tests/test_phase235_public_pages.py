from decimal import Decimal
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import connection
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.cms.models import BusinessSettings, BusinessSettingsAudit, CmsPage
from apps.cms.page_defaults import PAGE_DEFAULTS


class PublicPagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser(
            email="cms235-admin@example.com", password="StrongTestPassword!123", first_name="Admin",
        )
        cls.customer = User.objects.create_user(
            email="cms235-customer@example.com", password="StrongTestPassword!123",
            first_name="Customer", role="customer",
        )
        cls.viewer = User.objects.create_user(
            email="cms235-viewer@example.com", password="StrongTestPassword!123",
            first_name="Viewer", role="staff", is_staff=True,
        )
        cls.viewer.user_permissions.add(
            Permission.objects.get(content_type__app_label="cms", codename="view_businesssettings")
        )
        cls.biz = BusinessSettings.objects.create(
            store_name="Pocket3D", standard_shipping=Decimal("80.00"), allow_guest_cart=False,
        )

    def details(self, **overrides):
        data = {
            "legal_name": "Pocket3D Test Studio", "business_address_line_1": "12 Example Road",
            "business_address_line_2": "", "business_city": "Colachel",
            "business_state": "TN", "business_postal_code": "629251",
            "support_email": "support235@example.com", "support_phone": "+91 9000000000",
            "whatsapp_number": "+91 90000 00001", "business_hours": "Mon-Sat, 10 AM-6 PM",
            "contact_note": "Send your order number.", "grievance_name": "Test Officer",
            "grievance_designation": "Customer Support", "grievance_email": "officer235@example.com",
            "grievance_phone": "+91 9000000002",
        }
        data.update(overrides)
        return data

    def test_recommended_pages_seeded_as_drafts_with_existing_slugs(self):
        for slug, defaults in PAGE_DEFAULTS.items():
            page = CmsPage.objects.get(slug=slug)
            self.assertEqual(page.title, defaults["title"])
            self.assertEqual(page.status, "draft")
            self.assertTrue(page.requires_business_review)
            self.assertTrue(page.show_in_footer)
            self.assertEqual(page.content, defaults["content"])
            self.assertEqual(self.client.get(page.get_absolute_url()).status_code, 404)
        self.assertFalse(CmsPage.objects.filter(slug="refund-and-cancellation-policy").exists())

    def test_permission_and_csrf(self):
        url = reverse("dashboard:public_contact")
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.post(url, self.details()).status_code, 403)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)
        self.assertEqual(csrf_client.post(url, self.details()).status_code, 403)
        self.assertFalse(BusinessSettingsAudit.objects.exists())

    def test_contact_save_updates_public_pages_and_preserves_checkout_settings(self):
        self.client.force_login(self.admin)
        url = reverse("dashboard:public_contact")
        self.assertRedirects(self.client.post(url, self.details()), url)
        self.biz.refresh_from_db()
        self.assertEqual(self.biz.whatsapp_number, "+919000000001")
        self.assertEqual(self.biz.standard_shipping, Decimal("80.00"))
        self.assertFalse(self.biz.allow_guest_cart)
        self.assertFalse(self.biz.tax_enabled)
        audit = BusinessSettingsAudit.objects.get(summary="Updated public contact details")
        self.assertEqual(audit.after_state["grievance_email"], "officer235@example.com")
        self.assertRedirects(self.client.post(url, self.details()), url)
        self.assertEqual(BusinessSettingsAudit.objects.count(), 1)

        for slug in PAGE_DEFAULTS:
            CmsPage.objects.filter(slug=slug).update(status="published", requires_business_review=False)
        contact_url = CmsPage.objects.get(slug="contact-us").get_absolute_url()
        self.client.logout()
        response = self.client.get(contact_url)
        for value in (
            "Pocket3D Test Studio", "support235@example.com", "12 Example Road",
            "Mon-Sat, 10 AM-6 PM", "Test Officer", "officer235@example.com",
            "https://wa.me/919000000001",
        ):
            self.assertContains(response, value)
        for slug in PAGE_DEFAULTS:
            page = CmsPage.objects.get(slug=slug)
            self.assertContains(response, page.get_absolute_url())
            self.assertEqual(self.client.get(page.get_absolute_url()).status_code, 200)
        policy = self.client.get(CmsPage.objects.get(slug="privacy-policy").get_absolute_url())
        self.assertContains(policy, "officer235@example.com")

        self.client.force_login(self.admin)
        self.assertRedirects(
            self.client.post(url, self.details(support_email="new235@example.com", whatsapp_number="")),
            url,
        )
        self.client.logout()
        updated = self.client.get(contact_url)
        self.assertContains(updated, "new235@example.com")
        self.assertNotContains(updated, "support235@example.com")
        self.assertNotContains(updated, "https://wa.me/919000000001")

    def test_validation_and_escaping(self):
        self.client.force_login(self.admin)
        url = reverse("dashboard:public_contact")
        self.assertEqual(self.client.post(url, self.details(whatsapp_number="javascript:123")).status_code, 400)
        self.assertEqual(self.client.post(url, self.details(business_postal_code="000000")).status_code, 400)
        self.assertFalse(BusinessSettingsAudit.objects.exists())
        self.assertRedirects(self.client.post(url, self.details(contact_note="<script>alert('bad')</script>")), url)
        page = CmsPage.objects.get(slug="contact-us")
        preview = self.client.get(page.get_absolute_url() + "?preview=1")
        self.assertContains(preview, "Draft preview")
        self.assertContains(preview, "&lt;script&gt;")
        self.assertNotContains(preview, "<script>alert('bad')</script>")

    def test_suggestion_does_not_rewrite_published_page_and_review_blocks_quick_publish(self):
        page = CmsPage.objects.get(slug="privacy-policy")
        self.client.force_login(self.admin)
        edit_url = reverse("dashboard:cms_page_update", args=[page.pk])
        toggle_url = reverse("dashboard:cms_page_toggle_status", args=[page.pk])
        self.assertRedirects(self.client.post(toggle_url), edit_url)
        page.refresh_from_db()
        self.assertEqual(page.status, "draft")

        page.status = "published"
        page.requires_business_review = False
        page.content = "<p>Our approved custom privacy policy.</p>"
        page.published_at = timezone.now()
        page.policy_version = 3
        page.save()
        response = self.client.get(edit_url + "?suggested=1")
        self.assertContains(response, "Suggested content is loaded")
        self.assertContains(response, "How we use information")
        page.refresh_from_db()
        self.assertEqual(page.content, "<p>Our approved custom privacy policy.</p>")
        self.assertEqual(page.policy_version, 3)
        self.assertEqual(page.status, "published")

    def test_explicit_review_and_publish(self):
        page = CmsPage.objects.get(slug="terms-and-conditions")
        self.client.force_login(self.admin)
        edit_url = reverse("dashboard:cms_page_update", args=[page.pk])
        data = {
            "title": page.title, "slug": page.slug, "page_type": "legal", "status": "published",
            "summary": page.summary, "content": page.content, "is_legal_required": "on",
            "show_in_footer": "on", "display_order": page.display_order,
            "requires_business_review": "on",
        }
        rejected = self.client.post(edit_url, data)
        self.assertContains(rejected, "Review the content", status_code=400)
        page.refresh_from_db()
        self.assertEqual(page.status, "draft")
        data.pop("requires_business_review")
        self.assertRedirects(self.client.post(edit_url, data), reverse("dashboard:cms_page_list"))
        page.refresh_from_db()
        self.assertEqual(page.status, "published")
        self.assertFalse(page.requires_business_review)

    def test_migration_preserves_custom_or_published_content(self):
        migration = import_module("apps.cms.migrations.0006_seed_pocket3d_pages")
        about = CmsPage.objects.get(slug="about-us")
        CmsPage.objects.filter(pk=about.pk).update(**migration.ORIGINAL["about-us"])
        contact = CmsPage.objects.get(slug="contact-us")
        CmsPage.objects.filter(pk=contact.pk).update(content="<p>Custom contact page.</p>")
        privacy = CmsPage.objects.get(slug="privacy-policy")
        CmsPage.objects.filter(pk=privacy.pk).update(
            **migration.ORIGINAL["privacy-policy"], status="published", policy_version=7,
        )
        migration.seed_pages(apps, SimpleNamespace(connection=connection))
        about.refresh_from_db()
        contact.refresh_from_db()
        privacy.refresh_from_db()
        self.assertEqual(about.content, PAGE_DEFAULTS["about-us"]["content"])
        self.assertEqual(contact.content, "<p>Custom contact page.</p>")
        self.assertEqual(privacy.content, migration.ORIGINAL["privacy-policy"]["content"])
        self.assertEqual(privacy.policy_version, 7)
        self.assertEqual(privacy.status, "published")
