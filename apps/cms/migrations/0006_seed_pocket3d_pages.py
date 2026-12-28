from django.db import migrations

# Frozen migration data; do not import editable runtime defaults.
RECOMMENDED = {'about-us': {'title': 'About Us',
              'summary': 'Thoughtfully designed. Beautifully 3D printed.',
              'content': '<p>At Pocket3D, we bring creative ideas to life through 3D printing. We design and make '
                         'unique gifts, decorative pieces, accessories and practical products for everyday '
                         'life.</p>\n'
                         '<h2>Our approach</h2>\n'
                         '<p>We combine creativity, thoughtful design and modern manufacturing to make products '
                         'that feel different. Every design is built layer by layer.</p>\n'
                         '<h2>Made for everyday moments</h2>\n'
                         '<p>Whether you are looking for a thoughtful gift or something for your own space, our '
                         'goal is to offer attractive products with attention to detail.</p>\n'
                         '<p><strong>Creativity. Quality. Innovation.</strong></p>',
              'page_type': 'standard',
              'is_legal_required': False,
              'show_in_header': True,
              'display_order': 10,
              'status': 'draft',
              'requires_business_review': True,
              'show_in_footer': True},
 'contact-us': {'title': 'Contact Us',
                'summary': 'Product questions, orders and business enquiries.',
                'content': '<p>We would love to hear from you. Get in touch for product enquiries, order '
                           'assistance, bulk orders or business partnerships.</p>\n'
                           '<p>For order-related enquiries, please include your order number so we can help you '
                           'more efficiently.</p>\n'
                           '<p>For complaints, we aim to acknowledge your grievance within 48 hours and work '
                           'towards resolution within one month, in line with applicable requirements.</p>',
                'page_type': 'standard',
                'is_legal_required': False,
                'show_in_header': False,
                'display_order': 20,
                'status': 'draft',
                'requires_business_review': True,
                'show_in_footer': True},
 'privacy-policy': {'title': 'Privacy Policy',
                    'summary': 'How Pocket3D handles your personal information.',
                    'content': '<p>We respect your privacy. This policy explains the personal information we may '
                               'collect and how we use it when you visit or shop with Pocket3D.</p>\n'
                               '<h2>Information we collect</h2>\n'
                               '<p>We may collect your name, email address, phone number, delivery address, '
                               'account information, order details and website usage information.</p>\n'
                               '<h2>How we use information</h2>\n'
                               '<ul><li>Manage your account and fulfil orders.</li><li>Process payments, arrange '
                               'delivery and provide customer support.</li><li>Protect the website from misuse '
                               'and improve our services.</li><li>Keep records where required for business or '
                               'legal purposes.</li></ul>\n'
                               '<h2>Payment and service partners</h2>\n'
                               '<p>Online payments are handled by payment service providers. Relevant details may '
                               'be shared with payment, delivery and other service providers as needed to fulfil '
                               'orders or meet legal obligations.</p>\n'
                               '<h2>Cookies</h2>\n'
                               '<p>Cookies and similar session mechanisms support login, shopping carts and '
                               'website functionality. You can manage cookie preferences through your browser, '
                               'although some features may not work without required cookies.</p>\n'
                               '<h2>Data protection and retention</h2>\n'
                               '<p>We take reasonable steps to protect personal information. Information is '
                               'retained as needed for the purposes described above and applicable record-keeping '
                               'obligations.</p>\n'
                               '<h2>Your privacy choices</h2>\n'
                               '<p>You can contact us about your personal information, including requests for '
                               'access, correction or deletion and questions about consent, subject to applicable '
                               'requirements.</p>',
                    'page_type': 'legal',
                    'is_legal_required': True,
                    'show_in_header': False,
                    'display_order': 40,
                    'status': 'draft',
                    'requires_business_review': True,
                    'show_in_footer': True},
 'terms-and-conditions': {'title': 'Terms and Conditions',
                          'summary': 'Information about shopping and using Pocket3D.',
                          'content': '<p>These terms apply when you use the Pocket3D website or purchase products '
                                     'from us.</p>\n'
                                     '<h2>Products</h2>\n'
                                     '<p>Products made using 3D printing may have minor variations in colour, '
                                     'texture, visible layer lines and surface finish. This does not affect your '
                                     'rights if a product is defective or materially differs from its '
                                     'description.</p>\n'
                                     '<h2>Orders and payments</h2>\n'
                                     '<p>Prices are shown in Indian Rupees (INR). Applicable charges and taxes '
                                     'are displayed before payment. Please provide accurate order and delivery '
                                     'information.</p>\n'
                                     '<h2>Production and delivery</h2>\n'
                                     '<p>Processing and delivery times may depend on availability, manufacturing '
                                     'requirements and shipping location. We will communicate material delays '
                                     'where possible.</p>\n'
                                     '<h2>Intellectual property</h2>\n'
                                     '<p>Original Pocket3D branding, designs, photographs and website content may '
                                     'not be copied for commercial use without permission.</p>\n'
                                     '<h2>Cancellations and refunds</h2>\n'
                                     '<p>Our Refund and Cancellation Policy explains how requests are handled. '
                                     'Your remedies under applicable law remain available.</p>\n'
                                     '<h2>Customer rights</h2>\n'
                                     '<p>Nothing in these terms restricts consumer rights provided by applicable '
                                     'Indian law. Please contact our support team with questions or concerns.</p>',
                          'page_type': 'legal',
                          'is_legal_required': True,
                          'show_in_header': False,
                          'display_order': 50,
                          'status': 'draft',
                          'requires_business_review': True,
                          'show_in_footer': True},
 'return-and-refund-policy': {'title': 'Refund and Cancellation Policy',
                              'summary': 'How to request an order cancellation, return or refund.',
                              'content': '<p>We aim to make sure you receive the correct product in good '
                                         'condition.</p>\n'
                                         '<h2>Order cancellations</h2>\n'
                                         '<p>Contact our support team as soon as possible with your order number. '
                                         'Standard orders may be cancelled before dispatch and made-to-order '
                                         'products before production begins. If we cancel a prepaid order that '
                                         'cannot be fulfilled, the applicable payment will be refunded.</p>\n'
                                         '<h2>Returns and refunds</h2>\n'
                                         '<p>Please contact us if a product is damaged, defective, incorrect, '
                                         'materially different from its description, or not delivered as agreed, '
                                         'subject to applicable law. We recommend reporting delivery issues '
                                         'within 48 hours and sharing photographs when available. This '
                                         'recommendation does not limit your statutory rights.</p>\n'
                                         '<h2>Personalized and made-to-order products</h2>\n'
                                         '<p>Change-of-mind returns are generally not accepted after production '
                                         'begins for personalized products. This does not restrict applicable '
                                         'remedies for defects, damage, incorrect products or products that do '
                                         'not match what was agreed.</p>\n'
                                         '<h2>Refund processing</h2>\n'
                                         '<p>Once approved, we aim to initiate refunds within 5–7 business days '
                                         'or sooner where required by law. The time for the refund to appear may '
                                         'depend on the payment provider or bank.</p>\n'
                                         '<h2>Return shipping</h2>\n'
                                         '<p>For eligible returns caused by a product defect or our fulfilment '
                                         'error, Pocket3D will cover reasonable return shipping costs.</p>\n'
                                         '<h2>How to request assistance</h2>\n'
                                         '<p>Contact our support team with your order number and a short '
                                         'description of the issue. We will let you know the next steps.</p>',
                              'page_type': 'legal',
                              'is_legal_required': False,
                              'show_in_header': False,
                              'display_order': 70,
                              'status': 'draft',
                              'requires_business_review': True,
                              'show_in_footer': True}}

ORIGINAL = {'about-us': {'title': 'About Us',
              'summary': 'Our story, 3D printing craft, and studio values.',
              'content': '<h2>Designed layer by layer</h2><p>Draft placeholder for Pocket3D About Us content. '
                         'Update with your studio story, materials, and craftsmanship details before '
                         'publishing.</p>'},
 'contact-us': {'title': 'Contact Us',
                'summary': 'Customer support hours, email, phone, and studio address.',
                'content': '<h2>Reach Pocket3D support</h2><p>Draft placeholder for customer support details. '
                           'Support contact fields from Business Settings are displayed alongside this page once '
                           'published.</p>'},
 'privacy-policy': {'title': 'Privacy Policy',
                    'summary': 'Draft privacy notice awaiting legal and business review.',
                    'content': '<h2>Privacy Policy (Draft for Legal Review)</h2><p>This is an editable draft '
                               'template. Review with legal counsel to describe what personal information '
                               'Pocket3D collects, how orders and payments are processed, data retention '
                               'timelines, and customer rights under applicable Indian law before '
                               'publishing.</p>'},
 'terms-and-conditions': {'title': 'Terms and Conditions',
                          'summary': 'Draft terms of use and sale awaiting legal and business review.',
                          'content': '<h2>Terms and Conditions (Draft for Legal Review)</h2><p>This is an '
                                     'editable draft template. Review with legal counsel to define terms of sale, '
                                     'pricing, order acceptance, intellectual property, and governing '
                                     'jurisdiction before publishing.</p>'},
 'return-and-refund-policy': {'title': 'Return and Refund Policy',
                              'summary': 'Draft cancellation, return, and refund eligibility rules.',
                              'content': '<h2>Return and Refund Policy (Draft for Business Review)</h2><p>This is '
                                         'an editable draft template. Confirm cancellation windows, '
                                         'damaged-in-transit claims, made-to-order exceptions, and refund '
                                         'timelines before publishing.</p>'}}


def seed_pages(apps, schema_editor):
    Page = apps.get_model("cms", "CmsPage")
    database = schema_editor.connection.alias
    pages = Page.objects.using(database)
    for slug, defaults in RECOMMENDED.items():
        page, created = pages.get_or_create(slug=slug, defaults=defaults)
        if created:
            continue
        old = ORIGINAL[slug]
        # Do not replace live, manually edited, or previously published content.
        if (
            page.status == "draft" and page.published_at is None
            and page.updated_by_id is None
            and all(getattr(page, key) == value for key, value in old.items())
        ):
            pages.filter(pk=page.pk, status="draft", published_at__isnull=True,
                         updated_by__isnull=True, **old).update(
                title=defaults["title"], summary=defaults["summary"],
                content=defaults["content"], requires_business_review=True,
            )


class Migration(migrations.Migration):
    dependencies = [("cms", "0005_public_contact_details")]
    operations = [migrations.RunPython(seed_pages, reverse_code=migrations.RunPython.noop)]
