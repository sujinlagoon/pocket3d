from django.db import migrations


DEFAULT_CMS_PAGES = [
    {
        "title": "About Us",
        "slug": "about-us",
        "page_type": "standard",
        "status": "draft",
        "summary": "Our story, 3D printing craft, and studio values.",
        "content": (
            "<h2>Designed layer by layer</h2>"
            "<p>Draft placeholder for Pocket3D About Us content. Update with your studio story, "
            "materials, and craftsmanship details before publishing.</p>"
        ),
        "is_legal_required": False,
        "requires_business_review": True,
        "show_in_header": True,
        "show_in_footer": True,
        "display_order": 10,
    },
    {
        "title": "Contact Us",
        "slug": "contact-us",
        "page_type": "standard",
        "status": "draft",
        "summary": "Customer support hours, email, phone, and studio address.",
        "content": (
            "<h2>Reach Pocket3D support</h2>"
            "<p>Draft placeholder for customer support details. Support contact fields from Business "
            "Settings are displayed alongside this page once published.</p>"
        ),
        "is_legal_required": False,
        "requires_business_review": True,
        "show_in_header": False,
        "show_in_footer": True,
        "display_order": 20,
    },
    {
        "title": "Frequently Asked Questions",
        "slug": "faq",
        "page_type": "faq",
        "status": "draft",
        "summary": "Answers about 3D printed materials, care, shipping, and orders.",
        "content": (
            "<h2>Frequently Asked Questions</h2>"
            "<p>Draft FAQ placeholder. Add confirmed questions and answers about filament materials, "
            "made-to-order timelines, and product care before publishing.</p>"
        ),
        "is_legal_required": False,
        "requires_business_review": True,
        "show_in_header": False,
        "show_in_footer": True,
        "display_order": 30,
    },
    {
        "title": "Privacy Policy",
        "slug": "privacy-policy",
        "page_type": "legal",
        "status": "draft",
        "summary": "Draft privacy notice awaiting legal and business review.",
        "content": (
            "<h2>Privacy Policy (Draft for Legal Review)</h2>"
            "<p>This is an editable draft template. Review with legal counsel to describe what personal "
            "information Pocket3D collects, how orders and payments are processed, data retention timelines, "
            "and customer rights under applicable Indian law before publishing.</p>"
        ),
        "is_legal_required": True,
        "requires_business_review": True,
        "show_in_header": False,
        "show_in_footer": True,
        "display_order": 40,
    },
    {
        "title": "Terms and Conditions",
        "slug": "terms-and-conditions",
        "page_type": "legal",
        "status": "draft",
        "summary": "Draft terms of use and sale awaiting legal and business review.",
        "content": (
            "<h2>Terms and Conditions (Draft for Legal Review)</h2>"
            "<p>This is an editable draft template. Review with legal counsel to define terms of sale, "
            "pricing, order acceptance, intellectual property, and governing jurisdiction before publishing.</p>"
        ),
        "is_legal_required": True,
        "requires_business_review": True,
        "show_in_header": False,
        "show_in_footer": True,
        "display_order": 50,
    },
    {
        "title": "Shipping Policy",
        "slug": "shipping-policy",
        "page_type": "legal",
        "status": "draft",
        "summary": "Draft dispatch, delivery timelines, and shipping fee terms.",
        "content": (
            "<h2>Shipping Policy (Draft for Business Review)</h2>"
            "<p>This is an editable draft template. Confirm dispatch lead times for ready-stock and "
            "made-to-order prints, serviceable regions, and courier tracking rules before publishing.</p>"
        ),
        "is_legal_required": False,
        "requires_business_review": True,
        "show_in_header": False,
        "show_in_footer": True,
        "display_order": 60,
    },
    {
        "title": "Return and Refund Policy",
        "slug": "return-and-refund-policy",
        "page_type": "legal",
        "status": "draft",
        "summary": "Draft cancellation, return, and refund eligibility rules.",
        "content": (
            "<h2>Return and Refund Policy (Draft for Business Review)</h2>"
            "<p>This is an editable draft template. Confirm cancellation windows, damaged-in-transit claims, "
            "made-to-order exceptions, and refund timelines before publishing.</p>"
        ),
        "is_legal_required": False,
        "requires_business_review": True,
        "show_in_header": False,
        "show_in_footer": True,
        "display_order": 70,
    },
]


def seed_default_pages(apps, schema_editor):
    CmsPage = apps.get_model("cms", "CmsPage")
    for payload in DEFAULT_CMS_PAGES:
        CmsPage.objects.get_or_create(slug=payload["slug"], defaults=payload)


def unseed_default_pages(apps, schema_editor):
    CmsPage = apps.get_model("cms", "CmsPage")
    CmsPage.objects.filter(slug__in=[p["slug"] for p in DEFAULT_CMS_PAGES], status="draft").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("cms", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_default_pages, reverse_code=unseed_default_pages),
    ]
