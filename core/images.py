from __future__ import annotations

from dataclasses import dataclass
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import xml.etree.ElementTree as ET

from PIL import Image, ImageCms, ImageOps, ImageSequence, UnidentifiedImageError
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction

# Safety guards tuned for low-memory (1 GB RAM / 1 vCPU) VPS operation
MAX_IMAGE_PIXELS = 40_000_000
MAX_IMAGE_DIMENSION = 10_000
MAX_ANIMATION_FRAMES = 60
DEFAULT_MAX_IMAGE_BYTES = 5 * 1024 * 1024
BRANDING_MAX_IMAGE_BYTES = 2 * 1024 * 1024

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS

SAFE_RASTER_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
SUPPORTED_PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_FORMATS_STANDARD = {"JPEG", "PNG", "WEBP"}
ALLOWED_FORMATS_BRANDING = {"PNG", "JPEG", "WEBP", "SVG"}
ALLOWED_FORMATS_FAVICON = {"PNG", "ICO", "WEBP", "SVG"}

OPT_ROOT_REL = Path("cache") / "opt"
OPT_META_REL = OPT_ROOT_REL / "_meta"
LEGACY_WEBP_REL = Path("cache") / "webp"

# Thread-level per-relative-path lock registry to prevent concurrent duplicate encodes
_LOCK_GUARD = threading.Lock()
_PATH_LOCKS: dict[str, threading.Lock] = {}

_DISALLOWED_SVG_TAGS = {
    "script",
    "foreignobject",
    "iframe",
    "object",
    "embed",
    "audio",
    "video",
}
_SVG_EVENT_ATTR_RE = re.compile(r"^on[a-z]+$", re.IGNORECASE)
_SVG_DANGEROUS_HREF_RE = re.compile(r"^\s*(javascript:|data:text/html|vbscript:|https?://)", re.IGNORECASE)


@dataclass(frozen=True)
class VariantPreset:
    name: str
    max_width: int | None
    photo_quality: int = 93
    allow_lossy: bool = True
    fallback_format: str = "JPEG"


PRESETS: dict[str, VariantPreset] = {
    "thumb": VariantPreset(name="thumb", max_width=360, photo_quality=92, allow_lossy=True, fallback_format="JPEG"),
    "card": VariantPreset(name="card", max_width=720, photo_quality=93, allow_lossy=True, fallback_format="JPEG"),
    "detail": VariantPreset(name="detail", max_width=1800, photo_quality=94, allow_lossy=True, fallback_format="JPEG"),
    "zoom": VariantPreset(name="zoom", max_width=None, photo_quality=95, allow_lossy=True, fallback_format="JPEG"),
    "category": VariantPreset(name="category", max_width=1000, photo_quality=93, allow_lossy=True, fallback_format="JPEG"),
    "hero_desktop": VariantPreset(name="hero_desktop", max_width=1920, photo_quality=94, allow_lossy=True, fallback_format="JPEG"),
    "hero_mobile": VariantPreset(name="hero_mobile", max_width=1080, photo_quality=93, allow_lossy=True, fallback_format="JPEG"),
    "review": VariantPreset(name="review", max_width=1600, photo_quality=92, allow_lossy=True, fallback_format="JPEG"),
    "logo": VariantPreset(name="logo", max_width=640, photo_quality=95, allow_lossy=False, fallback_format="PNG"),
}

CONTEXT_PRESETS: dict[str, tuple[str, ...]] = {
    "product": ("thumb", "card", "detail", "zoom"),
    "category": ("thumb", "category"),
    "hero_desktop": ("hero_desktop",),
    "hero_mobile": ("hero_mobile",),
    "banner": ("hero_desktop", "card"),
    "review": ("thumb", "review"),
    "logo": ("logo",),
}


def _get_path_lock(rel_key: str) -> threading.Lock:
    with _LOCK_GUARD:
        lock = _PATH_LOCKS.get(rel_key)
        if lock is None:
            lock = threading.Lock()
            _PATH_LOCKS[rel_key] = lock
        return lock


def _media_root() -> Path | None:
    root = getattr(settings, "MEDIA_ROOT", "")
    if not root:
        return None
    return Path(root)


def _media_url() -> str:
    return (getattr(settings, "MEDIA_URL", "/media/") or "/media/").rstrip("/")


def _format_bytes(num_bytes: int | None) -> str:
    if num_bytes is None:
        return "—"
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1].lower()
    return tag.lower()


def validate_safe_svg(raw_bytes: bytes, *, label: str = "SVG") -> bytes:
    if len(raw_bytes) > BRANDING_MAX_IMAGE_BYTES:
        raise ValidationError(f"{label} must be 2 MB or smaller.")
    head_lower = raw_bytes[:4096].lower()
    if b"<!doctype" in head_lower or b"<!entity" in head_lower:
        raise ValidationError(f"{label} contains disallowed XML declarations.")
    try:
        root = ET.fromstring(raw_bytes)
    except ET.ParseError as exc:
        raise ValidationError(f"{label} is not a valid SVG document.") from exc

    if _local_tag(root.tag) != "svg":
        raise ValidationError(f"{label} root element must be <svg>.")

    for elem in root.iter():
        if _local_tag(elem.tag) in _DISALLOWED_SVG_TAGS:
            raise ValidationError(f"{label} contains disallowed <{_local_tag(elem.tag)}> element.")
        for attr, val in elem.attrib.items():
            attr_name = _local_tag(attr)
            if _SVG_EVENT_ATTR_RE.match(attr_name):
                raise ValidationError(f"{label} contains disallowed script attribute '{attr_name}'.")
            if attr_name in {"href", "src", "xlink:href"} and _SVG_DANGEROUS_HREF_RE.match(val or ""):
                raise ValidationError(f"{label} contains an unsafe external or scripted reference.")
            if attr_name == "style" and ("javascript:" in (val or "").lower() or "expression(" in (val or "").lower()):
                raise ValidationError(f"{label} contains unsafe inline style directives.")
    return raw_bytes


def is_svg_upload(file_obj) -> bool:
    name = (getattr(file_obj, "name", "") or "").lower()
    content_type = (getattr(file_obj, "content_type", "") or "").lower()
    if name.endswith(".svg") or "svg" in content_type:
        return True
    try:
        pos = file_obj.tell()
        chunk = file_obj.read(512).lstrip()
        file_obj.seek(pos)
        return chunk.startswith(b"<svg") or (chunk.startswith(b"<?xml") and b"<svg" in chunk.lower())
    except Exception:
        return False


def validate_uploaded_image(
    file_obj,
    *,
    allowed_formats: set[str] | None = None,
    max_bytes: int = DEFAULT_MAX_IMAGE_BYTES,
    label: str = "Image",
    allow_svg: bool = False,
):
    """Validate uploaded image size, headers, decompression bounds, and integrity."""
    if not file_obj or isinstance(file_obj, bool):
        return file_obj

    size = getattr(file_obj, "size", None)
    if size is not None and size > max_bytes:
        max_mb = max(1, round(max_bytes / (1024 * 1024)))
        raise ValidationError(f"{label} must be {max_mb} MB or smaller.")

    allowed = set(allowed_formats or ALLOWED_FORMATS_STANDARD)

    if allow_svg and is_svg_upload(file_obj):
        if "SVG" not in allowed:
            raise ValidationError(f"{label} SVG files are not allowed here.")
        pos = file_obj.tell() if hasattr(file_obj, "tell") else 0
        raw = file_obj.read()
        if hasattr(file_obj, "seek"):
            file_obj.seek(pos)
        validate_safe_svg(raw, label=label)
        return file_obj

    pos = None
    try:
        if hasattr(file_obj, "tell"):
            pos = file_obj.tell()
            file_obj.seek(0)
        with Image.open(file_obj) as opened:
            fmt = (opened.format or "").upper()
            width, height = opened.size
            if fmt not in allowed:
                raise ValidationError(
                    f"{label} format {fmt or 'unknown'} is not supported. Allowed: {', '.join(sorted(allowed))}."
                )
            if width <= 0 or height <= 0:
                raise ValidationError(f"{label} has invalid image dimensions.")
            if width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION or (width * height) > MAX_IMAGE_PIXELS:
                raise ValidationError(f"{label} dimensions exceed safe processing limits.")
            opened.verify()

        # Re-open and decode pixel buffer to catch truncated payloads cleanly
        if hasattr(file_obj, "seek"):
            file_obj.seek(0)
        with Image.open(file_obj) as decoded:
            decoded.load()
    except ValidationError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValidationError(f"{label} exceeds safe pixel limits.") from exc
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise ValidationError(f"Upload a valid, uncorrupted {label.lower()} file.") from exc
    finally:
        if pos is not None and hasattr(file_obj, "seek"):
            file_obj.seek(pos)

    return file_obj


def _has_meaningful_alpha(img: Image.Image) -> bool:
    if img.mode in ("RGBA", "LA", "PA"):
        alpha = img.getchannel("A")
        extrema = alpha.getextrema()
        return extrema is not None and extrema[0] < 255
    if img.mode == "P" and "transparency" in img.info:
        rgba = img.convert("RGBA")
        extrema = rgba.getchannel("A").getextrema()
        return extrema is not None and extrema[0] < 255
    return False


def _normalize_colorspace(img: Image.Image, *, preserve_alpha: bool) -> Image.Image:
    """Convert EXIF orientation & ICC profiles to clean sRGB without private metadata."""
    img = ImageOps.exif_transpose(img)
    target_mode = "RGBA" if preserve_alpha else "RGB"
    icc_raw = img.info.get("icc_profile")
    if icc_raw and img.mode in ("RGB", "RGBA", "CMYK", "L", "LA"):
        try:
            src_profile = ImageCms.ImageCmsProfile(BytesIO(icc_raw))
            dst_profile = ImageCms.createProfile("sRGB")
            base_mode = "RGBA" if (preserve_alpha and img.mode in ("RGBA", "LA")) else "RGB"
            if img.mode != base_mode:
                converted_in = img.convert(base_mode)
            else:
                converted_in = img
            img = ImageCms.profileToProfile(converted_in, src_profile, dst_profile, outputMode=base_mode)
        except Exception:
            pass
    if img.mode != target_mode:
        img = img.convert(target_mode)
    # Construct clean pixel copy so GPS / camera / XMP metadata is not retained
    clean = Image.frombytes(img.mode, img.size, img.tobytes())
    return clean


def _resize_to_max_width(img: Image.Image, max_width: int | None) -> tuple[Image.Image, bool]:
    if not max_width or img.width <= max_width:
        return img, False
    new_height = max(1, int(round(img.height * (max_width / img.width))))
    resized = img.resize((max_width, new_height), Image.Resampling.LANCZOS)
    return resized, True


def _atomic_write_bytes(dest_path: Path, data: bytes) -> None:
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_name = tempfile.mkstemp(
        prefix=".opt_",
        suffix=dest_path.suffix,
        dir=str(dest_path.parent),
    )

    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)

        # Public optimized images must be readable by Nginx.
        # Keep metadata and other internal files restricted.
        if dest_path.suffix.lower() in {
            ".webp", ".jpg", ".jpeg", ".png", ".avif"
        }:
            os.chmod(tmp_name, 0o644)

        os.replace(tmp_name, dest_path)

    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _encode_webp_candidate(img: Image.Image, *, quality: int, lossless: bool) -> bytes:
    buf = BytesIO()
    if lossless:
        img.save(buf, format="WEBP", lossless=True, quality=92, method=4)
    else:
        img.save(buf, format="WEBP", quality=quality, method=4)
    return buf.getvalue()


def _encode_fallback_candidate(img: Image.Image, *, fmt: str, quality: int) -> bytes:
    buf = BytesIO()
    if fmt == "PNG":
        img.save(buf, format="PNG", optimize=True)
    else:
        rgb = img.convert("RGB") if img.mode != "RGB" else img
        rgb.save(buf, format="JPEG", quality=quality, optimize=True, progressive=True)
    return buf.getvalue()


def _meta_path_for(rel_name: str, media_root: Path) -> Path:
    digest = hashlib.sha256(rel_name.encode("utf-8")).hexdigest()
    return media_root / OPT_META_REL / f"{digest}.json"


def _source_fingerprint(src_path: Path) -> dict:
    stat = src_path.stat()
    return {
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
    }


def _preset_rel_path(rel_name: str, preset_name: str, ext: str) -> Path:
    rel_p = Path(rel_name)
    return OPT_ROOT_REL / preset_name / rel_p.with_suffix(ext)


def _load_meta(meta_path: Path) -> dict | None:
    try:
        if meta_path.is_file():
            return json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return None


def _is_animated(img: Image.Image) -> bool:
    return getattr(img, "is_animated", False) and getattr(img, "n_frames", 1) > 1


def _build_variant_files(
    *,
    src_path: Path,
    rel_name: str,
    src_bytes: bytes,
    base_img: Image.Image,
    has_alpha: bool,
    preset: VariantPreset,
    media_root: Path,
) -> dict:
    resized_img, was_resized = _resize_to_max_width(base_img, preset.max_width)
    src_size = len(src_bytes)
    src_ext = src_path.suffix.lower()
    use_lossless_webp = has_alpha or not preset.allow_lossy

    webp_bytes = _encode_webp_candidate(
        resized_img,
        quality=preset.photo_quality,
        lossless=use_lossless_webp,
    )
    if src_ext == ".png" and not use_lossless_webp:
        lossless_alt = _encode_webp_candidate(resized_img, quality=92, lossless=True)
        if len(lossless_alt) < len(webp_bytes):
            webp_bytes = lossless_alt
            use_lossless_webp = True

    fallback_fmt = "PNG" if has_alpha else preset.fallback_format
    fallback_ext = ".png" if fallback_fmt == "PNG" else ".jpg"
    fallback_bytes = _encode_fallback_candidate(
        resized_img,
        fmt=fallback_fmt,
        quality=preset.photo_quality,
    )

    webp_written = None
    fallback_written = None

    # Quality & bloat guard: discard WebP candidates larger than original master
    if len(webp_bytes) < src_size and (was_resized or src_ext != ".webp" or len(webp_bytes) < src_size):
        webp_rel = _preset_rel_path(rel_name, preset.name, ".webp")
        _atomic_write_bytes(media_root / webp_rel, webp_bytes)
        webp_written = {
            "rel_path": webp_rel.as_posix(),
            "bytes": len(webp_bytes),
            "format": "WEBP",
            "lossless": use_lossless_webp,
        }

    # Keep non-WebP fallback when strictly smaller than original master (and smaller/compatible for non-WebP browsers)
    if len(fallback_bytes) < src_size:
        fb_rel = _preset_rel_path(rel_name, preset.name, fallback_ext)
        _atomic_write_bytes(media_root / fb_rel, fallback_bytes)
        fallback_written = {
            "rel_path": fb_rel.as_posix(),
            "bytes": len(fallback_bytes),
            "format": fallback_fmt,
        }

    return {
        "preset": preset.name,
        "width": resized_img.width,
        "height": resized_img.height,
        "resized": was_resized,
        "webp": webp_written,
        "fallback": fallback_written,
    }


def ensure_optimized_variants(
    rel_name: str,
    *,
    presets: tuple[str, ...] | list[str] = ("card", "detail"),
    force: bool = False,
) -> dict | None:
    """Ensure quality-first WebP/fallback variants exist for `rel_name` without altering the master."""
    if not rel_name:
        return None
    media_root = _media_root()
    if media_root is None:
        return None

    rel_norm = Path(rel_name).as_posix().lstrip("/")
    # Guard against path traversal
    if ".." in Path(rel_norm).parts:
        return None
    src_path = media_root / rel_norm
    if not src_path.is_file():
        return None

    ext = src_path.suffix.lower()
    requested = [p for p in presets if p in PRESETS]
    if not requested:
        return None

    meta_path = _meta_path_for(rel_norm, media_root)
    lock = _get_path_lock(rel_norm)

    with lock:
        fp = _source_fingerprint(src_path)
        existing_meta = _load_meta(meta_path) if not force else None
        if (
            existing_meta
            and existing_meta.get("fingerprint") == fp
            and all(p in (existing_meta.get("variants") or {}) for p in requested)
            and _variants_exist_on_disk(existing_meta.get("variants") or {}, requested, media_root)
        ):
            return existing_meta

        # SVG logos pass through untouched cleanly
        if ext == ".svg":
            meta = {
                "rel_path": rel_norm,
                "fingerprint": fp,
                "original": {
                    "bytes": fp["size"],
                    "format": "SVG",
                    "width": None,
                    "height": None,
                    "is_svg": True,
                    "preserved": True,
                },
                "variants": {
                    p: {
                        "preset": p,
                        "width": None,
                        "height": None,
                        "resized": False,
                        "svg": {"rel_path": rel_norm, "bytes": fp["size"], "format": "SVG"},
                        "webp": None,
                        "fallback": None,
                    }
                    for p in requested
                },
                "status": "svg_passthrough",
            }
            _atomic_write_bytes(meta_path, json.dumps(meta).encode("utf-8"))
            return meta

        if ext not in SAFE_RASTER_EXTS:
            return None

        src_bytes = src_path.read_bytes()
        try:
            with Image.open(BytesIO(src_bytes)) as opened:
                orig_format = (opened.format or ext.lstrip(".")).upper()
                if orig_format not in ALLOWED_FORMATS_STANDARD:
                    return None
                if _is_animated(opened):
                    meta = _handle_animated_source(
                        src_path=src_path,
                        rel_norm=rel_norm,
                        src_bytes=src_bytes,
                        opened=opened,
                        fp=fp,
                        requested=requested,
                        media_root=media_root,
                    )
                    _atomic_write_bytes(meta_path, json.dumps(meta).encode("utf-8"))
                    return meta

                has_alpha = _has_meaningful_alpha(opened)
                normalized = _normalize_colorspace(opened, preserve_alpha=has_alpha)
                orig_w, orig_h = normalized.size
        except Exception:
            return None

        variants = dict((existing_meta or {}).get("variants") or {})
        for preset_name in requested:
            preset = PRESETS[preset_name]
            variants[preset_name] = _build_variant_files(
                src_path=src_path,
                rel_name=rel_norm,
                src_bytes=src_bytes,
                base_img=normalized,
                has_alpha=has_alpha,
                preset=preset,
                media_root=media_root,
            )

        meta = {
            "rel_path": rel_norm,
            "fingerprint": fp,
            "original": {
                "bytes": len(src_bytes),
                "format": orig_format,
                "width": orig_w,
                "height": orig_h,
                "has_alpha": has_alpha,
                "is_svg": False,
                "preserved": True,
            },
            "variants": variants,
            "status": "optimized",
        }
        _atomic_write_bytes(meta_path, json.dumps(meta).encode("utf-8"))
        return meta


def _variants_exist_on_disk(variants: dict, requested: list[str], media_root: Path) -> bool:
    for p in requested:
        entry = variants.get(p)
        if not entry:
            return False
        for key in ("webp", "fallback"):
            item = entry.get(key)
            if item and not (media_root / item["rel_path"]).is_file():
                return False
    return True


def _handle_animated_source(*, src_path, rel_norm, src_bytes, opened, fp, requested, media_root) -> dict:
    # Preserve animated WebP safely without stripping frames or ballooning RAM
    orig_w, orig_h = opened.size
    variants = {}
    frame_count = min(getattr(opened, "n_frames", 1), MAX_ANIMATION_FRAMES)
    if (opened.format or "").upper() == "WEBP" and frame_count > 1:
        for p in requested:
            preset = PRESETS[p]
            # Keep lossless/animated copy bounded only if within width, otherwise serve original
            variants[p] = {
                "preset": p,
                "width": orig_w,
                "height": orig_h,
                "resized": False,
                "webp": None,
                "fallback": None,
                "animated_passthrough": True,
            }
    return {
        "rel_path": rel_norm,
        "fingerprint": fp,
        "original": {
            "bytes": len(src_bytes),
            "format": (opened.format or "WEBP").upper(),
            "width": orig_w,
            "height": orig_h,
            "has_alpha": True,
            "is_animated": True,
            "is_svg": False,
            "preserved": True,
        },
        "variants": variants,
        "status": "animated_passthrough",
    }


def optimize_field_for_context(image_field, context_name: str, *, force: bool = False) -> dict | None:
    if not image_field:
        return None
    rel_name = getattr(image_field, "name", "") or ""
    if not rel_name:
        return None
    presets = CONTEXT_PRESETS.get(context_name, ("card", "detail"))
    return ensure_optimized_variants(rel_name, presets=presets, force=force)


def resolve_variant_urls(image_field, preset_name: str = "card") -> dict:
    """Return URLs and dimensions for `<picture>` rendering, generating cleanly on demand if missing."""
    result = {
        "webp_url": "",
        "fallback_url": "",
        "original_url": "",
        "width": None,
        "height": None,
        "is_svg": False,
    }
    if not image_field:
        return result
    rel_name = getattr(image_field, "name", "") or ""
    if not rel_name:
        return result
    try:
        orig_url = image_field.url
    except Exception:
        orig_url = f"{_media_url()}/{rel_name.lstrip('/')}"
    result["original_url"] = orig_url
    result["fallback_url"] = orig_url

    ext = Path(rel_name).suffix.lower()
    if ext == ".svg":
        result["is_svg"] = True
        return result

    media_url = _media_url()
    meta = ensure_optimized_variants(rel_name, presets=(preset_name,))
    if not meta:
        return result

    orig_info = meta.get("original") or {}
    variant = (meta.get("variants") or {}).get(preset_name) or {}
    result["width"] = variant.get("width") or orig_info.get("width")
    result["height"] = variant.get("height") or orig_info.get("height")

    webp_info = variant.get("webp")
    if webp_info:
        result["webp_url"] = f"{media_url}/{webp_info['rel_path']}"
    fb_info = variant.get("fallback")
    if fb_info:
        result["fallback_url"] = f"{media_url}/{fb_info['rel_path']}"
    return result


def build_responsive_srcset(image_field, preset_names: tuple[str, ...] | list[str]) -> dict:
    """Build WebP and fallback `srcset` strings ordered ascending by variant width."""
    if not image_field:
        return {"webp_srcset": "", "fallback_srcset": "", "fallback_url": "", "width": None, "height": None, "is_svg": False}
    rel_name = getattr(image_field, "name", "") or ""
    if not rel_name:
        return {"webp_srcset": "", "fallback_srcset": "", "fallback_url": "", "width": None, "height": None, "is_svg": False}
    try:
        orig_url = image_field.url
    except Exception:
        orig_url = f"{_media_url()}/{rel_name.lstrip('/')}"

    if Path(rel_name).suffix.lower() == ".svg":
        return {"webp_srcset": "", "fallback_srcset": "", "fallback_url": orig_url, "width": None, "height": None, "is_svg": True}

    meta = ensure_optimized_variants(rel_name, presets=tuple(preset_names))
    if not meta:
        return {"webp_srcset": "", "fallback_srcset": "", "fallback_url": orig_url, "width": None, "height": None, "is_svg": False}

    media_url = _media_url()
    variants = meta.get("variants") or {}
    webp_entries = []
    fb_entries = []
    seen_webp_w = set()
    seen_fb_w = set()
    largest_fb_url = orig_url
    ref_w = (meta.get("original") or {}).get("width")
    ref_h = (meta.get("original") or {}).get("height")

    for p in preset_names:
        v = variants.get(p)
        if not v:
            continue
        w = v.get("width")
        if not w:
            continue
        webp_info = v.get("webp")
        if webp_info and w not in seen_webp_w:
            seen_webp_w.add(w)
            webp_entries.append((w, f"{media_url}/{webp_info['rel_path']} {w}w"))
        fb_info = v.get("fallback")
        if fb_info and w not in seen_fb_w:
            seen_fb_w.add(w)
            fb_url = f"{media_url}/{fb_info['rel_path']}"
            fb_entries.append((w, f"{fb_url} {w}w"))
            largest_fb_url = fb_url

    webp_entries.sort(key=lambda item: item[0])
    fb_entries.sort(key=lambda item: item[0])

    return {
        "webp_srcset": ", ".join(item[1] for item in webp_entries),
        "fallback_srcset": ", ".join(item[1] for item in fb_entries),
        "fallback_url": largest_fb_url,
        "width": ref_w,
        "height": ref_h,
        "is_svg": False,
    }


def get_image_optimization_summary(image_field, *, preset_name: str = "detail") -> dict:
    """Measure real original vs optimized stats for Studio telemetry & comparison previews."""
    empty = {
        "has_image": False,
        "status": "missing",
        "status_label": "No file",
        "original_preserved": False,
        "original_bytes": None,
        "original_size_label": "—",
        "original_dimensions": "—",
        "original_format": "—",
        "original_url": "",
        "optimized_bytes": None,
        "optimized_size_label": "—",
        "optimized_dimensions": "—",
        "optimized_format": "—",
        "optimized_url": "",
        "reduction_percent": None,
        "saved_label": "—",
        "variants": [],
    }
    if not image_field or not getattr(image_field, "name", ""):
        return empty

    rel_name = Path(image_field.name).as_posix().lstrip("/")
    media_root = _media_root()
    if media_root is None:
        return empty
    src_path = media_root / rel_name
    if not src_path.is_file():
        return empty

    meta = ensure_optimized_variants(rel_name, presets=(preset_name,))
    if not meta:
        stat = src_path.stat()
        return {
            **empty,
            "has_image": True,
            "status": "original_only",
            "status_label": "Original kept (optimization unavailable)",
            "original_preserved": True,
            "original_bytes": stat.st_size,
            "original_size_label": _format_bytes(stat.st_size),
            "original_url": getattr(image_field, "url", ""),
        }

    orig = meta.get("original") or {}
    orig_bytes = orig.get("bytes")
    orig_w = orig.get("width")
    orig_h = orig.get("height")
    orig_dims = f"{orig_w} × {orig_h}" if orig_w and orig_h else "Vector (SVG)"

    media_url = _media_url()
    orig_url = getattr(image_field, "url", "") or f"{media_url}/{rel_name}"

    variants_dict = meta.get("variants") or {}
    chosen = variants_dict.get(preset_name) or {}
    chosen_delivery = chosen.get("webp") or chosen.get("fallback") or chosen.get("svg")

    if chosen_delivery:
        opt_bytes = chosen_delivery.get("bytes")
        opt_fmt = chosen_delivery.get("format", orig.get("format", "—"))
        opt_w = chosen.get("width") or orig_w
        opt_h = chosen.get("height") or orig_h
        opt_dims = f"{opt_w} × {opt_h}" if opt_w and opt_h else orig_dims
        opt_url = f"{media_url}/{chosen_delivery['rel_path']}"
        if orig_bytes and opt_bytes is not None and orig_bytes > 0:
            saved = orig_bytes - opt_bytes
            pct = round((saved / orig_bytes) * 100, 1)
        else:
            saved = 0
            pct = 0.0
    else:
        opt_bytes = orig_bytes
        opt_fmt = orig.get("format", "—")
        opt_dims = orig_dims
        opt_url = orig_url
        saved = 0
        pct = 0.0

    variant_rows = []
    for p_name, v in variants_dict.items():
        d = v.get("webp") or v.get("fallback") or v.get("svg")
        if d:
            variant_rows.append({
                "preset": p_name,
                "format": d.get("format"),
                "bytes": d.get("bytes"),
                "size_label": _format_bytes(d.get("bytes")),
                "dimensions": f"{v.get('width')} × {v.get('height')}" if v.get("width") and v.get("height") else "SVG",
                "url": f"{media_url}/{d['rel_path']}",
            })

    status = meta.get("status", "optimized")
    status_label = {
        "optimized": "Quality-first optimized",
        "svg_passthrough": "Safe SVG preserved",
        "animated_passthrough": "Animated asset preserved",
    }.get(status, "Ready")

    return {
        "has_image": True,
        "status": status,
        "status_label": status_label,
        "original_preserved": bool(orig.get("preserved", True)),
        "original_bytes": orig_bytes,
        "original_size_label": _format_bytes(orig_bytes),
        "original_dimensions": orig_dims,
        "original_format": orig.get("format", "—"),
        "original_url": orig_url,
        "optimized_bytes": opt_bytes,
        "optimized_size_label": _format_bytes(opt_bytes),
        "optimized_dimensions": opt_dims,
        "optimized_format": opt_fmt,
        "optimized_url": opt_url,
        "reduction_percent": pct,
        "saved_label": _format_bytes(max(0, saved)),
        "variants": variant_rows,
    }


def _is_rel_name_referenced(rel_norm: str) -> bool:
    from apps.catalog.models import Category, ProductImage
    from apps.cms.models import BusinessSettings
    from apps.promotions.models import PromotionalBanner
    from apps.reviews.models import ReviewImage
    from django.db.models import Q

    return (
        ProductImage.objects.filter(image=rel_norm).exists()
        or Category.objects.filter(image=rel_norm).exists()
        or PromotionalBanner.objects.filter(Q(image=rel_norm) | Q(mobile_image=rel_norm)).exists()
        or ReviewImage.objects.filter(image=rel_norm).exists()
        or BusinessSettings.objects.filter(
            Q(logo=rel_norm)
            | Q(mobile_logo=rel_norm)
            | Q(footer_logo=rel_norm)
            | Q(favicon=rel_norm)
        ).exists()
    )


def delete_media_and_derivatives_sync(rel_name: str, *, storage=None, delete_master: bool = True) -> None:
    """Safely remove master (optional) and all generated derivatives if unreferenced."""
    if not rel_name:
        return
    rel_norm = Path(rel_name).as_posix().lstrip("/")
    if _is_rel_name_referenced(rel_norm):
        return

    media_root = _media_root()
    if media_root is not None:
        rel_p = Path(rel_norm)
        # Remove modern cache/opt/<preset>/ files
        opt_root = media_root / OPT_ROOT_REL
        if opt_root.is_dir():
            for preset_name in PRESETS:
                for ext in (".webp", ".jpg", ".png"):
                    candidate = opt_root / preset_name / rel_p.with_suffix(ext)
                    try:
                        if candidate.is_file():
                            candidate.unlink()
                    except OSError:
                        pass
        # Remove meta sidecar
        meta_path = _meta_path_for(rel_norm, media_root)
        try:
            if meta_path.is_file():
                meta_path.unlink()
        except OSError:
            pass
        # Remove legacy cache/webp/ file
        legacy_webp = media_root / LEGACY_WEBP_REL / rel_p.with_suffix(".webp")
        try:
            if legacy_webp.is_file():
                legacy_webp.unlink()
        except OSError:
            pass

    if delete_master and storage is not None:
        try:
            if storage.exists(rel_norm):
                storage.delete(rel_norm)
        except Exception:
            pass


def schedule_media_cleanup(rel_name: str, *, storage=None, delete_master: bool = True) -> None:
    """Schedule post-commit deletion of an unreferenced master image and its derivatives."""
    if not rel_name:
        return
    transaction.on_commit(
        lambda: delete_media_and_derivatives_sync(rel_name, storage=storage, delete_master=delete_master),
        robust=True,
    )
