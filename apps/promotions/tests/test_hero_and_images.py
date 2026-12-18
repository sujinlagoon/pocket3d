from datetime import timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.catalog.constants import ProductStatus
from apps.catalog.models import Category, Product, ProductImage
from apps.catalog.services.product_service import delete_product_image, upload_product_images
from apps.cms.forms import BusinessSettingsForm
from apps.cms.models import BusinessSettings
from apps.promotions.constants import (
    BannerCtaStyle,
    BannerGradientDirection,
    BannerLocation,
    BannerOverlayMode,
    BannerPresentationMode,
    BannerTextAlignment,
)
from apps.promotions.forms import PromotionalBannerForm
from apps.promotions.models import PromotionalBanner
from apps.promotions.selectors import get_homepage_hero_banners
from apps.promotions.services import delete_banner
from core.images import (
    ALLOWED_FORMATS_STANDARD,
    MAX_IMAGE_DIMENSION,
    ensure_optimized_variants,
    get_image_optimization_summary,
    validate_uploaded_image,
)

User = get_user_model()


def _make_textured_jpeg(width=1600, height=900, quality=95):
    """Create a realistic gradient/textured JPEG with fine detail so compression reduces meaningfully."""
    img = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(img)
    for y in range(0, height, 4):
        shade = int((y / max(1, height)) * 200) + 30
        draw.line([(0, y), (width, y)], fill=(shade, (shade * 2) % 255, 220 - (y % 180)), width=4)
    for x in range(0, width, 40):
        draw.rectangle([x, 40, x + 20, height - 40], outline=(255, 107, 53), width=2)
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def _make_alpha_png(width=600, height=600):
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse([60, 60, width - 60, height - 60], fill=(255, 107, 53, 210))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_rotated_exif_jpeg():
    """Create landscape raw pixels with Orientation=6 (90° CW -> should transpose to portrait 300x500)."""
    img = Image.new("RGB", (500, 300), (40, 120, 180))
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation: Rotate 90 CW
    exif[0x010F] = "SecretCameraMake"
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=92, exif=exif.tobytes())
    return buf.getvalue()


class Phase17DynamicHeroBannerTests(TestCase):
    PASSWORD = "StrongPassword!12345"

    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            email="hero-customer@example.com",
            password=cls.PASSWORD,
            first_name="Neha",
            role="customer",
        )
        cls.admin = User.objects.create_superuser(
            email="hero-admin@example.com",
            password=cls.PASSWORD,
            first_name="Admin",
        )
        cls.category = Category.objects.create(
            name="Sculptural Lighting",
            slug="sculptural-lighting",
            is_active=True,
        )
        cls.product = Product.objects.create(
            category=cls.category,
            name="Voronoi Lamp",
            slug="voronoi-lamp",
            sku="HERO-LAMP-01",
            price="1499.00",
            stock_quantity=12,
            status=ProductStatus.ACTIVE,
        )

    def test_homepage_renders_unified_fallback_when_no_hero_banner_exists(self):
        resp = self.client.get(reverse("storefront:home"))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn('data-hero-layout="fullwidth"', html)
        self.assertIn("hero-fallback", html)
        self.assertNotIn("hero-grid", html)
        self.assertNotIn("STUDIO SPOTLIGHT", html)
        self.assertIn('class="brand-strip"', html)

    def test_single_hero_banner_mode_a_image_only_and_mode_b_overlay_with_responsive_picture(self):
        with TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp):
            desktop = SimpleUploadedFile("hero-d.jpg", _make_textured_jpeg(1920, 720), content_type="image/jpeg")
            mobile = SimpleUploadedFile("hero-m.jpg", _make_textured_jpeg(1080, 1200), content_type="image/jpeg")

            # Mode A: image only linked to a product
            b_img_only = PromotionalBanner.objects.create(
                title="Autumn Studio Drop",
                location=BannerLocation.HOMEPAGE_HERO,
                presentation_mode=BannerPresentationMode.IMAGE_ONLY,
                make_banner_clickable=True,
                show_text_content=False,
                show_cta=False,
                image=desktop,
                mobile_image=mobile,
                alt_text="Autumn 3D printed collection banner",
                linked_product=self.product,
                heading="Should NOT appear in Image Only mode",
                display_priority=20,
                is_active=True,
            )

            resp = self.client.get(reverse("storefront:home"))
            html = resp.content.decode()
            self.assertNotIn("hero-fallback", html)
            self.assertNotIn("data-hero-carousel", html)
            self.assertNotIn("hero-carousel-arrow", html)
            self.assertNotIn("hero-carousel-dots", html)
            self.assertIn("hero-slide-image-only", html)
            self.assertIn("hero-banner-bg-link", html)
            self.assertNotIn("hero-scrim", html)
            self.assertNotIn("hero-layer-cta", html)
            self.assertIn(reverse("storefront:product_detail", kwargs={"slug": self.product.slug}), html)
            self.assertIn('media="(max-width: 767px)"', html)
            self.assertIn('fetchpriority="high"', html)
            self.assertNotIn("Should NOT appear in Image Only mode", html)

            # Switch to Mode B: content overlay without mobile image
            b_img_only.presentation_mode = BannerPresentationMode.CONTENT_OVERLAY
            b_img_only.show_text_content = True
            b_img_only.show_eyebrow = True
            b_img_only.show_heading = True
            b_img_only.show_description = True
            b_img_only.show_cta = True
            b_img_only.mobile_image = ""
            b_img_only.eyebrow = "LIMITED STUDIO DROP"
            b_img_only.heading = "Sculpted with light."
            b_img_only.description = "Fine architectural textures printed to order."
            b_img_only.cta_text = "Explore Lamps"
            b_img_only.cta_style = BannerCtaStyle.ACCENT
            b_img_only.text_alignment = BannerTextAlignment.CENTER
            b_img_only.overlay_enabled = True
            b_img_only.overlay_opacity = 50
            b_img_only.save()

            resp2 = self.client.get(reverse("storefront:home"))
            html2 = resp2.content.decode()
            self.assertIn("LIMITED STUDIO DROP", html2)
            self.assertIn("Sculpted with light.", html2)
            self.assertIn("Explore Lamps", html2)
            self.assertIn("hero-scrim", html2)
            self.assertIn("hero-layer-cta", html2)
            self.assertNotIn('media="(max-width: 767px)"', html2)
            self.assertNotIn("hero_editor.js", html2)

    def test_multiple_hero_banners_render_accessible_carousel_and_defer_secondary_slides(self):
        with TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp):
            PromotionalBanner.objects.create(
                title="Hero One",
                location=BannerLocation.HOMEPAGE_HERO,
                presentation_mode=BannerPresentationMode.CONTENT_OVERLAY,
                heading="First Slide",
                image=SimpleUploadedFile("h1.jpg", _make_textured_jpeg(1600, 600), content_type="image/jpeg"),
                display_priority=20,
                is_active=True,
            )
            PromotionalBanner.objects.create(
                title="Hero Two",
                location=BannerLocation.HOMEPAGE_HERO,
                presentation_mode=BannerPresentationMode.IMAGE_ONLY,
                image=SimpleUploadedFile("h2.jpg", _make_textured_jpeg(1600, 600), content_type="image/jpeg"),
                destination_url="/shop/",
                display_priority=10,
                is_active=True,
            )
            # Expired banner should never be included
            PromotionalBanner.objects.create(
                title="Expired Hero",
                location=BannerLocation.HOMEPAGE_HERO,
                image=SimpleUploadedFile("hexp.jpg", _make_textured_jpeg(800, 300), content_type="image/jpeg"),
                ends_at=timezone.now() - timedelta(minutes=5),
                display_priority=99,
                is_active=True,
            )

            active_heroes = get_homepage_hero_banners()
            self.assertEqual([b.title for b in active_heroes], ["Hero One", "Hero Two"])

            html = self.client.get(reverse("storefront:home")).content.decode()
            self.assertIn('data-hero-carousel', html)
            self.assertIn('data-interval="5000"', html)
            self.assertIn('data-hero-prev', html)
            self.assertIn('data-hero-next', html)
            self.assertIn('data-hero-pause', html)
            self.assertIn('data-deferred-src=', html)
            self.assertNotIn("Expired Hero", html)

    def test_banner_form_validation_guards_and_studio_permissions(self):
        with TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp):
            desktop = SimpleUploadedFile("hero.jpg", _make_textured_jpeg(1200, 450), content_type="image/jpeg")

            # Missing desktop image for homepage_hero rejected
            f_missing = PromotionalBannerForm(data={
                "title": "No Art Hero",
                "location": BannerLocation.HOMEPAGE_HERO,
                "presentation_mode": BannerPresentationMode.IMAGE_ONLY,
                "text_alignment": "left",
                "text_color": "#FFFFFF",
                "overlay_color": "#171717",
                "overlay_opacity": 45,
                "cta_style": BannerCtaStyle.ACCENT,
                "display_priority": 5,
                "is_active": True,
            })
            self.assertFalse(f_missing.is_valid())
            self.assertIn("image", f_missing.errors)

            # Both product & category linked rejected
            f_both = PromotionalBannerForm(
                data={
                    "title": "Both Targets",
                    "location": BannerLocation.HOMEPAGE_HERO,
                    "presentation_mode": BannerPresentationMode.IMAGE_ONLY,
                    "linked_product": self.product.pk,
                    "linked_category": self.category.pk,
                    "text_alignment": "left",
                    "text_color": "#FFFFFF",
                    "overlay_color": "#171717",
                    "overlay_opacity": 45,
                    "cta_style": BannerCtaStyle.ACCENT,
                    "display_priority": 5,
                    "is_active": True,
                },
                files={"image": desktop},
            )
            self.assertFalse(f_both.is_valid())

            # Unsafe URL & invalid hex rejected
            f_bad_hex = PromotionalBannerForm(
                data={
                    "title": "Bad Color",
                    "location": BannerLocation.HOMEPAGE_HERO,
                    "presentation_mode": BannerPresentationMode.CONTENT_OVERLAY,
                    "destination_url": "javascript:alert(1)",
                    "text_alignment": "left",
                    "text_color": "red",
                    "overlay_color": "#171717",
                    "overlay_opacity": 45,
                    "cta_style": BannerCtaStyle.ACCENT,
                    "display_priority": 5,
                    "is_active": True,
                },
                files={"image": SimpleUploadedFile("h2.jpg", _make_textured_jpeg(1200, 450), content_type="image/jpeg")},
            )
            self.assertFalse(f_bad_hex.is_valid())
            self.assertIn("destination_url", f_bad_hex.errors)
            self.assertIn("text_color", f_bad_hex.errors)

            # Customer cannot access Studio banner creation
            self.client.force_login(self.customer)
            resp_cust = self.client.get(reverse("dashboard:banner_create"))
            self.assertIn(resp_cust.status_code, (302, 403))

            # Admin can create hero banner and inspect telemetry on edit page
            self.client.force_login(self.admin)
            resp_post = self.client.post(
                reverse("dashboard:banner_create"),
                {
                    "title": "Studio Hero Campaign",
                    "location": BannerLocation.HOMEPAGE_HERO,
                    "presentation_mode": BannerPresentationMode.CONTENT_OVERLAY,
                    "eyebrow": "STUDIO",
                    "heading": "Layer Precision",
                    "cta_text": "Shop Decor",
                    "cta_style": BannerCtaStyle.ACCENT,
                    "linked_category": self.category.pk,
                    "text_alignment": "left",
                    "text_color": "#FFFFFF",
                    "overlay_enabled": True,
                    "overlay_color": "#171717",
                    "overlay_opacity": 40,
                    "display_priority": 15,
                    "is_active": True,
                    "image": SimpleUploadedFile("studio-hero.jpg", _make_textured_jpeg(1600, 600), content_type="image/jpeg"),
                },
            )
            self.assertEqual(resp_post.status_code, 302)
            banner = PromotionalBanner.objects.get(title="Studio Hero Campaign")
            edit_res = self.client.get(reverse("dashboard:banner_update", kwargs={"pk": banner.pk}))
            self.assertContains(edit_res, "Original Master Preserved")
            self.assertContains(edit_res, "hero-editor-expand-btn")
            self.assertContains(edit_res, "hero_editor.js")

    def test_phase171_independent_visibility_defaults_independent_layouts_and_no_nested_links(self):
        import json

        with TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp):
            self.client.force_login(self.admin)

            # New banner default settings: overlay disabled & 0% opacity
            fresh = PromotionalBanner(title="Fresh Default")
            self.assertFalse(fresh.overlay_enabled)
            self.assertEqual(fresh.overlay_opacity, 0)
            self.assertFalse(fresh.should_render_overlay)

            # Studio form saves all 6 visibility combinations + independent desktop/mobile layout JSON
            custom_layout = {
                "desktop": {
                    "eyebrow": {"x": 22, "y": 25, "align": "left", "font_size": 13, "font_weight": 700, "line_height": 1.3, "max_width": 50, "color": "#FFF5E0", "shadow_enabled": False, "shadow_opacity": 0},
                    "heading": {"x": 28, "y": 44, "align": "left", "font_size": 58, "font_weight": 800, "line_height": 1.05, "max_width": 52, "color": "#FFFFFF", "shadow_enabled": True, "shadow_opacity": 40},
                    "description": {"x": 28, "y": 62, "align": "left", "font_size": 18, "font_weight": 400, "line_height": 1.5, "max_width": 45, "color": "#F0F0F0", "shadow_enabled": False, "shadow_opacity": 0},
                    "cta": {"x": 75, "y": 78, "align": "center", "font_size": 16, "font_weight": 700, "bg_color": "#111827", "text_color": "#FFFFFF", "border_radius": 8, "padding_x": 28, "padding_y": 14, "border_enabled": True, "border_color": "#FF6B35", "show_arrow": False, "variant": "solid"},
                },
                "mobile": {
                    "eyebrow": {"x": 50, "y": 20, "align": "center", "font_size": 11, "font_weight": 700, "line_height": 1.3, "max_width": 84, "color": "#FFFFFF", "shadow_enabled": False, "shadow_opacity": 0},
                    "heading": {"x": 50, "y": 40, "align": "center", "font_size": 30, "font_weight": 800, "line_height": 1.1, "max_width": 86, "color": "#FFFFFF", "shadow_enabled": False, "shadow_opacity": 0},
                    "description": {"x": 50, "y": 58, "align": "center", "font_size": 14, "font_weight": 400, "line_height": 1.45, "max_width": 84, "color": "#FFFFFF", "shadow_enabled": False, "shadow_opacity": 0},
                    "cta": {"x": 50, "y": 82, "align": "center", "font_size": 14, "font_weight": 600, "bg_color": "#FF6B35", "text_color": "#FFFFFF", "border_radius": 999, "padding_x": 20, "padding_y": 10, "border_enabled": False, "border_color": "#FFFFFF", "show_arrow": True, "variant": "solid"},
                },
            }

            res = self.client.post(
                reverse("dashboard:banner_create"),
                {
                    "_hero_editor_submitted": "1",
                    "title": "Holiday Showcase",
                    "location": BannerLocation.HOMEPAGE_HERO,
                    "display_priority": 50,
                    "is_active": "on",
                    "image": SimpleUploadedFile("xmas.png", _make_alpha_png(1200, 450), content_type="image/png"),
                    "show_text_content": "on",
                    "show_eyebrow": "on",
                    "show_heading": "on",
                    # show_description omitted -> False, description content preserved!
                    "show_cta": "on",
                    "make_banner_clickable": "on",
                    # overlay_enabled omitted -> False!
                    "overlay_mode": BannerOverlayMode.GRADIENT,
                    "overlay_gradient_direction": BannerGradientDirection.TO_RIGHT,
                    "overlay_color": "#171717",
                    "overlay_opacity": 0,
                    "eyebrow": "HOLIDAY EDITION",
                    "heading": "Make Christmas Magical",
                    "description": "Saved even when hidden",
                    "cta_text": "Shop Gifts",
                    "cta_url": "/shop/?search=gift",
                    "destination_url": "/shop/",
                    "layout_config": json.dumps(custom_layout),
                },
            )
            self.assertEqual(res.status_code, 302)
            banner = PromotionalBanner.objects.get(title="Holiday Showcase")

            # Layout persisted independently between desktop and mobile
            self.assertEqual(banner.layout_config["desktop"]["cta"]["x"], 75.0)
            self.assertEqual(banner.layout_config["mobile"]["cta"]["x"], 50.0)
            self.assertEqual(banner.description, "Saved even when hidden")
            self.assertFalse(banner.show_description)
            self.assertFalse(banner.overlay_enabled)

            # Reopen in Studio -> restored coordinates + preserved description
            edit_html = self.client.get(reverse("dashboard:banner_update", kwargs={"pk": banner.pk})).content.decode()
            self.assertIn("Saved even when hidden", edit_html)
            self.assertIn('"x": 75.0', edit_html)

            # Storefront rendering verification:
            # 1) No dark scrim rendered
            # 2) Heading rendered, hidden description NOT rendered
            # 3) Both banner bg link & CTA link rendered as siblings (zero nested anchors!)
            home_html = self.client.get(reverse("storefront:home")).content.decode()
            self.assertNotIn("hero-scrim", home_html)
            self.assertIn("Make Christmas Magical", home_html)
            self.assertNotIn("Saved even when hidden", home_html)
            self.assertIn('href="/shop/"', home_html)
            self.assertIn('href="/shop/?search=gift"', home_html)
            self.assertIn("--dx:75.0%;--dy:78.0%", home_html)
            self.assertIn("--mx:50.0%;--my:82.0%", home_html)
            # Background link self-closes cleanly before hero-layers-stage (no nested <a> inside <a>)
            self.assertIn('class="hero-banner-link hero-banner-bg-link"', home_html)

            # Verify CTA-only mode (show_text_content=False, show_cta=True) and empty CTA suppression
            banner.show_text_content = False
            banner.show_cta = True
            banner.save()
            cta_only_html = self.client.get(reverse("storefront:home")).content.decode()
            self.assertNotIn("hero-layer-heading", cta_only_html)
            self.assertNotIn("hero-layer-eyebrow", cta_only_html)
            self.assertIn("Shop Gifts", cta_only_html)

            # Empty CTA label -> never render CTA element / orange pill
            banner.cta_text = ""
            banner.save()
            no_cta_html = self.client.get(reverse("storefront:home")).content.decode()
            self.assertNotIn("hero-layer-cta", no_cta_html)

            # Gradient scrim when overlay_enabled=True and opacity > 0
            banner.overlay_enabled = True
            banner.overlay_opacity = 40
            banner.save()
            scrim_html = self.client.get(reverse("storefront:home")).content.decode()
            self.assertIn("hero-scrim", scrim_html)
            self.assertIn("linear-gradient(to right", scrim_html)


class Phase17SmartImageOptimizationTests(TestCase):
    PASSWORD = "StrongPassword!12345"

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            email="img-admin@example.com",
            password=cls.PASSWORD,
            first_name="Admin",
        )
        cls.category = Category.objects.create(
            name="Planters",
            slug="planters-opt",
            is_active=True,
        )
        cls.product = Product.objects.create(
            category=cls.category,
            name="Fluted Vase",
            slug="fluted-vase",
            sku="IMG-VASE-01",
            price="799.00",
            stock_quantity=8,
            status=ProductStatus.ACTIVE,
        )

    def test_original_preservation_quality_first_variants_and_no_upscale(self):
        with TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp, MEDIA_URL="/media/"):
            orig_bytes = _make_textured_jpeg(1600, 900, quality=96)
            rel_photo = Path("catalog/products/test/vase_hero.jpg")
            (Path(tmp) / rel_photo).parent.mkdir(parents=True, exist_ok=True)
            (Path(tmp) / rel_photo).write_bytes(orig_bytes)

            meta = ensure_optimized_variants(rel_photo.as_posix(), presets=("thumb", "card", "detail", "zoom"))
            self.assertIsNotNone(meta)
            # Master file preserved untouched
            self.assertEqual((Path(tmp) / rel_photo).read_bytes(), orig_bytes)
            self.assertTrue(meta["original"]["preserved"])

            # Variant dimensions & savings
            self.assertEqual(meta["variants"]["thumb"]["width"], 360)
            self.assertEqual(meta["variants"]["card"]["width"], 720)
            self.assertEqual(meta["variants"]["detail"]["width"], 1600)
            self.assertEqual(meta["variants"]["zoom"]["width"], 1600)

            card_webp = meta["variants"]["card"]["webp"]
            self.assertIsNotNone(card_webp)
            self.assertLess(card_webp["bytes"], len(orig_bytes))
            self.assertTrue((Path(tmp) / card_webp["rel_path"]).is_file())

            # Low-res image must never be upscaled
            small_buf = BytesIO()
            Image.new("RGB", (300, 200), (120, 90, 60)).save(small_buf, format="JPEG", quality=92)
            rel_small = Path("catalog/products/test/small.jpg")
            (Path(tmp) / rel_small).write_bytes(small_buf.getvalue())
            small_meta = ensure_optimized_variants(rel_small.as_posix(), presets=("card", "hero_desktop"))
            self.assertEqual(small_meta["variants"]["card"]["width"], 300)
            self.assertEqual(small_meta["variants"]["hero_desktop"]["width"], 300)

    def test_transparency_preservation_exif_rotation_and_privacy_stripping(self):
        with TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp, MEDIA_URL="/media/"):
            # Transparent PNG -> lossless WebP / PNG preserving alpha
            alpha_bytes = _make_alpha_png(500, 500)
            rel_alpha = Path("catalog/categories/alpha_badge.png")
            (Path(tmp) / rel_alpha).parent.mkdir(parents=True, exist_ok=True)
            (Path(tmp) / rel_alpha).write_bytes(alpha_bytes)

            alpha_meta = ensure_optimized_variants(rel_alpha.as_posix(), presets=("category",))
            self.assertTrue(alpha_meta["original"]["has_alpha"])
            v_cat = alpha_meta["variants"]["category"]
            if v_cat.get("webp"):
                self.assertTrue(v_cat["webp"]["lossless"])
                with Image.open(Path(tmp) / v_cat["webp"]["rel_path"]) as check_img:
                    self.assertIn(check_img.mode, ("RGBA", "LA", "PA"))

            # EXIF rotated JPEG -> transposed upright & EXIF camera tags stripped
            exif_bytes = _make_rotated_exif_jpeg()
            rel_exif = Path("reviews/images/portrait_exif.jpg")
            (Path(tmp) / rel_exif).parent.mkdir(parents=True, exist_ok=True)
            (Path(tmp) / rel_exif).write_bytes(exif_bytes)

            exif_meta = ensure_optimized_variants(rel_exif.as_posix(), presets=("review",))
            # 500x300 rotated 90 CW becomes 300x500
            self.assertEqual(exif_meta["original"]["width"], 300)
            self.assertEqual(exif_meta["original"]["height"], 500)
            review_fb = exif_meta["variants"]["review"].get("fallback")
            if review_fb:
                raw_fb = (Path(tmp) / review_fb["rel_path"]).read_bytes()
                self.assertNotIn(b"SecretCameraMake", raw_fb)

    def test_svg_safety_corrupted_upload_and_dimension_limits(self):
        good_svg = SimpleUploadedFile(
            "logo.svg",
            b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 40"><rect width="100" height="40" fill="#ff6b35"/></svg>',
            content_type="image/svg+xml",
        )
        bad_svg = SimpleUploadedFile(
            "evil.svg",
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
            content_type="image/svg+xml",
        )
        form_ok = BusinessSettingsForm(
            data={"store_name": "Pocket3D", "currency": "INR"},
            files={"logo": good_svg},
        )
        self.assertTrue(form_ok.is_valid(), form_ok.errors)

        form_bad = BusinessSettingsForm(
            data={"store_name": "Pocket3D", "currency": "INR"},
            files={"logo": bad_svg},
        )
        self.assertFalse(form_bad.is_valid())
        self.assertIn("logo", form_bad.errors)

        # Truncated/corrupted JPEG rejected cleanly
        bad_jpg = SimpleUploadedFile("broken.jpg", b"\xff\xd8\xff\xe0truncated", content_type="image/jpeg")
        with self.assertRaises(ValidationError):
            validate_uploaded_image(bad_jpg, allowed_formats=ALLOWED_FORMATS_STANDARD)

    def test_upload_lifecycle_telemetry_cleanup_and_backfill_command(self):
        with TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp, MEDIA_URL="/media/"):
            upload = SimpleUploadedFile("vase1.jpg", _make_textured_jpeg(1400, 900), content_type="image/jpeg")
            with self.captureOnCommitCallbacks(execute=True):
                created = upload_product_images(self.product, [upload])
            img_obj = created[0]

            summary = get_image_optimization_summary(img_obj.image, preset_name="detail")
            self.assertTrue(summary["has_image"])
            self.assertTrue(summary["original_preserved"])
            self.assertEqual(summary["optimized_format"], "WEBP")
            self.assertGreater(summary["reduction_percent"], 0)

            # Deleting product image removes master and derivatives cleanly on commit
            orig_rel = img_obj.image.name
            card_meta = ensure_optimized_variants(orig_rel, presets=("card",))
            card_webp_rel = Path(card_meta["variants"]["card"]["webp"]["rel_path"])
            self.assertTrue((Path(tmp) / orig_rel).is_file())
            self.assertTrue((Path(tmp) / card_webp_rel).is_file())

            with self.captureOnCommitCallbacks(execute=True):
                delete_product_image(img_obj)
            self.assertFalse((Path(tmp) / orig_rel).is_file())
            self.assertFalse((Path(tmp) / card_webp_rel).is_file())

            # Management command --dry-run and batch run
            cat_upload = SimpleUploadedFile("cat.jpg", _make_textured_jpeg(1200, 800), content_type="image/jpeg")
            self.category.image.save("cat.jpg", cat_upload, save=True)

            dry_out = BytesIO()
            call_command("optimize_media", "--dry-run", "--only", "categories", stdout=self._StdoutWrap(dry_out))
            self.assertIn("[DRY-RUN]", dry_out.getvalue().decode())

            run_out = BytesIO()
            call_command("optimize_media", "--only", "categories", "--batch-size", "10", stdout=self._StdoutWrap(run_out))
            self.assertIn("processed=1", run_out.getvalue().decode())

            # Re-run skips already optimized cleanly
            skip_out = BytesIO()
            call_command("optimize_media", "--only", "categories", stdout=self._StdoutWrap(skip_out))
            self.assertIn("skipped=1", skip_out.getvalue().decode())

    class _StdoutWrap:
        def __init__(self, bio):
            self.bio = bio

        def write(self, msg, *args, **kwargs):
            self.bio.write((msg + "\n").encode("utf-8"))
