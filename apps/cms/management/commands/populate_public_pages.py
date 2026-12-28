"""Populate only known generated pages or pages without meaningful content."""
import hashlib
from html import unescape

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from django.utils.html import strip_tags

from apps.cms.constants import CmsPageStatus, CmsPageType
from apps.cms.legacy_public_page_copy import LEGACY_COPY
from apps.cms.models import BusinessSettings, CmsPage
from apps.cms.page_suggestions import PAGE_SUGGESTIONS
from apps.cms.sanitizer import sanitize_cms_html
from apps.cms.signals import invalidate_cms_cache


def _fingerprint(content):
    return hashlib.sha256((content or "").strip().replace("\r\n", "\n").encode("utf-8")).hexdigest()


def _blank(content):
    text = unescape(strip_tags(sanitize_cms_html(content or "")))
    return not text.replace("\u200b", "").replace("\ufeff", "").strip()


def classify(page, slug, suggested):
    """Identify eligible copy without guessing whether custom text is a placeholder."""
    if page is None:
        return "missing"
    if _blank(page.content):
        return "blank"
    fingerprint = _fingerprint(page.content)
    if fingerprint == _fingerprint(suggested["content"]):
        return "current"
    legacy = LEGACY_COPY[slug]
    if fingerprint == legacy["placeholder"]:
        return "placeholder"
    if fingerprint in legacy["generated"]:
        return "legacy"
    return "custom"


def _missing_contact_fields(business):
    if business is None:
        return ["public contact details"]
    fields = [
        ("legal business name", business.legal_name),
        ("full business address", all((business.business_address_line_1, business.business_city,
                                      business.business_state, business.business_postal_code))),
        ("support email", business.support_email),
        ("phone or WhatsApp", business.support_phone or business.public_whatsapp_url),
        ("business hours", business.business_hours),
        ("grievance officer name", business.grievance_name),
        ("grievance designation", business.grievance_designation),
        ("grievance email or phone", business.grievance_email or business.grievance_phone),
    ]
    return [label for label, value in fields if not value]


class Command(BaseCommand):
    help = (
        "Fill missing, empty, or known generated Pocket3D CMS pages. "
        "Dry run by default. Custom content and substantive published content are preserved."
    )

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--dry-run", action="store_true", help="Show planned changes without saving (default).")
        mode.add_argument("--apply", action="store_true", help="Save eligible copy in the database.")
        parser.add_argument(
            "--publish-reviewed", action="store_true",
            help="Confirm that you reviewed the proposed content and want to publish generated pages. "
                 "Requires complete public contact details for contact/policy pages.",
        )
        parser.add_argument("--show-content", action="store_true", help="Print the proposed copy as HTML for review.")

    def handle(self, *args, **options):
        apply = options["apply"]
        publish = options["publish_reviewed"]
        self.stdout.write("Pocket3D public pages — " + ("APPLY" if apply else "DRY RUN (no writes)"))

        business = BusinessSettings.objects.order_by("pk").first()
        missing_details = _missing_contact_fields(business)
        if missing_details:
            self.stdout.write(self.style.WARNING(
                "Complete Studio > CMS Pages > Public Contact Details: " + ", ".join(missing_details)
            ))

        changed = 0
        with transaction.atomic():
            queryset = CmsPage.objects.all()
            if apply:
                queryset = queryset.select_for_update()
            existing = {page.slug: page for page in queryset.filter(slug__in=PAGE_SUGGESTIONS)}
            for slug, suggested in PAGE_SUGGESTIONS.items():
                page = existing.get(slug)
                kind = classify(page, slug, suggested)
                if options["show_content"]:
                    self.stdout.write("\n" + suggested["title"] + "\n" + suggested["summary"] + "\n" + suggested["content"])

                if kind == "custom":
                    self.stdout.write(f"KEEP {slug}: existing custom content")
                    continue

                published = page is not None and page.status == CmsPageStatus.PUBLISHED
                # A nonempty public policy or page is never replaced by this bulk tool,
                # even if it matches previously shipped suggested text.
                if published and kind in {"current", "legacy"}:
                    self.stdout.write(f"KEEP {slug}: existing published content")
                    continue

                # Published blanks/old placeholders require explicit approval
                # before changing live wording; never unpublish a URL.
                can_publish = publish and (slug == "about-us" or not missing_details)
                if published and not can_publish:
                    self.stdout.write(self.style.WARNING(
                        f"REVIEW {slug}: already published but {kind}; kept unchanged. "
                        "Review suggested content in Studio, or rerun with --publish-reviewed "
                        "after completing contact details."
                    ))
                    continue

                if kind == "current" and not can_publish:
                    self.stdout.write(f"READY {slug}: content already populated; draft unchanged")
                    continue

                action = "PUBLISH" if can_publish else "FILL DRAFT"
                self.stdout.write(f"{action} {slug}: {kind}")
                if not apply:
                    continue

                if page is None:
                    page = CmsPage(slug=slug, **suggested)
                    old_content = ""
                else:
                    old_content = page.content or ""
                    legacy = LEGACY_COPY[slug]
                    if not page.title.strip() or page.title in legacy["titles"]:
                        page.title = suggested["title"]
                    if not page.summary.strip() or page.summary in legacy["summaries"]:
                        page.summary = suggested["summary"]
                    page.content = suggested["content"]

                page.content = sanitize_cms_html(page.content)
                content_changed = old_content != page.content

                # Do not reuse an accepted policy version for changed wording.
                legal = suggested["page_type"] == CmsPageType.LEGAL or page.page_type == CmsPageType.LEGAL or page.is_legal_required
                if page.pk and legal and content_changed and (
                    published or page.published_at is not None or page.acceptances.exists()
                ):
                    page.policy_version = max(page.policy_version or 1, 1) + 1

                if can_publish:
                    page.status = CmsPageStatus.PUBLISHED
                    page.requires_business_review = False
                    page.published_at = page.published_at or timezone.now()
                    page.show_in_footer = True
                    if slug == "about-us":
                        page.show_in_header = True
                else:
                    page.status = CmsPageStatus.DRAFT
                    page.requires_business_review = True

                # CLI changes have no authenticated Studio editor. Avoid assigning
                # a different user's identity to the newly generated copy.
                page.updated_by = None
                page.full_clean()
                page.save()
                transaction.on_commit(lambda s=slug: invalidate_cms_cache(s))
                changed += 1

        if apply:
            self.stdout.write(self.style.SUCCESS(f"Saved {changed} page(s). Custom content preserved."))
            if not publish or missing_details:
                self.stdout.write("Review the populated pages in Studio > CMS Pages > Preview / Edit before publishing.")
        else:
            self.stdout.write("No database changes made. Use --apply to populate drafts.")
