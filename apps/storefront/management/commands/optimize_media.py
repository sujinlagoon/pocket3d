import gc
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.catalog.models import Category, ProductImage
from apps.cms.models import BusinessSettings
from apps.promotions.constants import BannerLocation
from apps.promotions.models import PromotionalBanner
from apps.reviews.models import ReviewImage
from core.images import (
    CONTEXT_PRESETS, _format_bytes, _source_location,
    ensure_optimized_variants, variants_are_ready,
)


class Command(BaseCommand):
    help = "Safely optimize existing media into quality-first WebP and responsive variants without touching originals."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Inspect and report candidates without writing cache files.",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=25,
            help="Number of records processed per batch to keep RAM bounded (default: 25).",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Re-optimize even when already-optimized metadata matches the master fingerprint.",
        )
        parser.add_argument(
            "--only",
            choices=["all", "products", "categories", "banners", "reviews", "branding"],
            default="all",
            help="Restrict optimization to a single media group.",
        )

    def _collect_targets(self, only: str):
        if only in ("all", "products"):
            for obj in ProductImage.objects.order_by("pk").iterator(chunk_size=100):
                if obj.image and obj.image.name:
                    yield "product", obj.image, CONTEXT_PRESETS["product"]

        if only in ("all", "categories"):
            for obj in Category.objects.exclude(image="").order_by("pk").iterator(chunk_size=100):
                if obj.image and obj.image.name:
                    yield "category", obj.image, CONTEXT_PRESETS["category"]

        if only in ("all", "banners"):
            for obj in PromotionalBanner.objects.order_by("pk").iterator(chunk_size=50):
                if obj.image and obj.image.name:
                    ctx = "hero_desktop" if obj.location == BannerLocation.HOMEPAGE_HERO else "banner"
                    yield ctx, obj.image, CONTEXT_PRESETS[ctx]
                if obj.mobile_image and obj.mobile_image.name:
                    yield "hero_mobile", obj.mobile_image, CONTEXT_PRESETS["hero_mobile"]

        if only in ("all", "reviews"):
            for obj in ReviewImage.objects.order_by("pk").iterator(chunk_size=100):
                if obj.image and obj.image.name:
                    yield "review", obj.image, CONTEXT_PRESETS["review"]

        if only in ("all", "branding"):
            for obj in BusinessSettings.objects.order_by("pk").iterator(chunk_size=25):
                for name in ("logo", "mobile_logo", "footer_logo"):
                    field = getattr(obj, name)
                    if field and field.name:
                        yield "logo", field, CONTEXT_PRESETS["logo"]

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        batch_size = max(1, int(options["batch_size"] or 25))
        force = options["force"]
        only = options["only"]

        media_root = Path(settings.MEDIA_ROOT) if getattr(settings, "MEDIA_ROOT", "") else None
        if media_root is None:
            self.stderr.write(self.style.ERROR("MEDIA_ROOT is not configured."))
            return

        total = processed = skipped = missing = failed = 0
        total_orig_bytes = 0
        total_cache_bytes = 0

        for idx, (ctx, field, presets) in enumerate(self._collect_targets(only), start=1):
            total += 1
            location = _source_location(field.name, media_root)
            if location is None:
                missing += 1
                continue
            rel_name, src_path = location
            try:
                src_size = src_path.stat().st_size
            except OSError:
                missing += 1
                continue

            # The readiness check is strictly read-only, even with partial or stale metadata.
            if not force and variants_are_ready(rel_name, presets):
                skipped += 1
                continue

            if dry_run:
                processed += 1
                total_orig_bytes += src_size
                self.stdout.write(f"[DRY-RUN] Would optimize ({ctx}): {rel_name} ({_format_bytes(src_size)})")
                continue

            meta = ensure_optimized_variants(rel_name, presets=presets, force=force, wait=True)
            if not meta:
                failed += 1
                self.stderr.write(self.style.WARNING(f"Skipped/failed optimization; original kept: {rel_name}"))
                continue

            processed += 1
            total_orig_bytes += src_size
            total_cache_bytes += sum(
                item["webp"]["bytes"]
                for key, item in meta["variants"].items()
                if key in presets and item.get("webp")
            )
            if idx % batch_size == 0:
                gc.collect()

        self.stdout.write(
            self.style.SUCCESS(
                f"optimize_media complete (dry_run={dry_run}): "
                f"total={total}, processed={processed}, skipped={skipped}, missing={missing}, failed={failed}, "
                f"originals_processed={_format_bytes(total_orig_bytes)}, "
                f"active_variant_bytes_for_processed_targets={_format_bytes(total_cache_bytes)}. "
                "Original files retained; legacy caches untouched."
            )
        )
