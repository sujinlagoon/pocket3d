from decimal import Decimal
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.cart.models import Cart, CartItem
from apps.catalog.constants import ProductStatus
from apps.catalog.models import Category, Product, ProductImage, ProductVariant
from apps.cms.constants import CmsPageStatus, CmsPageType
from apps.cms.models import CmsPage

User = get_user_model()


def _make_png(name="img.png", color=(255, 107, 53)):
    buf = BytesIO()
    Image.new("RGB", (80, 80), color=color).save(buf, format="PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


class Phase17DesignV2Tests(TestCase):
    PASSWORD = "StrongPassword!12345"

    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            email="p17-customer@example.com",
            password=cls.PASSWORD,
            first_name="Aarav",
            role="customer",
        )
        cls.admin = User.objects.create_superuser(
            email="p17-admin@example.com",
            password=cls.PASSWORD,
            first_name="StudioAdmin",
        )
        cls.category = Category.objects.create(
            name="Geometric Decor",
            slug="geometric-decor",
            is_active=True,
        )
        cls.product_single = Product.objects.create(
            category=cls.category,
            name="Spiral Planter",
            slug="spiral-planter",
            sku="P17-SPIRAL-001",
            short_description="3D printed ribbed planter",
            description="Crafted layer by layer.",
            price=Decimal("499.00"),
            stock_quantity=10,
            status=ProductStatus.ACTIVE,
            is_featured=True,
        )
        cls.product_multi = Product.objects.create(
            category=cls.category,
            name="Hex Desk Lamp",
            slug="hex-desk-lamp",
            sku="P17-HEX-002",
            short_description="Ambient lattice desk light",
            price=Decimal("1299.00"),
            offer_price=Decimal("999.00"),
            stock_quantity=5,
            status=ProductStatus.ACTIVE,
        )
        cls.variant = ProductVariant.objects.create(
            product=cls.product_multi,
            sku="HEX-TER-M",
            color="Terracotta",
            color_hex="#FF6B35",
            size="Medium",
            material="pla",
            price_override=Decimal("1099.00"),
            stock_quantity=4,
            is_active=True,
        )
        cls.cms_page = CmsPage.objects.create(
            title="Frequently Asked Questions",
            slug="faq-design",
            page_type=CmsPageType.FAQ,
            status=CmsPageStatus.PUBLISHED,
            content="<details><summary>How is it printed?</summary><p>Layer by layer.</p></details>",
        )

    def test_base_shell_search_drawer_and_single_main_landmark(self):
        response = self.client.get(reverse("storefront:home"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertEqual(html.count('<main id="main-content">'), 1)
        self.assertIn('id="p3d-search-overlay"', html)
        self.assertIn('id="cart-drawer"', html)
        self.assertIn('class="p3d-bottom-nav"', html)
        self.assertIn('class="hero-cta-row"', html)
        self.assertIn('class="p3d-category-grid"', html)
        self.assertIn('class="p3d-category-label"', html)
        self.assertNotIn("fonts.googleapis.com", html)

    def test_shop_breadcrumbs_mobile_drawer_and_active_filter_chips(self):
        response = self.client.get(
            reverse("storefront:shop"),
            {"category": self.category.slug, "search": "Planter"},
        )
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('class="breadcrumb shop-breadcrumb"', html)
        self.assertIn('id="shop-filter-open"', html)
        self.assertIn('id="shop-filter-sidebar"', html)
        self.assertIn("Category: Geometric Decor", html)
        self.assertIn('class="filter-chip-clear"', html)

    def test_product_card_alternate_image_only_when_second_image_exists(self):
        with TemporaryDirectory() as tmpdir:
            with override_settings(MEDIA_ROOT=tmpdir):
                ProductImage.objects.create(
                    product=self.product_single,
                    image=_make_png("p1.png"),
                    sort_order=0,
                )
                ProductImage.objects.create(
                    product=self.product_multi,
                    image=_make_png("m1.png"),
                    sort_order=0,
                )
                ProductImage.objects.create(
                    product=self.product_multi,
                    image=_make_png("m2.png", color=(23, 23, 23)),
                    sort_order=1,
                )
                resp_single = self.client.get(
                    reverse("storefront:shop"),
                    {"search": "Spiral"},
                )
                resp_multi = self.client.get(
                    reverse("storefront:shop"),
                    {"search": "Hex Desk Lamp"},
                )
                self.assertNotIn("product-card-img-alt", resp_single.content.decode())
                self.assertIn("product-card-img-alt", resp_multi.content.decode())

    def test_product_detail_lightbox_variants_and_sticky_bar(self):
        response = self.client.get(
            reverse("storefront:product_detail", kwargs={"slug": self.product_multi.slug})
        )
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('id="product-gallery-stage"', html)
        self.assertIn('id="p3d-lightbox"', html)
        self.assertIn('id="variant-visual-picker"', html)
        self.assertIn('id="variant-select"', html)
        self.assertIn('id="product-variants-data"', html)
        self.assertIn('id="p3d-sticky-bar"', html)
        self.assertIn("Craft &amp; care", html)

    def test_cart_page_fixes_duplicate_main_landmark(self):
        self.client.force_login(self.customer)
        self.client.post(
            reverse("cart:add"),
            {"product_id": self.product_single.pk, "quantity": 1},
        )

        response = self.client.get(reverse("cart:detail"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertEqual(html.count('id="main-content"'), 1)
        self.assertIn('id="cart-content"', html)

    def test_account_dashboard_uniform_cards_and_cms_layout(self):
        self.client.force_login(self.customer)
        dash_resp = self.client.get(reverse("customer:dashboard"))
        self.assertEqual(dash_resp.status_code, 200)
        dash_html = dash_resp.content.decode()
        self.assertIn("<h2>My Wishlist</h2>", dash_html)
        self.assertIn("<h2>My Addresses</h2>", dash_html)
        self.assertNotIn("<h3>My Wishlist</h3>", dash_html)

        cms_resp = self.client.get(
            reverse("storefront:cms_page", kwargs={"slug": self.cms_page.slug})
        )
        self.assertEqual(cms_resp.status_code, 200)
        cms_html = cms_resp.content.decode()
        self.assertIn('class="cms-banner"', cms_html)
        self.assertIn('class="cms-article-card"', cms_html)

    def test_studio_dashboard_saas_shell_and_customer_blocked(self):
        self.client.force_login(self.customer)
        blocked = self.client.get(reverse("dashboard:overview"))
        self.assertIn(blocked.status_code, (302, 403))

        self.client.force_login(self.admin)
        ok = self.client.get(reverse("dashboard:overview"))
        self.assertEqual(ok.status_code, 200)
        html = ok.content.decode()
        self.assertIn('id="studio-sidebar"', html)
        self.assertIn('id="sidebar-collapse"', html)
        self.assertIn('id="sidebar-toggle"', html)

    def test_static_css_includes_reduced_motion_and_design_tokens(self):
        base_dir = Path(settings.BASE_DIR)
        css_files = [
            base_dir / "static/storefront/css/base.css",
            base_dir / "static/storefront/css/components.css",
            base_dir / "static/storefront/css/pages.css",
            base_dir / "static/storefront/css/wishlist.css",
            base_dir / "static/storefront/css/checkout.css",
            base_dir / "static/storefront/css/accounts.css",
            base_dir / "static/dashboard/css/layout.css",
            base_dir / "static/dashboard/css/components/sidebar.css",
        ]
        for path in css_files:
            content = path.read_text(encoding="utf-8")
            self.assertIn("prefers-reduced-motion", content, msg=f"Missing reduced-motion in {path}")
        base_css = (base_dir / "static/storefront/css/base.css").read_text(encoding="utf-8").lower()
        self.assertIn("#ffffff", base_css)
        self.assertIn("#9333b8", base_css)
        self.assertIn("#76219c", base_css)
        self.assertIn("#24152e", base_css)
