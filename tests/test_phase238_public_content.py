from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.cms.models import BusinessSettings, CmsPage
from apps.cms.page_defaults import PAGE_DEFAULTS
from apps.cms.page_suggestions import PAGE_SUGGESTIONS
from apps.cms.management.commands.populate_public_pages import classify


class PopulatePublicPagesTests(TestCase):
    def page(self, slug):
        return CmsPage.objects.get(slug=slug)

    def run_command(self, *args):
        out = StringIO()
        call_command("populate_public_pages", *args, stdout=out)
        return out.getvalue()

    def contact_details(self):
        business, _ = BusinessSettings.objects.get_or_create(pk=1)
        BusinessSettings.objects.filter(pk=business.pk).update(
            legal_name="Pocket3D Example Studio", support_email="support@example.com",
            support_phone="+919000000000", business_address_line_1="12 Example Road",
            business_city="Nagercoil", business_state="TN", business_postal_code="629001",
            business_hours="Mon–Sat", grievance_name="Example Officer",
            grievance_designation="Support", grievance_email="officer@example.com",
        )

    def test_dry_run_and_apply_populate_empty_drafts_without_publication(self):
        for slug in PAGE_SUGGESTIONS:
            CmsPage.objects.filter(slug=slug).update(content="<p>&nbsp;</p>", status="draft")
        self.run_command("--dry-run")
        self.assertEqual(self.page("about-us").content, "<p>&nbsp;</p>")
        result = self.run_command("--apply")
        self.assertIn("Saved 5 page(s)", result)
        for slug, expected in PAGE_SUGGESTIONS.items():
            page = self.page(slug)
            self.assertEqual(page.content, expected["content"])
            self.assertEqual(page.status, "draft")
            self.assertTrue(page.requires_business_review)
        result = self.run_command("--apply")
        self.assertIn("Saved 0 page(s)", result)

    def test_missing_page_and_custom_content(self):
        CmsPage.objects.filter(slug="contact-us").delete()
        CmsPage.objects.filter(slug="about-us").update(
            content="<p>My own business story.</p>", status="draft",
        )
        self.run_command("--apply")
        self.assertEqual(self.page("contact-us").content, PAGE_SUGGESTIONS["contact-us"]["content"])
        self.assertEqual(self.page("about-us").content, "<p>My own business story.</p>")

    def test_generated_legacy_draft_preserves_custom_title_and_summary(self):
        page = self.page("about-us")
        CmsPage.objects.filter(pk=page.pk).update(
            title="My custom title", summary="My custom summary",
            content=PAGE_DEFAULTS["about-us"]["content"], status="draft",
        )
        self.run_command("--apply")
        page.refresh_from_db()
        self.assertEqual(page.title, "My custom title")
        self.assertEqual(page.summary, "My custom summary")
        self.assertEqual(page.content, PAGE_SUGGESTIONS["about-us"]["content"])

    def test_published_policy_requires_explicit_review_and_version_is_incremented(self):
        CmsPage.objects.filter(slug="privacy-policy").update(
            content="", status="published", policy_version=4, published_at=timezone.now()
        )
        CmsPage.objects.filter(slug="terms-and-conditions").update(
            content="<p>Approved custom terms.</p>", status="published", policy_version=7,
        )
        self.contact_details()
        self.run_command("--apply")
        self.assertEqual(self.page("privacy-policy").content, "")
        self.assertEqual(self.page("privacy-policy").policy_version, 4)
        self.run_command("--apply", "--publish-reviewed")
        page = self.page("privacy-policy")
        self.assertEqual(page.content, PAGE_SUGGESTIONS["privacy-policy"]["content"])
        self.assertEqual(page.status, "published")
        self.assertFalse(page.requires_business_review)
        self.assertEqual(page.policy_version, 5)
        self.assertEqual(self.page("terms-and-conditions").content, "<p>Approved custom terms.</p>")
        self.assertEqual(self.page("terms-and-conditions").policy_version, 7)
        self.run_command("--apply", "--publish-reviewed")
        self.assertEqual(self.page("privacy-policy").policy_version, 5)

    def test_publish_reviewed_requires_contact_details_for_contact_and_policies(self):
        BusinessSettings.objects.all().update(
            legal_name="", support_email="", support_phone="", whatsapp_number="",
        )
        for slug in PAGE_SUGGESTIONS:
            CmsPage.objects.filter(slug=slug).update(content="", status="draft")
        self.run_command("--apply", "--publish-reviewed")
        self.assertEqual(self.page("about-us").status, "published")
        self.assertEqual(self.page("contact-us").status, "draft")
        self.assertEqual(self.page("privacy-policy").status, "draft")
        self.assertEqual(self.page("privacy-policy").content, PAGE_SUGGESTIONS["privacy-policy"]["content"])

    def test_custom_nonempty_text_is_not_treated_as_placeholder(self):
        page = self.page("about-us")
        page.content = "<p>Our placeholder collection is handmade.</p>"
        self.assertEqual(classify(page, "about-us", PAGE_SUGGESTIONS["about-us"]), "custom")
