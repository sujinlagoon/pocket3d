from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
from io import BytesIO
import json
import logging
import os
from pathlib import Path
import re
import tempfile
import threading
import time
import xml.etree.ElementTree as ET

from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction

# Safety guards tuned for low-memory (1 GB RAM / 1 vCPU) VPS operation
MAX_IMAGE_PIXELS = 40_000_000
MAX_IMAGE_DIMENSION = 10_000
MAX_OPTIMIZE_PIXELS = 16_000_000
MAX_OPTIMIZE_BYTES = 5 * 1024 * 1024
CACHE_VERSION = 2
CACHE_GRACE_SECONDS = 24 * 60 * 60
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
LEGACY_WEBP_REL = Path("cache") / "webp"  # old files retained for rollback
OPT_V2_REL = OPT_ROOT_REL / "v2"

logger = logging.getLogger(__name__)
_ENCODE_LOCK = threading.Lock()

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
    "hero_desktop": ("thumb", "hero_desktop", "card"),
    "hero_mobile": ("hero_mobile",),
    "banner": ("thumb", "hero_desktop", "card"),
    "review": ("thumb", "review"),
    "logo": ("logo",),
}


@contextmanager
def _optimization_lock(media_root: Path, *, wait: bool = False):
    """One encoder across all local app workers, including Windows development.

    GET requests never acquire this lock. Upload callbacks skip when busy;
    the manual backfill command can wait for up to 60 seconds.
    """
    deadline = time.monotonic() + (60 if wait else 0)
    acquired = _ENCODE_LOCK.acquire(timeout=60) if wait else _ENCODE_LOCK.acquire(blocking=False)
    if not acquired:
        yield False
        return
    fd = None
    locked = False
    try:
        try:
            # Newly created public cache ancestors must be traversable. Do not
            # change existing media-root permissions or any existing ACLs.
            for public_dir in (media_root / "cache", media_root / OPT_ROOT_REL):
                try:
                    public_dir.mkdir(mode=0o755)
                except FileExistsError:
                    pass
                else:
                    if os.name != "nt":
                        public_dir.chmod(0o755)
            lock_path = media_root / OPT_META_REL / ".encode-v2.lock"
            lock_path.parent.mkdir(mode=0o700, exist_ok=True)
            fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
            # msvcrt locks one byte; never remove or replace the lock file.
            if os.fstat(fd).st_size == 0:
                os.write(fd, b"0")
            while True:
                try:
                    if os.name == "nt":
                        import msvcrt
                        os.lseek(fd, 0, os.SEEK_SET)
                        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    locked = True
                    break
                except OSError:
                    if not wait or time.monotonic() >= deadline:
                        break
                    time.sleep(0.1)
        except OSError:
            logger.warning("Image optimization lock unavailable", exc_info=True)
        yield locked
    finally:
        if fd is not None:
            # Closing the descriptor releases the OS lock, even after an exception.
            os.close(fd)
        _ENCODE_LOCK.release()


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
    ImageOps.exif_transpose(img, in_place=True)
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
    # Avoid a second full-resolution pixel buffer and strip metadata before encoding.
    img.info.clear()
    return img


def _resize_to_max_width(img: Image.Image, max_width: int | None) -> tuple[Image.Image, bool]:
    # Bound both axes (including very tall photos); preserve aspect and never upscale.
    if not max_width or max(img.size) <= max_width:
        return img, False
    ratio = max_width / max(img.size)
    dims = tuple(max(1, round(n * ratio)) for n in img.size)
    return img.resize(dims, Image.Resampling.LANCZOS), True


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


def _source_digest(rel_name: str) -> str:
    return hashlib.sha256(rel_name.encode("utf-8")).hexdigest()


def _meta_path_for(rel_name: str, media_root: Path) -> Path:
    return media_root / OPT_META_REL / f"v2-{_source_digest(rel_name)}.json"


def _source_fingerprint(src_path: Path) -> dict:
    stat = src_path.stat()
    return {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns, "ctime_ns": stat.st_ctime_ns}


def _source_location(rel_name: str, media_root: Path):
    """Accept only relative master paths contained by MEDIA_ROOT."""
    rel_norm = str(rel_name or "").replace("\\", "/")
    if not rel_norm or rel_norm.startswith("/") or ":" in rel_norm:
        return None
    parts = rel_norm.split("/")
    if any(part in ("", ".", "..") for part in parts) or parts[0].lower() == "cache":
        return None
    src_path = media_root / rel_norm
    try:
        src_path.resolve().relative_to(media_root.resolve())
    except (ValueError, OSError, RuntimeError):
        return None
    return rel_norm, src_path


def _generation(fp: dict) -> str:
    return hashlib.sha256(json.dumps(fp, sort_keys=True).encode("ascii")).hexdigest()[:24]


def _variant_directory(rel_name: str) -> Path:
    return OPT_V2_REL / _source_digest(rel_name)


def _preset_rel_path(rel_name: str, preset_name: str, fp: dict) -> Path:
    return _variant_directory(rel_name) / f"{_generation(fp)}-{preset_name}.webp"


def _load_meta(meta_path: Path) -> dict | None:
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        return meta if isinstance(meta, dict) else None
    except (OSError, ValueError, UnicodeError):
        return None


def _requested_presets(presets):
    return list(dict.fromkeys(p for p in presets if p in PRESETS))


def _read_current_meta(rel_name: str, src_path: Path, media_root: Path) -> dict | None:
    """Read valid entries only; no locks, encodes, creation or modification on GET."""
    fp = _source_fingerprint(src_path)
    meta = _load_meta(_meta_path_for(rel_name, media_root))
    if not meta or meta.get("version") != CACHE_VERSION or meta.get("rel_path") != rel_name or meta.get("fingerprint") != fp:
        return None
    variants = meta.get("variants")
    if not isinstance(variants, dict) or not isinstance(meta.get("original"), dict):
        return None
    valid = {}
    for name, item in variants.items():
        if name not in PRESETS or not isinstance(item, dict) or item.get("preset") != name:
            continue
        webp = item.get("webp")
        if webp is not None:
            expected = _preset_rel_path(rel_name, name, fp)
            if not isinstance(webp, dict) or webp.get("rel_path") != expected.as_posix():
                continue
            try:
                if not (media_root / expected).is_file() or (media_root / expected).stat().st_size != webp.get("bytes"):
                    continue
            except OSError:
                continue
        # v2 keeps the original as fallback, rather than duplicate PNG/JPEG copies.
        if item.get("fallback") is not None:
            continue
        if item.get("svg") is not None and (
            not isinstance(item["svg"], dict) or item["svg"].get("rel_path") != rel_name
        ):
            continue
        valid[name] = item
    return {**meta, "variants": valid}


def get_cached_variants(rel_name: str) -> dict | None:
    media_root = _media_root()
    if media_root is None:
        return None
    location = _source_location(rel_name, media_root)
    if location is None:
        return None
    try:
        return _read_current_meta(*location, media_root)
    except OSError:
        return None


def variants_are_ready(rel_name: str, presets) -> bool:
    meta = get_cached_variants(rel_name)
    requested = _requested_presets(presets)
    return bool(meta and requested and all(p in meta["variants"] for p in requested))


def _is_animated(img: Image.Image) -> bool:
    return bool(getattr(img, "is_animated", False))


def _original_variant(preset_name, width, height):
    return {"preset": preset_name, "width": width, "height": height,
            "resized": False, "webp": None, "fallback": None}


def _build_variant_files(*, rel_name, fp, base_img, has_alpha, preset, media_root, remaining):
    # The full-resolution original is always used for zoom.
    if preset.name == "zoom" or remaining <= 0:
        return _original_variant(preset.name, *base_img.size)
    resized_img, was_resized = _resize_to_max_width(base_img, preset.max_width)
    try:
        lossless = has_alpha or not preset.allow_lossy or Path(rel_name).suffix.lower() == ".png"
        entry = _original_variant(preset.name, *base_img.size)
        webp_bytes = _encode_webp_candidate(resized_img, quality=preset.photo_quality, lossless=lossless)
        # One delivery copy, and never larger than its original or total source budget.
        if len(webp_bytes) >= fp["size"] or len(webp_bytes) > remaining:
            return entry
        path = _preset_rel_path(rel_name, preset.name, fp)
        # These two directories contain public delivery assets only. Preserve
        # Nginx traversal even when Gunicorn has a restrictive process umask.
        for public_dir in (media_root / OPT_V2_REL, media_root / _variant_directory(rel_name)):
            try:
                public_dir.mkdir(mode=0o755)
            except FileExistsError:
                pass
            else:
                if os.name != "nt":
                    public_dir.chmod(0o755)
        _atomic_write_bytes(media_root / path, webp_bytes)
        return {
            **entry, "width": resized_img.width, "height": resized_img.height,
            "resized": was_resized,
            "webp": {"rel_path": path.as_posix(), "bytes": len(webp_bytes), "format": "WEBP", "lossless": lossless},
        }
    finally:
        if resized_img is not base_img:
            resized_img.close()


def _prune_old_generations(rel_name, fp, media_root):
    """Only remove superseded v2 files after a grace period; never touch old caches/masters."""
    directory = media_root / _variant_directory(rel_name)
    if not directory.is_dir() or directory.is_symlink():
        return
    prefix = _generation(fp) + "-"
    cutoff = time.time() - CACHE_GRACE_SECONDS
    for candidate in directory.iterdir():
        if candidate.name.startswith(prefix) or not re.fullmatch(r"[0-9a-f]{24}-[a-z_]+\.webp", candidate.name):
            continue
        try:
            if not candidate.is_symlink() and candidate.is_file() and candidate.stat().st_mtime < cutoff:
                candidate.unlink()
        except OSError:
            pass


def _ensure_locked(rel_name, src_path, media_root, requested, force):
    fp = _source_fingerprint(src_path)
    existing = _read_current_meta(rel_name, src_path, media_root)
    variants = dict(existing["variants"]) if existing else {}
    pending = requested if force else [p for p in requested if p not in variants]
    if not pending:
        return existing
    # A force rebuild is scoped to the requested presets, without mixing generations.
    for p in pending:
        variants.pop(p, None)
    ext = src_path.suffix.lower()
    status = "optimized"
    if ext == ".svg":
        original = {"bytes": fp["size"], "format": "SVG", "is_svg": True,
                    "width": None, "height": None, "preserved": True}
        status = "svg_passthrough"
        for p in pending:
            variants[p] = {**_original_variant(p, None, None),
                           "svg": {"rel_path": rel_name, "bytes": fp["size"], "format": "SVG"}}
    elif ext not in SAFE_RASTER_EXTS:
        return None
    else:
        # Avoid reading or decoding oversized files solely for optimization.
        if fp["size"] > MAX_OPTIMIZE_BYTES:
            original = {"bytes": fp["size"], "format": ext.lstrip(".").upper(),
                        "width": None, "height": None, "is_svg": False, "preserved": True}
            status = "size_limit_passthrough"
            for p in pending:
                variants[p] = _original_variant(p, None, None)
        else:
            with Image.open(src_path) as opened:
                fmt = (opened.format or "").upper()
                if fmt not in ALLOWED_FORMATS_STANDARD:
                    return None
                width, height = opened.size
                original = {"bytes": fp["size"], "format": fmt, "width": width,
                            "height": height, "is_svg": False, "preserved": True}
                if _is_animated(opened):
                    status = "animated_passthrough"
                    original["is_animated"] = True
                elif width * height > MAX_OPTIMIZE_PIXELS or max(width, height) > MAX_IMAGE_DIMENSION:
                    status = "size_limit_passthrough"
                if status != "optimized":
                    for p in pending:
                        variants[p] = _original_variant(p, width, height)
                else:
                    has_alpha = _has_meaningful_alpha(opened)
                    normalized = _normalize_colorspace(opened, preserve_alpha=has_alpha)
                    try:
                        original.update(width=normalized.width, height=normalized.height, has_alpha=has_alpha)
                        remaining = max(0, fp["size"] - sum(
                            entry["webp"]["bytes"] for entry in variants.values() if entry.get("webp")
                        ))
                        for name in pending:
                            entry = _build_variant_files(
                                rel_name=rel_name, fp=fp, base_img=normalized, has_alpha=has_alpha,
                                preset=PRESETS[name], media_root=media_root, remaining=remaining,
                            )
                            variants[name] = entry
                            if entry["webp"]:
                                remaining -= entry["webp"]["bytes"]
                    finally:
                        if normalized is not opened:
                            normalized.close()
    # Never publish derivatives under a fingerprint from a replaced/deleted master.
    if _source_fingerprint(src_path) != fp:
        return None
    meta = {"version": CACHE_VERSION, "rel_path": rel_name, "fingerprint": fp,
            "original": original, "variants": variants, "status": status}
    _atomic_write_bytes(_meta_path_for(rel_name, media_root), json.dumps(meta).encode("utf-8"))
    try:
        _prune_old_generations(rel_name, fp, media_root)
    except OSError:
        pass
    return meta


def ensure_optimized_variants(rel_name: str, *, presets=("card", "detail"), force=False, wait=False) -> dict | None:
    """Explicit write path for uploads and backfill only; never alters the master."""
    media_root = _media_root()
    if media_root is None:
        return None
    location = _source_location(rel_name, media_root)
    requested = _requested_presets(presets)
    if location is None or not requested:
        return None
    rel_norm, src_path = location
    try:
        if not src_path.is_file():
            return None
        if not force:
            existing = _read_current_meta(rel_norm, src_path, media_root)
            if existing and all(p in existing["variants"] for p in requested):
                return existing
        with _optimization_lock(media_root, wait=wait) as acquired:
            if not acquired:
                return None
            return _ensure_locked(rel_norm, src_path, media_root, requested, force)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, MemoryError):
        logger.warning("Image optimization unavailable; serving original: %s", rel_norm, exc_info=True)
        return None


def optimize_field_for_context(image_field, context_name: str, *, force: bool = False) -> dict | None:
    if not image_field:
        return None
    rel_name = getattr(image_field, "name", "") or ""
    if not rel_name:
        return None
    presets = CONTEXT_PRESETS.get(context_name, ("card", "detail"))
    return ensure_optimized_variants(rel_name, presets=presets, force=force)


def resolve_variant_urls(image_field, preset_name: str = "card") -> dict:
    """Read cached variants; use the original on any cache miss."""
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
    meta = get_cached_variants(rel_name)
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

    meta = get_cached_variants(rel_name)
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

    # Never force a small thumbnail on a large viewport when the larger
    # delivery preset has no derivative. Use the high-quality original instead.
    display_presets = [PRESETS[p] for p in preset_names if p in PRESETS and PRESETS[p].max_width]
    if display_presets and ref_w and ref_h and webp_entries:
        largest_edge = max(p.max_width for p in display_presets)
        required_width = max(1, round(ref_w * min(1, largest_edge / max(ref_w, ref_h))))
        if max(w for w, _ in webp_entries) < required_width:
            webp_entries.clear()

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

    media_root = _media_root()
    if media_root is None:
        return empty
    location = _source_location(image_field.name, media_root)
    if location is None:
        return empty
    rel_name, src_path = location
    if not src_path.is_file():
        return empty

    meta = get_cached_variants(rel_name)
    if not meta or preset_name not in meta["variants"]:
        try:
            stat = src_path.stat()
        except OSError:
            return empty
        original_url = getattr(image_field, "url", "") or f"{_media_url()}/{rel_name}"
        return {
            **empty,
            "has_image": True,
            "status": "original_only",
            "status_label": "Original kept (optimized variant not ready)",
            "original_preserved": True,
            "original_bytes": stat.st_size,
            "original_size_label": _format_bytes(stat.st_size),
            "original_url": original_url,
            "optimized_url": original_url,
            "optimized_format": "Original (not optimized)",
            "optimized_bytes": stat.st_size,
            "optimized_size_label": _format_bytes(stat.st_size),
            "reduction_percent": 0.0,
            "saved_label": _format_bytes(0),
        }

    orig = meta.get("original") or {}
    orig_bytes = orig.get("bytes")
    orig_w = orig.get("width")
    orig_h = orig.get("height")
    orig_dims = f"{orig_w} × {orig_h}" if orig_w and orig_h else ("Vector (SVG)" if orig.get("is_svg") else "—")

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
    if status == "optimized" and not chosen_delivery:
        status = "original_only"
    status_label = {
        "optimized": "Quality-first optimized",
        "svg_passthrough": "Safe SVG preserved",
        "animated_passthrough": "Animated asset preserved",
        "size_limit_passthrough": "Large original preserved (optimization limit)",
        "original_only": "Original kept (no smaller derivative)",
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
    media_root = _media_root()
    if media_root is None:
        return
    location = _source_location(rel_name, media_root)
    if location is None:
        return
    rel_norm, _ = location
    if _is_rel_name_referenced(rel_norm):
        return
    # Old cache paths used shared stems and cannot be safely attributed.
    # Delete only v2 derivatives belonging to this exact master identity.
    with _optimization_lock(media_root) as acquired:
        if acquired:
            if _is_rel_name_referenced(rel_norm):
                return
            directory = media_root / _variant_directory(rel_norm)
            if directory.is_dir() and not directory.is_symlink():
                for candidate in directory.iterdir():
                    if re.fullmatch(r"[0-9a-f]{24}-[a-z_]+\.webp", candidate.name) and not candidate.is_symlink():
                        try:
                            candidate.unlink()
                        except OSError:
                            pass
                try:
                    directory.rmdir()
                except OSError:
                    pass
            try:
                _meta_path_for(rel_norm, media_root).unlink(missing_ok=True)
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
