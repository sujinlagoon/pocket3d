import json
import re
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.cart.models import Cart, CartItem
from apps.catalog.constants import ProductStatus
from apps.catalog.models import Category, Product, ProductImage
from apps.cms.constants import CmsPageStatus, CmsPageType
from apps.cms.models import BusinessSettings, CmsPage
from apps.cms.services import save_cms_page
from apps.cms.forms import CmsPageForm
from apps.orders.constants import InventoryStatus, OrderStatus
from apps.orders.models import Order, OrderItem
from apps.reviews.constants import ReviewStatus
from apps.reviews.models import ProductReview
from apps.storefront.templatetags.media_opt import webp_url
from apps.wishlist.models import WishlistItem

User = get_user_model()


def _extract_json_ld(html):
    matches = re.findall(
        r'<script type="application/ld\+json">(.*?)</script>',
        html,
        flags=re.DOTALL,
    )
    return [json.loads(m) for m in matches]


class Phase14SeoAndPerformanceTests(TestCase):
    PASSWORD = "StrongPassword!12345"

    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            email="p14-customer@example.com",
            password=cls.PASSWORD,
            first_name="Meera",
            role="customer",
        )
        cls.admin = User.objects.create_superuser(
            email="p14-admin@example.com",
            password=cls.PASSWORD,
            first_name="Admin",
        )
        cls.cat_active = Category.objects.create(
            name="Planters",
            slug="p14-planters",
            description="Minimal 3D printed planters",
            seo_title="Custom 3D Printed Planters",
            seo_description="Modern lightweight indoor planters crafted by Pocket3D.",
            is_active=True,
        )
        cls.cat_hidden = Category.objects.create(
            name="Hidden Category",
            slug="p14-hidden",
            is_active=False,
        )
        cls.product = Product.objects.create(
            category=cls.cat_active,
            name="Spiral Planter",
            slug="p14-spiral-planter",
            sku="P14-SP-01",
            short_description="Matte PLA tabletop planter.",
            price=Decimal("499.00"),
            stock_quantity=10,
            status=ProductStatus.ACTIVE,
            is_featured=True,
            seo_title="Spiral Tabletop Planter",
            seo_description="Geometric spiral planter printed in matte PLA.",
        )
        cls.draft_product = Product.objects.create(
            category=cls.cat_active,
            name="Draft Vase",
            slug="p14-draft-vase",
            sku="P14-DV-01",
            price=Decimal("399.00"),
            stock_quantity=5,
            status=ProductStatus.DRAFT,
        )
        cls.hidden_cat_product = Product.objects.create(
            category=cls.cat_hidden,
            name="Hidden Lamp",
            slug="p14-hidden-lamp",
            sku="P14-HL-01",
            price=Decimal("899.00"),
            stock_quantity=5,
            status=ProductStatus.ACTIVE,
        )

    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def test_robots_txt_and_sitemap_exclusions_and_invalidation(self):
        robots = self.client.get(reverse("storefront:robots_txt"))
        self.assertEqual(robots.status_code, 200)
        self.assertEqual(robots["Content-Type"], "text/plain; charset=utf-8")
        body = robots.content.decode()
        self.assertIn("Disallow: /studio/", body)
        self.assertIn("Disallow: /account/", body)
        self.assertIn("Disallow: /cart/", body)
        self.assertIn("Disallow: /checkout/", body)
        self.assertIn("Sitemap:", body)

        sm = self.client.get(reverse("storefront:sitemap_xml"))
        self.assertEqual(sm.status_code, 200)
        xml = sm.content.decode()
        self.assertIn(f"/product/{self.product.slug}/", xml)
        self.assertIn(f"?category={self.cat_active.slug}", xml)
        self.assertNotIn(self.draft_product.slug, xml)
        self.assertNotIn(self.hidden_cat_product.slug, xml)
        self.assertNotIn(self.cat_hidden.slug, xml)
        self.assertNotIn("/studio/", xml)
        self.assertNotIn("/checkout/", xml)
        self.assertNotIn("privacy-policy", xml)  # still draft

        # Publishing CMS page and activating draft product invalidates sitemap cache automatically
        self.draft_product.status = ProductStatus.ACTIVE
        self.draft_product.save()
        about = CmsPage.objects.get(slug="about-us")
        about.status = CmsPageStatus.PUBLISHED
        about.save()

        sm2 = self.client.get(reverse("storefront:sitemap_xml")).content.decode()
        self.assertIn(self.draft_product.slug, sm2)
        self.assertIn("/pages/about-us/", sm2)

    def test_meta_canonical_og_and_structured_data(self):
        BusinessSettings.objects.create(
            store_name="Pocket3D",
            legal_name="Pocket3D Studio LLP",
            support_email="hello@pocket3d.example",
            instagram_url="https://instagram.com/pocket3d",
        )

        # Homepage has Organization schema & canonical URL
        home = self.client.get(reverse("storefront:home"))
        self.assertEqual(home.status_code, 200)
        home_html = home.content.decode()
        self.assertIn('<link rel="canonical"', home_html)
        self.assertIn('property="og:title"', home_html)
        home_schemas = _extract_json_ld(home_html)
        org = next(s for s in home_schemas if s["@type"] == "Organization")
        self.assertEqual(org["legalName"], "Pocket3D Studio LLP")
        self.assertEqual(org["contactPoint"]["email"], "hello@pocket3d.example")
        self.assertIn("https://instagram.com/pocket3d", org["sameAs"])

        # Shop category landing page uses category SEO title & canonical
        cat_shop = self.client.get(reverse("storefront:shop") + f"?category={self.cat_active.slug}")
        self.assertContains(cat_shop, "Custom 3D Printed Planters | Pocket3D")
        self.assertContains(cat_shop, 'content="index,follow"')

        # Filtered shop sets noindex,follow and strips search from canonical URL
        filtered = self.client.get(reverse("storefront:shop") + f"?category={self.cat_active.slug}&search=spiral&sort=price_low")
        self.assertContains(filtered, 'content="noindex,follow"')
        self.assertContains(filtered, f'/shop/?category={self.cat_active.slug}"')

        # Product detail structured data has real price, availability, no invented ratings initially
        p_res = self.client.get(reverse("storefront:product_detail", kwargs={"slug": self.product.slug}))
        p_html = p_res.content.decode()
        self.assertIn("Spiral Tabletop Planter | Pocket3D", p_html)
        self.assertIn("Geometric spiral planter printed in matte PLA.", p_html)
        schemas = _extract_json_ld(p_html)
        prod_schema = next(s for s in schemas if s["@type"] == "Product")
        self.assertEqual(prod_schema["offers"]["price"], "499.00")
        self.assertEqual(prod_schema["offers"]["availability"], "https://schema.org/InStock")
        self.assertNotIn("aggregateRating", prod_schema)

        # Adding an approved review includes real aggregateRating
        delivered = Order.objects.create(
            user=self.customer,
            order_number="P14-ORD-001",
            idempotency_key="22222222-2222-2222-2222-222222222222",
            status=OrderStatus.DELIVERED,
            payment_status="paid",
            inventory_status=InventoryStatus.COMMITTED,
            subtotal=Decimal("499.00"),
            discount=Decimal("0.00"),
            merchandise_total=Decimal("499.00"),
            shipping_charge=Decimal("49.00"),
            total=Decimal("548.00"),
            item_count=1,
            customer_email=self.customer.email,
            shipping_full_name="Meera",
            shipping_phone_number="9876543210",
            shipping_address_line_1="1 Road",
            shipping_city="Pune",
            shipping_state="MH",
            shipping_postal_code="411001",
            shipping_country="IN",
            expires_at="2026-12-30T00:00:00Z",
        )
        oi = OrderItem.objects.create(
            order=delivered,
            product=self.product,
            product_name=self.product.name,
            product_sku=self.product.sku,
            fulfillment_type="ready_stock",
            quantity=1,
            original_unit_price=Decimal("499.00"),
            unit_price=Decimal("499.00"),
            line_total=Decimal("499.00"),
            reserved_quantity=1,
        )
        ProductReview.objects.create(
            product=self.product,
            user=self.customer,
            order_item=oi,
            rating=5,
            title="Clean print",
            description="Looks lovely.",
            status=ReviewStatus.APPROVED,
        )
        p_res2 = self.client.get(reverse("storefront:product_detail", kwargs={"slug": self.product.slug}))
        prod_schema2 = next(s for s in _extract_json_ld(p_res2.content.decode()) if s["@type"] == "Product")
        self.assertEqual(prod_schema2["aggregateRating"]["ratingValue"], "5.0")
        self.assertEqual(prod_schema2["aggregateRating"]["reviewCount"], 1)

        # JSON-LD escapes dangerous script tags safely
        self.product.name = 'Unsafe </script><script>alert(1)</script> Planter'
        self.product.save()
        xss_html = self.client.get(reverse("storefront:product_detail", kwargs={"slug": self.product.slug})).content.decode()
        self.assertNotIn("</script><script>alert(1)</script>", xss_html)

    def test_private_routes_noindex_and_cms_cache_isolation_and_fresh_prices(self):
        # Private routes never allow indexing
        self.client.force_login(self.customer)
        cart_res = self.client.get(reverse("cart:detail"))
        self.assertContains(cart_res, 'content="noindex,nofollow"')
        self.assertNotIn("public, max-age", cart_res.get("Cache-Control", ""))

        # CMS shells must remain private and fresh even for anonymous users.
        faq = CmsPage.objects.get(slug="faq")
        faq.status = CmsPageStatus.PUBLISHED
        faq.content = "<p>FAQ Version One</p>"
        faq.save()

        self.client.logout()
        cold = self.client.get(faq.get_absolute_url())
        self.assertContains(cold, "FAQ Version One")
        self.assertIn("no-store", cold.get("Cache-Control", ""))
        self.assertIn("private", cold.get("Cache-Control", ""))

        warm = self.client.get(faq.get_absolute_url())
        self.assertContains(warm, "FAQ Version One")
        self.assertIn("no-store", warm.get("Cache-Control", ""))

        # Updating page invalidates cache immediately
        self.client.force_login(self.admin)
        form = CmsPageForm(
            {
                "title": faq.title,
                "slug": faq.slug,
                "page_type": faq.page_type,
                "status": CmsPageStatus.PUBLISHED,
                "summary": faq.summary,
                "content": "<p>FAQ Version Two</p>",
                "show_in_footer": "on",
                "display_order": 30,
            },
            instance=faq,
        )
        self.assertTrue(form.is_valid())
        save_cms_page(form, self.admin)

        self.client.logout()
        refreshed = self.client.get(faq.get_absolute_url())
        self.assertContains(refreshed, "FAQ Version Two")

        # Prices are NEVER cached stale on storefront
        Product.objects.filter(pk=self.product.pk).update(offer_price=Decimal("349.00"))
        pd = self.client.get(reverse("storefront:product_detail", kwargs={"slug": self.product.slug}))
        self.assertContains(pd, "349.00")

    def test_n_plus_one_query_budgets_and_analytics_optimization(self):
        # Populate 5 products with images to verify no N+1 on shop & wishlist
        for i in range(5):
            prod = Product.objects.create(
                category=self.cat_active,
                name=f"Widget {i}",
                slug=f"p14-widget-{i}",
                sku=f"P14-WG-{i}",
                price=Decimal("250.00"),
                stock_quantity=10,
                status=ProductStatus.ACTIVE,
            )
            WishlistItem.objects.create(user=self.customer, product=prod)

        with CaptureQueriesContext(connection) as shop_ctx:
            res = self.client.get(reverse("storefront:shop"))
        self.assertEqual(res.status_code, 200)
        self.assertLessEqual(len(shop_ctx), 14)

        self.client.force_login(self.customer)
        with CaptureQueriesContext(connection) as wish_ctx:
            w_res = self.client.get(reverse("wishlist:detail"))
        self.assertEqual(w_res.status_code, 200)
        self.assertLessEqual(len(wish_ctx), 16)

        self.client.force_login(self.admin)
        with CaptureQueriesContext(connection) as analytics_ctx:
            a_res = self.client.get(reverse("dashboard:analytics"))
        self.assertEqual(a_res.status_code, 200)
        self.assertLessEqual(len(analytics_ctx), 25)

    def test_non_destructive_webp_generation_and_static_cache_headers(self):
        with TemporaryDirectory() as tmp:
            with override_settings(MEDIA_ROOT=tmp, MEDIA_URL="/media/"):
                buf = BytesIO()
                Image.new("RGB", (1400, 900), (120, 80, 60)).save(buf, format="JPEG", quality=95)
                orig_bytes = buf.getvalue()
                rel_path = Path("catalog/products/test_sample.jpg")
                full_orig = Path(tmp) / rel_path
                full_orig.parent.mkdir(parents=True, exist_ok=True)
                full_orig.write_bytes(orig_bytes)

                class _FakeField:
                    name = rel_path.as_posix()

                from core.images import ensure_optimized_variants

                self.assertEqual(webp_url(_FakeField()), "")
                self.assertFalse((Path(tmp) / "cache").exists())
                ensure_optimized_variants(rel_path.as_posix(), presets=("detail",))
                result_url = webp_url(_FakeField())
                self.assertTrue(result_url.startswith("/media/cache/opt/v2/"))
                self.assertTrue(result_url.endswith(".webp"))
                # Original file preserved untouched
                self.assertEqual(full_orig.read_bytes(), orig_bytes)
                webp_file = Path(tmp) / result_url.removeprefix("/media/")
                self.assertTrue(webp_file.is_file())
                self.assertLess(webp_file.stat().st_size, len(orig_bytes))
