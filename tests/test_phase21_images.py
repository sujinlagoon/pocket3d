"""Phase 21.0: isolated filesystem regression tests (no database required)."""
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from PIL import Image, ImageDraw

from core import images
from apps.storefront.templatetags.media_opt import webp_url


class Phase21ImageTests(SimpleTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        config = override_settings(MEDIA_ROOT=self.root, MEDIA_URL="/media/")
        config.enable()
        self.addCleanup(config.disable)

    def photo(self, name, color="red", size=(1200, 900)):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with Image.new("RGB", size, color) as img:
            draw = ImageDraw.Draw(img)
            for x in range(0, size[0], 24):
                draw.line((x, 10, x, size[1] // 2), fill="white", width=2)
            options = {"quality": 98} if path.suffix == ".jpg" else {"compress_level": 0}
            img.save(path, **options)
        return SimpleNamespace(name=name, url="/media/" + name)

    def variant(self, field, preset="thumb"):
        meta = images.ensure_optimized_variants(field.name, presets=(preset,))
        self.assertIsNotNone(meta)
        item = meta["variants"][preset]["webp"]
        self.assertIsNotNone(item)
        return self.root / item["rel_path"]

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file()}

    def test_distinct_extensions_never_share_derivative(self):
        red = self.photo("catalog/test.jpg", "red")
        blue = self.photo("catalog/test.png", "blue")
        original = self.snapshot()
        first = self.variant(red)
        second = self.variant(blue)
        self.assertNotEqual(first, second)
        with Image.open(first) as img:
            r, _, b = img.convert("RGB").getpixel((10, img.height - 10))
            self.assertGreater(r, b)
        with Image.open(second) as img:
            r, _, b = img.convert("RGB").getpixel((10, img.height - 10))
            self.assertGreater(b, r)
        for name, data in original.items():
            self.assertEqual((self.root / name).read_bytes(), data)

    def test_replacement_invalidates_all_old_presets_and_urls(self):
        field = self.photo("catalog/item.jpg", "red")
        old_card = self.variant(field, "card")
        self.variant(field, "thumb")
        self.photo(field.name, "green", (1280, 900))
        self.assertFalse(images.variants_are_ready(field.name, ("card",)))
        self.assertEqual(images.resolve_variant_urls(field, "card")["fallback_url"], field.url)
        self.assertEqual(images.resolve_variant_urls(field, "card")["webp_url"], "")
        new_thumb = self.variant(field, "thumb")
        self.assertNotIn("card", images.get_cached_variants(field.name)["variants"])
        new_card = self.variant(field, "card")
        self.assertNotEqual(old_card, new_card)
        with Image.open(new_thumb) as img:
            r, g, _ = img.convert("RGB").getpixel((10, img.height - 10))
            self.assertGreater(g, r)

    def test_rendering_and_summary_never_create_cache(self):
        field = self.photo("catalog/item.jpg")
        before = self.snapshot()
        with patch.object(images, "ensure_optimized_variants", side_effect=AssertionError("GET encoded")):
            self.assertEqual(images.resolve_variant_urls(field)["fallback_url"], field.url)
            self.assertEqual(images.build_responsive_srcset(field, ("thumb", "card"))["fallback_url"], field.url)
            self.assertEqual(webp_url(field), "")
            self.assertEqual(images.get_image_optimization_summary(field)["optimized_url"], field.url)
        self.assertEqual(self.snapshot(), before)

    def test_missing_derivative_and_partial_metadata_fall_back(self):
        field = self.photo("catalog/item.jpg")
        thumb = self.variant(field)
        self.assertFalse(images.build_responsive_srcset(field, ("thumb", "card"))["webp_srcset"])
        thumb.unlink()
        before = self.snapshot()
        self.assertFalse(images.resolve_variant_urls(field, "thumb")["webp_url"])
        self.assertFalse(images.variants_are_ready(field.name, ("thumb",)))
        self.assertEqual(self.snapshot(), before)
        self.variant(field)

    def test_dry_run_does_not_write_even_with_partial_metadata(self):
        field = self.photo("catalog/item.jpg")
        self.variant(field, "thumb")
        before = self.snapshot()
        target = ("product", field, images.CONTEXT_PRESETS["product"])
        with patch("apps.storefront.management.commands.optimize_media.Command._collect_targets", return_value=iter([target])):
            out = StringIO()
            call_command("optimize_media", "--dry-run", stdout=out)
        self.assertIn("[DRY-RUN]", out.getvalue())
        self.assertEqual(self.snapshot(), before)

    def test_large_image_passthrough_before_pixel_decode(self):
        field = self.photo("catalog/item.png", size=(120, 100))
        with patch.object(images, "MAX_OPTIMIZE_PIXELS", 1000), patch(
            "PIL.PngImagePlugin.PngImageFile.load", side_effect=AssertionError("oversized PNG decoded")
        ):
            meta = images.ensure_optimized_variants(field.name, presets=("card",))
        self.assertEqual(meta["status"], "size_limit_passthrough")
        self.assertIsNone(meta["variants"]["card"]["webp"])
        self.assertEqual(images.resolve_variant_urls(field)["fallback_url"], field.url)

    def test_original_zoom_and_active_cache_budget(self):
        field = self.photo("catalog/item.jpg")
        source_bytes = (self.root / field.name).read_bytes()
        meta = images.ensure_optimized_variants(field.name, presets=images.CONTEXT_PRESETS["product"])
        self.assertEqual(meta["variants"]["zoom"]["width"], 1200)
        self.assertIsNone(meta["variants"]["zoom"]["webp"])
        self.assertEqual(images.resolve_variant_urls(field, "zoom")["fallback_url"], field.url)
        self.assertLessEqual(sum(v["webp"]["bytes"] for v in meta["variants"].values() if v["webp"]), len(source_bytes))
        self.assertTrue(all(v["fallback"] is None for v in meta["variants"].values()))
        self.assertEqual((self.root / field.name).read_bytes(), source_bytes)

    def test_busy_encoder_skips_without_writing_and_can_retry(self):
        field = self.photo("catalog/item.jpg")
        with images._optimization_lock(self.root) as acquired:
            self.assertTrue(acquired)
            self.assertIsNone(images.ensure_optimized_variants(field.name, presets=("thumb",)))
        self.variant(field)

    def test_cleanup_does_not_delete_other_extension_or_legacy_cache(self):
        red = self.photo("catalog/item.jpg", "red")
        blue = self.photo("catalog/item.png", "blue")
        first, second = self.variant(red), self.variant(blue)
        legacy = self.root / "cache/webp/catalog/item.webp"
        legacy.parent.mkdir(parents=True)
        legacy.write_bytes(b"legacy")
        with patch.object(images, "_is_rel_name_referenced", return_value=False):
            images.delete_media_and_derivatives_sync(red.name, delete_master=False)
        self.assertFalse(first.exists())
        self.assertTrue(second.exists())
        self.assertTrue(legacy.exists())
        self.assertTrue((self.root / red.name).exists())

    def test_transparency_and_svg_passthrough(self):
        name = "site/logo.png"
        path = self.root / name
        path.parent.mkdir()
        with Image.new("RGBA", (400, 300), (120, 20, 240, 80)) as img:
            img.save(path, compress_level=0)
        field = SimpleNamespace(name=name, url="/media/" + name)
        with Image.open(self.variant(field, "logo")) as result:
            self.assertEqual(result.mode, "RGBA")
            self.assertEqual(result.getpixel((0, 0)), (120, 20, 240, 80))
        svg = self.root / "site/logo.svg"
        data = b'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"/>'
        svg.write_bytes(data)
        meta = images.ensure_optimized_variants("site/logo.svg", presets=("logo",))
        self.assertEqual(meta["status"], "svg_passthrough")
        self.assertEqual(svg.read_bytes(), data)

    def test_legacy_metadata_is_ignored(self):
        field = self.photo("catalog/item.jpg")
        path = self.root / images.OPT_META_REL / (images._source_digest(field.name) + ".json")
        path.parent.mkdir(parents=True)
        path.write_text('{"status":"optimized"}', encoding="utf-8")
        before = self.snapshot()
        self.assertIsNone(images.get_cached_variants(field.name))
        self.assertEqual(images.resolve_variant_urls(field)["fallback_url"], field.url)
        self.assertEqual(self.snapshot(), before)
