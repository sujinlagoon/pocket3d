from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from apps.addresses.models import CustomerAddress
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Category, Product
from apps.cms.constants import (
    CmsPageStatus,
    CmsPageType,
    ConsentSource,
    GstRegistrationStatus,
    ShippingTaxMode,
    TaxPricingMode,
    TaxRoundingMode,
)
from apps.cms.models import (
    BusinessSettings,
    BusinessSettingsAudit,
    CmsPage,
    PolicyAcceptance,
)
from apps.cms.sanitizer import sanitize_cms_html
from apps.cms.services import get_business_settings
from apps.cms.tax import calculate_order_tax
from apps.orders.invoice_service import (
    current_financial_year,
    issue_tax_invoice_for_order,
    next_document_number,
)
from apps.orders.models import CreditNote, Order, OrderActivity, OrderInvoice
from apps.payments.models import PaymentAttempt, PaymentMethod
from apps.payments.refunds import apply_result
from apps.promotions.constants import DiscountType
from apps.promotions.models import Coupon

User = get_user_model()


def _make_png_bytes():
    buf = BytesIO()
    img = Image.new("RGBA", (16, 16), (20, 40, 60, 255))
    img.save(buf, format="PNG")
    return buf.getvalue()


class Phase13SettingsCmsTaxLegalTests(TestCase):
    PASSWORD = "StrongPassword!12345"

    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            email="p13-customer@example.com",
            password=cls.PASSWORD,
            first_name="Asha",
            last_name="Rao",
            role="customer",
        )
        cls.other_customer = User.objects.create_user(
            email="p13-other@example.com",
            password=cls.PASSWORD,
            first_name="Vikram",
            role="customer",
        )
        cls.viewer_staff = User.objects.create_user(
            email="p13-viewer@example.com",
            password=cls.PASSWORD,
            first_name="Viewer",
            role="staff",
            is_staff=True,
        )
        cls.viewer_staff.user_permissions.add(
            Permission.objects.get(codename="view_businesssettings"),
            Permission.objects.get(codename="view_cmspage"),
        )
        cls.admin = User.objects.create_superuser(
            email="p13-admin@example.com",
            password=cls.PASSWORD,
            first_name="Admin",
        )
        cls.category = Category.objects.create(
            name="Planters",
            slug="p13-planters",
            is_active=True,
        )
        cls.product_a = Product.objects.create(
            category=cls.category,
            name="Geometric Planter",
            slug="p13-geo-planter",
            sku="P13-GP-01",
            price=Decimal("500.00"),
            stock_quantity=25,
            status="active",
            hsn_code="39269099",
            gst_rate=Decimal("18.00"),
        )
        cls.product_b = Product.objects.create(
            category=cls.category,
            name="Artisan Tray",
            slug="p13-tray",
            sku="P13-TR-01",
            price=Decimal("300.00"),
            stock_quantity=25,
            status="active",
            hsn_code="39249090",
            gst_rate=Decimal("5.00"),
        )
        cls.ka_address = CustomerAddress.objects.create(
            user=cls.customer,
            default_owner=cls.customer.pk,
            address_type="home",
            full_name="Asha Rao",
            phone_number="9876543210",
            address_line_1="12 MG Road",
            city="Bengaluru",
            state="KA",
            postal_code="560001",
            country="IN",
        )
        cls.mh_address = CustomerAddress.objects.create(
            user=cls.customer,
            address_type="work",
            full_name="Asha Rao",
            phone_number="9876543210",
            address_line_1="44 Bandra West",
            city="Mumbai",
            state="MH",
            postal_code="400050",
            country="IN",
        )
        PaymentMethod.objects.get_or_create(
            code="cod",
            defaults={
                "enabled": True,
                "mode": "test",
                "cod_fee": Decimal("25.00"),
                "cod_min": Decimal("0.00"),
                "cod_max": Decimal("10000.00"),
            },
        )
        PaymentMethod.objects.filter(code="cod").update(
            enabled=True,
            cod_fee=Decimal("25.00"),
            cod_min=Decimal("0.00"),
            cod_max=Decimal("10000.00"),
        )

    def _enable_gst_settings(
        self,
        *,
        pricing_mode=TaxPricingMode.EXCLUSIVE,
        shipping_mode=ShippingTaxMode.EXEMPT,
        rounding_mode=TaxRoundingMode.PER_LINE,
        credit_note_enabled=False,
    ):
        obj, _ = BusinessSettings.objects.get_or_create(pk=1)
        obj.store_name = "Pocket3D"
        obj.legal_name = "Pocket3D Studio Pvt Ltd"
        obj.support_email = "support@pocket3d.example"
        obj.business_address_line_1 = "10 Indiranagar"
        obj.business_city = "Bengaluru"
        obj.business_state = "KA"
        obj.business_postal_code = "560038"
        obj.gst_registration_status = GstRegistrationStatus.REGULAR
        obj.gstin = "29ABCDE1234F1Z5"
        obj.tax_rules_confirmed = True
        obj.tax_enabled = True
        obj.tax_pricing_mode = pricing_mode
        obj.tax_shipping_mode = shipping_mode
        obj.tax_rounding_mode = rounding_mode
        obj.credit_note_enabled = credit_note_enabled
        obj.full_clean()
        obj.save()
        return obj

    def test_seeded_default_cms_pages_and_safe_fallback_settings(self):
        defaults = get_business_settings()
        self.assertIsNone(defaults.pk)
        self.assertEqual(defaults.store_name, "Pocket3D")
        self.assertFalse(defaults.tax_enabled)

        expected_slugs = {
            "about-us",
            "contact-us",
            "faq",
            "privacy-policy",
            "terms-and-conditions",
            "shipping-policy",
            "return-and-refund-policy",
        }
        pages = CmsPage.objects.filter(slug__in=expected_slugs)
        self.assertEqual(pages.count(), 7)
        for p in pages:
            self.assertEqual(p.status, CmsPageStatus.DRAFT)
            res = self.client.get(p.get_absolute_url())
            self.assertEqual(res.status_code, 404)

    def test_settings_validation_and_studio_permissions_and_audit(self):
        # Customer cannot access settings
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse("dashboard:business_settings")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:tax_settings")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:cms_page_list")).status_code, 403)

        # View-only staff can view but cannot POST
        self.client.force_login(self.viewer_staff)
        self.assertEqual(self.client.get(reverse("dashboard:business_settings")).status_code, 200)
        self.assertEqual(
            self.client.post(reverse("dashboard:business_settings"), {"store_name": "X"}).status_code,
            403,
        )

        # Validation: cannot enable tax without confirmation & valid GSTIN matching state
        bad = BusinessSettings(
            store_name="Pocket3D",
            business_state="KA",
            business_address_line_1="10 Road",
            business_city="Bengaluru",
            business_postal_code="560001",
            legal_name="Pocket3D Studio",
            gst_registration_status=GstRegistrationStatus.REGULAR,
            gstin="27ABCDE1234F1Z5",  # MH code 27 mismatches KA 29
            tax_rules_confirmed=False,
            tax_enabled=True,
            credit_note_enabled=True,
        )
        with self.assertRaises(ValidationError) as ctx:
            bad.full_clean()
        self.assertIn("gstin", ctx.exception.message_dict)
        self.assertIn("tax_rules_confirmed", ctx.exception.message_dict)

        # Invalid image rejected; valid PNG logo saved + audit created
        self.client.force_login(self.admin)
        invalid_res = self.client.post(
            reverse("dashboard:business_settings"),
            {
                "store_name": "Pocket3D Crafts",
                "currency": "INR",
                "instagram_url": "http://insecure.example.com",
                "standard_shipping": "60.00",
                "free_shipping_threshold": "1200.00",
            },
        )
        self.assertEqual(invalid_res.status_code, 400)

        logo = SimpleUploadedFile("logo.png", _make_png_bytes(), content_type="image/png")
        ok_res = self.client.post(
            reverse("dashboard:business_settings"),
            {
                "store_name": "Pocket3D Crafts",
                "tagline": "Crafted with precision.",
                "support_email": "help@pocket3d.example",
                "currency": "INR",
                "standard_shipping": "60.00",
                "free_shipping_threshold": "1200.00",
                "instagram_url": "https://instagram.com/pocket3d",
                "allow_guest_cart": "on",
                "require_legal_consent": "on",
                "logo": logo,
            },
        )
        self.assertRedirects(ok_res, reverse("dashboard:business_settings"))
        biz = get_business_settings()
        self.assertEqual(biz.store_name, "Pocket3D Crafts")
        self.assertEqual(biz.standard_shipping, Decimal("60.00"))
        self.assertEqual(BusinessSettingsAudit.objects.count(), 1)

        # Public storefront reflects store name & tagline cleanly
        home = self.client.get(reverse("storefront:home"))
        self.assertContains(home, "Pocket3D Crafts")
        self.assertContains(home, "Crafted with precision.")

    def test_cms_sanitization_publishing_preview_and_no_duplicate_nav(self):
        dirty = (
            '<h2>Safe Heading</h2><p onclick="alert(1)">Hello '
            '<a href="javascript:alert(2)">Bad</a> '
            '<a href="https://pocket3d.example/info">Good</a></p>'
            "<script>window.hacked=1;</script><iframe src='https://evil.test'></iframe>"
        )
        cleaned = sanitize_cms_html(dirty)
        self.assertIn("<h2>Safe Heading</h2>", cleaned)
        self.assertNotIn("<script", cleaned)
        self.assertNotIn("<iframe", cleaned)
        self.assertNotIn("onclick", cleaned)
        self.assertNotIn("javascript:", cleaned)
        self.assertIn('href="https://pocket3d.example/info"', cleaned)

        about = CmsPage.objects.get(slug="about-us")
        self.client.force_login(self.viewer_staff)
        # Staff preview works for draft
        preview = self.client.get(about.get_absolute_url() + "?preview=1")
        self.assertEqual(preview.status_code, 200)
        self.assertContains(preview, "Draft preview")

        # Publish About Us -> replaces #our-story without duplicate nav link
        self.client.force_login(self.admin)
        self.client.post(
            reverse("dashboard:cms_page_update", args=[about.pk]),
            {
                "title": "About Us",
                "slug": "about-us",
                "page_type": CmsPageType.STANDARD,
                "status": CmsPageStatus.PUBLISHED,
                "summary": "Our studio story",
                "content": dirty,
                "show_in_header": "on",
                "show_in_footer": "on",
                "display_order": 10,
            },
        )
        about.refresh_from_db()
        self.assertEqual(about.status, CmsPageStatus.PUBLISHED)
        self.assertNotIn("<script", about.content)

        self.client.logout()
        home = self.client.get(reverse("storefront:home")).content.decode()
        self.assertNotIn('href="/#our-story"', home)
        self.assertEqual(home.count(about.get_absolute_url()), 2)  # once in header, once in footer

        # Legal version increments when published legal content changes
        terms = CmsPage.objects.get(slug="terms-and-conditions")
        self.client.force_login(self.admin)
        self.client.post(
            reverse("dashboard:cms_page_update", args=[terms.pk]),
            {
                "title": terms.title,
                "slug": terms.slug,
                "page_type": CmsPageType.LEGAL,
                "status": CmsPageStatus.PUBLISHED,
                "summary": terms.summary,
                "content": "<p>Terms v1</p>",
                "is_legal_required": "on",
                "show_in_footer": "on",
                "display_order": 50,
            },
        )
        terms.refresh_from_db()
        self.assertEqual(terms.policy_version, 1)
        self.client.post(
            reverse("dashboard:cms_page_update", args=[terms.pk]),
            {
                "title": terms.title,
                "slug": terms.slug,
                "page_type": CmsPageType.LEGAL,
                "status": CmsPageStatus.PUBLISHED,
                "summary": terms.summary,
                "content": "<p>Terms v2 updated</p>",
                "is_legal_required": "on",
                "show_in_footer": "on",
                "display_order": 50,
            },
        )
        terms.refresh_from_db()
        self.assertEqual(terms.policy_version, 2)

    def test_gst_calculation_intrastate_interstate_inclusive_exclusive_and_coupons(self):
        biz = self._enable_gst_settings(
            pricing_mode=TaxPricingMode.EXCLUSIVE,
            shipping_mode=ShippingTaxMode.EXEMPT,
        )
        items = [
            SimpleNamespace(product=self.product_a, line_total=Decimal("500.00")),  # 18%
            SimpleNamespace(product=self.product_b, line_total=Decimal("300.00")),  # 5%
        ]
        # Coupon 100.00 off across 500 + 300 = 800 -> proportional: 62.50 off A (437.50), 37.50 off B (262.50)
        # Intrastate KA: tax_a = 437.50 * 0.18 = 78.75 (CGST 39.38 + SGST 39.37), tax_b = 262.50 * 0.05 = 13.13 (CGST 6.57 + SGST 6.56)
        intra = calculate_order_tax(
            business_settings=biz,
            items=items,
            coupon_discount=Decimal("100.00"),
            shipping_charge=Decimal("49.00"),
            place_of_supply="KA",
        )
        self.assertTrue(intra.tax_enabled)
        self.assertFalse(intra.is_interstate)
        self.assertEqual(intra.taxable_value, Decimal("700.00"))
        self.assertEqual(intra.tax_amount, Decimal("91.88"))
        self.assertEqual(intra.cgst_amount + intra.sgst_amount, intra.tax_amount)
        self.assertEqual(intra.igst_amount, Decimal("0.00"))
        self.assertEqual(intra.tax_added_to_total, Decimal("91.88"))

        # Interstate MH: all tax in IGST
        inter = calculate_order_tax(
            business_settings=biz,
            items=items,
            coupon_discount=Decimal("100.00"),
            shipping_charge=Decimal("49.00"),
            place_of_supply="MH",
        )
        self.assertTrue(inter.is_interstate)
        self.assertEqual(inter.cgst_amount, Decimal("0.00"))
        self.assertEqual(inter.sgst_amount, Decimal("0.00"))
        self.assertEqual(inter.igst_amount, Decimal("91.88"))

        # Inclusive mode: extracts GST without adding on top of payable total
        biz.tax_pricing_mode = TaxPricingMode.INCLUSIVE
        incl = calculate_order_tax(
            business_settings=biz,
            items=[SimpleNamespace(product=self.product_a, line_total=Decimal("590.00"))],
            coupon_discount=Decimal("0.00"),
            shipping_charge=Decimal("0.00"),
            place_of_supply="MH",
        )
        self.assertEqual(incl.taxable_value, Decimal("500.00"))
        self.assertEqual(incl.igst_amount, Decimal("90.00"))
        self.assertEqual(incl.tax_added_to_total, Decimal("0.00"))

    def test_checkout_tax_cod_stale_token_historical_preservation_and_invoice_access(self):
        # Create a pre-tax historical order while tax is disabled
        cart = Cart.objects.create(user=self.customer)
        CartItem.objects.create(cart=cart, product=self.product_a, quantity=1)
        self.client.force_login(self.customer)

        res1 = self.client.get(reverse("checkout:detail"))
        self.assertFalse(res1.context["summary"].tax_enabled)
        old_token = res1.context["cod_token"]
        self.client.post(
            reverse("checkout:place_cod"),
            {"cod_token": old_token, "payment_preview": "cod"},
        )
        hist_order = Order.objects.get(user=self.customer)
        self.assertFalse(hist_order.tax_enabled)
        self.assertEqual(hist_order.total, Decimal("574.00"))  # 500 + 49 ship + 25 cod fee
        hist_doc = self.client.get(reverse("orders:document", args=[hist_order.pk]))
        self.assertContains(hist_doc, "not a tax invoice")
        self.assertFalse(OrderInvoice.objects.filter(order=hist_order).exists())

        # Enable GST exclusive pricing + refill cart
        self._enable_gst_settings(pricing_mode=TaxPricingMode.EXCLUSIVE)
        CartItem.objects.create(cart=cart, product=self.product_a, quantity=1)
        res2 = self.client.get(reverse("checkout:detail"))
        self.assertTrue(res2.context["summary"].tax_enabled)
        self.assertEqual(res2.context["summary"].tax_amount, Decimal("90.00"))
        self.assertEqual(res2.context["summary"].total, Decimal("639.00"))  # 500 + 49 + 90
        fresh_token = res2.context["cod_token"]

        # Mutate product GST rate after token issuance -> stale token rejected!
        Product.objects.filter(pk=self.product_a.pk).update(gst_rate=Decimal("12.00"))
        stale_res = self.client.post(
            reverse("checkout:place_cod"),
            {"cod_token": fresh_token, "payment_preview": "cod"},
            follow=True,
        )
        self.assertContains(stale_res, "Checkout changed")

        # Refresh token and place tax-enabled COD order
        res3 = self.client.get(reverse("checkout:detail"))
        self.assertEqual(res3.context["summary"].tax_amount, Decimal("60.00"))
        self.client.post(
            reverse("checkout:place_cod"),
            {"cod_token": res3.context["cod_token"], "payment_preview": "cod"},
        )
        tax_order = Order.objects.filter(user=self.customer, tax_enabled=True).get()
        self.assertEqual(tax_order.tax_amount, Decimal("60.00"))
        self.assertEqual(tax_order.cgst_amount, Decimal("30.00"))
        self.assertEqual(tax_order.sgst_amount, Decimal("30.00"))
        self.assertEqual(tax_order.total, Decimal("634.00"))  # 500 + 49 + 25 + 60
        invoice = tax_order.invoice
        self.assertTrue(invoice.invoice_number.startswith(f"INV/{current_financial_year()}/"))

        # Mutate BusinessSettings later -> historical order & invoice snapshots remain immutable!
        BusinessSettings.objects.filter(pk=1).update(legal_name="Renamed Corp", gstin="29ZZZZZ9999Z1Z1")
        invoice.refresh_from_db()
        self.assertEqual(invoice.seller_legal_name, "Pocket3D Studio Pvt Ltd")
        self.assertEqual(invoice.seller_gstin, "29ABCDE1234F1Z5")

        # Historical order still untouched and not a GST invoice
        hist_order.refresh_from_db()
        self.assertEqual(hist_order.total, Decimal("574.00"))
        self.assertContains(self.client.get(reverse("orders:document", args=[hist_order.pk])), "not a tax invoice")

        # Customer invoice HTML + PDF + ownership enforcement
        doc_url = reverse("orders:document", args=[tax_order.pk])
        inv_html = self.client.get(doc_url)
        self.assertContains(inv_html, invoice.invoice_number)
        self.assertContains(inv_html, "39269099")
        inv_pdf = self.client.get(doc_url + "?format=pdf")
        self.assertEqual(inv_pdf.status_code, 200)
        self.assertTrue(inv_pdf.content.startswith(b"%PDF"))

        self.client.force_login(self.other_customer)
        self.assertEqual(self.client.get(doc_url).status_code, 404)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("studio_orders:document", args=[tax_order.pk])).status_code, 200)

    def test_refund_credit_note_foundation_and_legal_consent_flows(self):
        # Publish legal policies & enable credit notes
        self._enable_gst_settings(pricing_mode=TaxPricingMode.EXCLUSIVE, credit_note_enabled=True)
        for slug in ("privacy-policy", "terms-and-conditions"):
            CmsPage.objects.filter(slug=slug).update(status=CmsPageStatus.PUBLISHED)

        # Registration requires legal acceptance once legal pages are published
        self.client.logout()
        bad_reg = self.client.post(
            reverse("customer:register"),
            {
                "first_name": "Kiran",
                "last_name": "Desai",
                "email": "kiran-legal@example.com",
                "password1": self.PASSWORD,
                "password2": self.PASSWORD,
            },
        )
        self.assertEqual(bad_reg.status_code, 200)
        self.assertIn("accept_policies", bad_reg.context["form"].errors)

        ok_reg = self.client.post(
            reverse("customer:register"),
            {
                "first_name": "Kiran",
                "last_name": "Desai",
                "email": "kiran-legal@example.com",
                "password1": self.PASSWORD,
                "password2": self.PASSWORD,
                "accept_policies": "on",
            },
        )
        self.assertRedirects(ok_reg, reverse("customer:login"))
        kiran = User.objects.get(email="kiran-legal@example.com")
        self.assertEqual(
            PolicyAcceptance.objects.filter(user=kiran, source=ConsentSource.REGISTRATION).count(),
            2,
        )

        # Checkout requires legal acceptance when published legal pages exist
        cart = Cart.objects.create(user=self.customer)
        CartItem.objects.create(cart=cart, product=self.product_a, quantity=1)
        self.client.force_login(self.customer)
        chk = self.client.get(reverse("checkout:detail"))
        cod_tok = chk.context["cod_token"]
        blocked = self.client.post(
            reverse("checkout:place_cod"),
            {"cod_token": cod_tok, "payment_preview": "cod"},
            follow=True,
        )
        self.assertContains(blocked, "Please accept the published legal policies")

        self.client.post(
            reverse("checkout:place_cod"),
            {"cod_token": cod_tok, "payment_preview": "cod", "accept_policies": "on"},
        )
        order = Order.objects.filter(user=self.customer, tax_enabled=True).latest("pk")
        self.assertEqual(
            PolicyAcceptance.objects.filter(user=self.customer, order=order, source=ConsentSource.CHECKOUT).count(),
            2,
        )

        # Credit note created on verified refund for Cashfree-paid tax order
        Order.objects.filter(pk=order.pk).update(payment_method="cashfree", payment_status="paid")
        order.refresh_from_db()
        attempt = PaymentAttempt.objects.create(
            order=order,
            gateway="cashfree",
            status="paid",
            request_key="11111111-1111-1111-1111-111111111111",
            amount=order.total,
            currency="INR",
            provider_order_id="p3d_" + order.idempotency_key.hex,
        )
        OrderActivity.objects.create(order=order, actor=self.customer, action="cancel_request", before="none", after="requested")
        OrderActivity.objects.create(order=order, actor=self.admin, action="refund_start", before="requested", after="initiated")

        from uuid import NAMESPACE_URL, uuid5
        rf_id = "rf_" + uuid5(NAMESPACE_URL, "pocket3d-refund:" + str(order.idempotency_key)).hex
        with patch("django.conf.settings.DEBUG", True):
            state = apply_result(
                order.pk,
                self.admin,
                {
                    "order_id": attempt.provider_order_id,
                    "refund_id": rf_id,
                    "refund_currency": "INR",
                    "refund_amount": str(order.total),
                    "refund_status": "SUCCESS",
                },
            )
        self.assertEqual(state, "SUCCESS")
        cn = CreditNote.objects.get(order=order)
        self.assertEqual(cn.total, order.total)
        cn_res = self.client.get(reverse("orders:document", args=[order.pk]) + "?doc=credit_note")
        self.assertContains(cn_res, cn.credit_note_number)
        cn_pdf = self.client.get(reverse("orders:document", args=[order.pk]) + "?doc=credit_note&format=pdf")
        self.assertTrue(cn_pdf.content.startswith(b"%PDF"))


class InvoiceConcurrencyTests(TransactionTestCase):
    def test_concurrent_invoice_numbering_produces_unique_sequences(self):
        def allocate(_idx):
            connections.close_all()
            number, _fy, seq, _issued = next_document_number(
                doc_type="tax_invoice",
                prefix="INV",
            )
            return number, seq

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(allocate, range(6)))

        numbers = [r[0] for r in results]
        seqs = sorted(r[1] for r in results)
        self.assertEqual(len(set(numbers)), 6)
        self.assertEqual(seqs, [1, 2, 3, 4, 5, 6])


class Phase18BrandingAndLogoTests(TestCase):
    PASSWORD = "StrongPassword!12345"

    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            email="p18-cust@example.com",
            password=cls.PASSWORD,
            first_name="Diya",
            role="customer",
        )
        cls.admin = User.objects.create_superuser(
            email="p18-admin@example.com",
            password=cls.PASSWORD,
            first_name="Admin",
        )

    def _make_alpha_png_bytes(self, w=220, h=80):
        buf = BytesIO()
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        for x in range(10, w - 10):
            for y in range(10, h - 10):
                img.putpixel((x, y), (147, 51, 184, 240))
        img.save(buf, format="PNG")
        return buf.getvalue()

    def test_branding_settings_permissions_upload_fallback_and_no_duplicate_text(self):
        from tempfile import TemporaryDirectory
        from django.conf import settings as django_settings
        from django.test import override_settings

        url = reverse("dashboard:branding_settings")
        self.client.force_login(self.customer)
        self.assertIn(self.client.get(url).status_code, (302, 403))

        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 200)

        with TemporaryDirectory(ignore_cleanup_errors=True) as tmp, override_settings(MEDIA_ROOT=tmp, MEDIA_URL="/media/"):
            logo_file = SimpleUploadedFile("pocket3d-logo.png", self._make_alpha_png_bytes(), content_type="image/png")
            fav_file = SimpleUploadedFile("favicon.png", _make_png_bytes(), content_type="image/png")

            with self.captureOnCommitCallbacks(execute=True):
                res = self.client.post(
                    url,
                    {
                        "logo": logo_file,
                        "favicon": fav_file,
                        "logo_alt_text": "Pocket3D Official Logo",
                        "logo_desktop_height": 38,
                        "logo_mobile_height": 30,
                        "logo_footer_height": 40,
                        # show_brand_text_with_logo omitted -> False
                    },
                )
            self.assertRedirects(res, url)

            biz = get_business_settings()
            self.assertEqual(biz.logo_alt_text, "Pocket3D Official Logo")
            self.assertEqual(biz.logo_desktop_height, 38)
            self.assertFalse(biz.show_brand_text_with_logo)
            # Mobile & footer fall back gracefully to primary logo when omitted
            self.assertEqual(biz.effective_mobile_logo.name, biz.logo.name)
            self.assertEqual(biz.effective_footer_logo.name, biz.logo.name)

            # Storefront header, footer, favicon & auth pages render logo without duplicate wordmark text
            self.client.logout()
            home_html = self.client.get(reverse("storefront:home")).content.decode()
            self.assertIn('alt="Pocket3D Official Logo"', home_html)
            self.assertIn("brand-logo", home_html)
            self.assertIn("footer-brand-logo", home_html)
            self.assertIn('<link rel="icon"', home_html)
            self.assertNotIn("<span>Pocket<span>3D</span>", home_html)

            auth_html = self.client.get(reverse("customer:login")).content.decode()
            self.assertIn('alt="Pocket3D Official Logo"', auth_html)
            self.assertIn("footer-brand-logo", auth_html)

            # Toggle show_brand_text_with_logo=True and add dedicated mobile/footer logos
            self.client.force_login(self.admin)
            mob_svg = SimpleUploadedFile(
                "mobile.svg",
                b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40"><circle cx="20" cy="20" r="18" fill="#9333B8"/></svg>',
                content_type="image/svg+xml",
            )
            with self.captureOnCommitCallbacks(execute=True):
                res2 = self.client.post(
                    url,
                    {
                        "mobile_logo": mob_svg,
                        "logo_alt_text": "Pocket3D Official Logo",
                        "logo_desktop_height": 38,
                        "logo_mobile_height": 30,
                        "logo_footer_height": 40,
                        "show_brand_text_with_logo": "on",
                    },
                )
            self.assertRedirects(res2, url)
            home_html2 = self.client.get(reverse("storefront:home")).content.decode()
            self.assertIn("brand-logo-mobile", home_html2)
            self.assertIn("<span>Pocket<span>3D</span>", home_html2)

            # Clear logo cleanly and verify text fallback restores
            with self.captureOnCommitCallbacks(execute=True):
                res3 = self.client.post(
                    url,
                    {
                        "logo-clear": "on",
                        "mobile_logo-clear": "on",
                        "logo_desktop_height": 34,
                        "logo_mobile_height": 28,
                        "logo_footer_height": 36,
                    },
                )
            self.assertRedirects(res3, url)
            home_html3 = self.client.get(reverse("storefront:home")).content.decode()
            self.assertNotIn("brand-logo-desktop", home_html3)
            self.assertIn("<span>Pocket<span>3D</span>", home_html3)

            # Verify public upload permission setting preserved cleanly
            self.assertEqual(getattr(django_settings, "FILE_UPLOAD_PERMISSIONS", None), 0o644)
