from django import template

from core.images import (
    build_responsive_srcset,
    get_image_optimization_summary,
    resolve_variant_urls,
)

register = template.Library()


@register.simple_tag
def webp_url(image_field):
    """Legacy tag API, using only collision-safe, already generated WebP files."""
    return resolve_variant_urls(image_field, preset_name="detail").get("webp_url") or ""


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
