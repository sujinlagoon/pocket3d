import gc
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.catalog.models import Category, ProductImage
from apps.cms.models import BusinessSettings
from apps.promotions.constants import BannerLocation
from apps.promotions.models import PromotionalBanner
from apps.reviews.models import ReviewImage
from core.images import CONTEXT_PRESETS, _format_bytes, _meta_path_for, ensure_optimized_variants, get_image_optimization_summary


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
        targets = []
        if only in ("all", "products"):
            for obj in ProductImage.objects.order_by("pk").iterator(chunk_size=100):
                if obj.image and obj.image.name:
                    targets.append(("product", obj.image, CONTEXT_PRESETS["product"]))

        if only in ("all", "categories"):
            for obj in Category.objects.exclude(image="").order_by("pk").iterator(chunk_size=100):
                if obj.image and obj.image.name:
                    targets.append(("category", obj.image, CONTEXT_PRESETS["category"]))

        if only in ("all", "banners"):
            for obj in PromotionalBanner.objects.order_by("pk").iterator(chunk_size=50):
                if obj.image and obj.image.name:
                    ctx = "hero_desktop" if obj.location == BannerLocation.HOMEPAGE_HERO else "banner"
                    targets.append((ctx, obj.image, CONTEXT_PRESETS[ctx]))
                if obj.mobile_image and obj.mobile_image.name:
                    targets.append(("hero_mobile", obj.mobile_image, CONTEXT_PRESETS["hero_mobile"]))

        if only in ("all", "reviews"):
            for obj in ReviewImage.objects.order_by("pk").iterator(chunk_size=100):
                if obj.image and obj.image.name:
                    targets.append(("review", obj.image, CONTEXT_PRESETS["review"]))

        if only in ("all", "branding"):
            for obj in BusinessSettings.objects.order_by("pk"):
                if obj.logo and obj.logo.name:
                    targets.append(("logo", obj.logo, CONTEXT_PRESETS["logo"]))
        return targets

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        batch_size = max(1, int(options["batch_size"] or 25))
        force = options["force"]
        only = options["only"]

        media_root = Path(settings.MEDIA_ROOT) if getattr(settings, "MEDIA_ROOT", "") else None
        if media_root is None:
            self.stderr.write(self.style.ERROR("MEDIA_ROOT is not configured."))
            return

        targets = self._collect_targets(only)
        total = len(targets)
        processed = 0
        skipped = 0
        missing = 0
        failed = 0
        total_orig_bytes = 0
        total_opt_bytes = 0

        for idx, (ctx, field, presets) in enumerate(targets, start=1):
            rel_name = Path(field.name).as_posix().lstrip("/")
            src_path = media_root / rel_name
            if not src_path.is_file():
                missing += 1
                continue

            if not force and _meta_path_for(rel_name, media_root).is_file():
                meta_info = get_image_optimization_summary(field, preset_name=presets[-1])
                if meta_info.get("has_image") and meta_info.get("status") in {"optimized", "svg_passthrough", "animated_passthrough"}:
                    skipped += 1
                    continue

            if dry_run:
                processed += 1
                total_orig_bytes += src_path.stat().st_size
                self.stdout.write(f"[DRY-RUN] Would optimize ({ctx}): {rel_name} ({_format_bytes(src_path.stat().st_size)})")
                continue

            meta = ensure_optimized_variants(rel_name, presets=presets, force=force)
            if not meta:
                failed += 1
                self.stderr.write(self.style.WARNING(f"Skipped/failed optimization: {rel_name}"))
                continue

            processed += 1
            summary = get_image_optimization_summary(field, preset_name=presets[-1])
            if summary.get("original_bytes"):
                total_orig_bytes += summary["original_bytes"]
            if summary.get("optimized_bytes"):
                total_opt_bytes += summary["optimized_bytes"]

            if idx % batch_size == 0:
                gc.collect()

        saved_bytes = max(0, total_orig_bytes - total_opt_bytes)
        pct = round((saved_bytes / total_orig_bytes) * 100, 1) if total_orig_bytes and not dry_run else 0.0

        self.stdout.write(
            self.style.SUCCESS(
                f"optimize_media complete (dry_run={dry_run}): "
                f"total={total}, processed={processed}, skipped={skipped}, missing={missing}, failed={failed}, "
                f"original={_format_bytes(total_orig_bytes)}, optimized={_format_bytes(total_opt_bytes)}, "
                f"saved={_format_bytes(saved_bytes)} ({pct}%)"
            )
        )
