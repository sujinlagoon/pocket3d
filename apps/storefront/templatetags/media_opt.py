from pathlib import Path

from django import template
from django.conf import settings

from core.images import (
    LEGACY_WEBP_REL,
    SAFE_RASTER_EXTS,
    build_responsive_srcset,
    ensure_optimized_variants,
    get_image_optimization_summary,
    resolve_variant_urls,
)

register = template.Library()

SUPPORTED_LEGACY_EXTS = {".jpg", ".jpeg", ".png"}


@register.simple_tag
def webp_url(image_field):
    """Backward-compatible single-URL WebP helper backed by quality-first core.images."""
    if not image_field:
        return ""
    name = getattr(image_field, "name", "") or ""
    if not name:
        return ""
    ext = Path(name).suffix.lower()
    if ext not in SUPPORTED_LEGACY_EXTS and ext not in SAFE_RASTER_EXTS:
        return ""

    media_root = getattr(settings, "MEDIA_ROOT", "")
    media_url = (getattr(settings, "MEDIA_URL", "/media/") or "/media/").rstrip("/")
    if not media_root:
        return ""

    src_path = Path(media_root) / name
    try:
        if not src_path.is_file() or src_path.stat().st_size < 128:
            return ""
        # Keep legacy cache/webp/<rel_name>.webp contract while leveraging quality-first settings
        if ext in SUPPORTED_LEGACY_EXTS:
            legacy_rel = LEGACY_WEBP_REL / Path(name).with_suffix(".webp")
            legacy_dest = Path(media_root) / legacy_rel
            if legacy_dest.is_file() and legacy_dest.stat().st_mtime >= src_path.stat().st_mtime:
                return f"{media_url}/{legacy_rel.as_posix()}"

            meta = ensure_optimized_variants(name, presets=("detail",))
            if meta:
                detail_v = (meta.get("variants") or {}).get("detail") or {}
                webp_info = detail_v.get("webp")
                if webp_info:
                    opt_src = Path(media_root) / webp_info["rel_path"]
                    if opt_src.is_file():
                        legacy_dest.parent.mkdir(parents=True, exist_ok=True)
                        legacy_dest.write_bytes(opt_src.read_bytes())
                        return f"{media_url}/{legacy_rel.as_posix()}"
        resolved = resolve_variant_urls(image_field, preset_name="detail")
        return resolved.get("webp_url") or ""
    except Exception:
        return ""


@register.simple_tag
def opt_variant(image_field, preset_name="card"):
    """Resolve optimized WebP, fallback URL, dimensions, and SVG status for a single preset."""
    return resolve_variant_urls(image_field, preset_name=preset_name)


@register.simple_tag
def opt_srcset(image_field, presets_csv="card,detail"):
    """Build WebP & fallback srcset strings for responsive `<picture>` tags."""
    preset_names = [p.strip() for p in (presets_csv or "").split(",") if p.strip()]
    if not preset_names:
        preset_names = ["card", "detail"]
    return build_responsive_srcset(image_field, preset_names)


@register.simple_tag
def image_opt_stats(image_field, preset_name="detail"):
    """Return measured optimization telemetry for Studio previews."""
    return get_image_optimization_summary(image_field, preset_name=preset_name)
