import os
from pathlib import Path

from PIL import Image, ImageOps
from django import template
from django.conf import settings

register = template.Library()

SUPPORTED_EXTS = {".jpg", ".jpeg", ".png"}
MAX_WIDTH = 1200


@register.simple_tag
def webp_url(image_field):
    if not image_field:
        return ""
    name = getattr(image_field, "name", "") or ""
    if not name:
        return ""
    ext = Path(name).suffix.lower()
    if ext not in SUPPORTED_EXTS:
        return ""

    media_root = getattr(settings, "MEDIA_ROOT", "")
    media_url = getattr(settings, "MEDIA_URL", "/media/")
    if not media_root:
        return ""

    src_path = Path(media_root) / name
    try:
        if not src_path.is_file() or src_path.stat().st_size < 512:
            return ""
        rel_webp = Path("cache") / "webp" / Path(name).with_suffix(".webp")
        dest_path = Path(media_root) / rel_webp
        if dest_path.is_file() and dest_path.stat().st_mtime >= src_path.stat().st_mtime:
            return f"{media_url.rstrip('/')}/{rel_webp.as_posix()}"

        dest_path.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(src_path) as opened:
            img = ImageOps.exif_transpose(opened)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            if img.width > MAX_WIDTH:
                new_height = max(1, int(img.height * (MAX_WIDTH / img.width)))
                img = img.resize((MAX_WIDTH, new_height), Image.Resampling.LANCZOS)
            img.save(dest_path, format="WEBP", quality=82, method=4)
        return f"{media_url.rstrip('/')}/{rel_webp.as_posix()}"
    except Exception:
        return ""
