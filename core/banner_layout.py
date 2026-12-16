from __future__ import annotations

from copy import deepcopy
import re

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

ALIGN_VALUES = {"left", "center", "right"}
CTA_VARIANTS = {"solid", "outline"}

DEFAULT_LAYOUT_CONFIG = {
    "desktop": {
        "eyebrow": {
            "x": 20.0,
            "y": 28.0,
            "align": "left",
            "font_size": 12,
            "font_weight": 700,
            "line_height": 1.3,
            "max_width": 56,
            "color": "#FFFFFF",
            "shadow_enabled": False,
            "shadow_opacity": 45,
        },
        "heading": {
            "x": 28.0,
            "y": 46.0,
            "align": "left",
            "font_size": 52,
            "font_weight": 800,
            "line_height": 1.06,
            "max_width": 54,
            "color": "#FFFFFF",
            "shadow_enabled": False,
            "shadow_opacity": 45,
        },
        "description": {
            "x": 28.0,
            "y": 63.0,
            "align": "left",
            "font_size": 17,
            "font_weight": 400,
            "line_height": 1.5,
            "max_width": 46,
            "color": "#FFFFFF",
            "shadow_enabled": False,
            "shadow_opacity": 45,
        },
        "cta": {
            "x": 18.0,
            "y": 80.0,
            "align": "center",
            "font_size": 15,
            "font_weight": 600,
            "bg_color": "#FF6B35",
            "text_color": "#FFFFFF",
            "border_radius": 999,
            "padding_x": 24,
            "padding_y": 12,
            "border_enabled": False,
            "border_color": "#FFFFFF",
            "show_arrow": True,
            "variant": "solid",
        },
    },
    "mobile": {
        "eyebrow": {
            "x": 50.0,
            "y": 24.0,
            "align": "center",
            "font_size": 11,
            "font_weight": 700,
            "line_height": 1.3,
            "max_width": 86,
            "color": "#FFFFFF",
            "shadow_enabled": False,
            "shadow_opacity": 45,
        },
        "heading": {
            "x": 50.0,
            "y": 42.0,
            "align": "center",
            "font_size": 32,
            "font_weight": 800,
            "line_height": 1.08,
            "max_width": 88,
            "color": "#FFFFFF",
            "shadow_enabled": False,
            "shadow_opacity": 45,
        },
        "description": {
            "x": 50.0,
            "y": 60.0,
            "align": "center",
            "font_size": 15,
            "font_weight": 400,
            "line_height": 1.45,
            "max_width": 86,
            "color": "#FFFFFF",
            "shadow_enabled": False,
            "shadow_opacity": 45,
        },
        "cta": {
            "x": 50.0,
            "y": 80.0,
            "align": "center",
            "font_size": 14,
            "font_weight": 600,
            "bg_color": "#FF6B35",
            "text_color": "#FFFFFF",
            "border_radius": 999,
            "padding_x": 22,
            "padding_y": 11,
            "border_enabled": False,
            "border_color": "#FFFFFF",
            "show_arrow": True,
            "variant": "solid",
        },
    },
}


def _clamp_float(value, low: float, high: float, default: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if not (num == num):  # NaN guard
        return default
    return round(max(low, min(high, num)), 2)


def _clamp_int(value, low: int, high: int, default: int) -> int:
    try:
        num = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, num))


def _clean_hex(value, default: str) -> str:
    val = str(value or "").strip().upper()
    if HEX_COLOR_RE.fullmatch(val):
        return val
    return default


def _legacy_seed_from_banner(banner) -> dict:
    seeded = deepcopy(DEFAULT_LAYOUT_CONFIG)
    align = getattr(banner, "text_alignment", "left") or "left"
    if align not in ALIGN_VALUES:
        align = "left"
    desktop_x = {"left": 24.0, "center": 50.0, "right": 76.0}[align]

    text_color = _clean_hex(getattr(banner, "text_color", "#FFFFFF"), "#FFFFFF")
    for layer in ("eyebrow", "heading", "description"):
        seeded["desktop"][layer]["x"] = desktop_x
        seeded["desktop"][layer]["align"] = align
        seeded["desktop"][layer]["color"] = text_color
        seeded["mobile"][layer]["color"] = text_color

    cta_style = getattr(banner, "cta_style", "accent") or "accent"
    cta_map = {
        "accent": ("#FF6B35", "#FFFFFF", False, "solid"),
        "dark": ("#171717", "#FFFFFF", False, "solid"),
        "light": ("#FFFFFF", "#171717", False, "solid"),
        "outline": ("#FFFFFF", "#FFFFFF", True, "outline"),
    }
    bg, fg, border_on, variant = cta_map.get(cta_style, cta_map["accent"])
    for bp in ("desktop", "mobile"):
        seeded[bp]["cta"]["bg_color"] = bg
        seeded[bp]["cta"]["text_color"] = fg
        seeded[bp]["cta"]["border_enabled"] = border_on
        seeded[bp]["cta"]["border_color"] = fg
        seeded[bp]["cta"]["variant"] = variant
    seeded["desktop"]["cta"]["x"] = desktop_x
    return seeded


def sanitize_layout_config(raw_config, *, banner=None) -> dict:
    """Validate and normalize interactive layout configuration for desktop & mobile."""
    base = _legacy_seed_from_banner(banner) if banner is not None else deepcopy(DEFAULT_LAYOUT_CONFIG)
    if not isinstance(raw_config, dict):
        return base

    result = {}
    for bp in ("desktop", "mobile"):
        bp_base = base[bp]
        bp_raw = raw_config.get(bp) if isinstance(raw_config.get(bp), dict) else {}
        bp_out = {}

        for layer in ("eyebrow", "heading", "description"):
            l_base = bp_base[layer]
            l_raw = bp_raw.get(layer) if isinstance(bp_raw.get(layer), dict) else {}
            align = str(l_raw.get("align") or l_base["align"]).lower()
            if align not in ALIGN_VALUES:
                align = l_base["align"]
            bp_out[layer] = {
                "x": _clamp_float(l_raw.get("x"), 0.0, 100.0, l_base["x"]),
                "y": _clamp_float(l_raw.get("y"), 0.0, 100.0, l_base["y"]),
                "align": align,
                "font_size": _clamp_int(l_raw.get("font_size"), 10, 96, l_base["font_size"]),
                "font_weight": _clamp_int(l_raw.get("font_weight"), 300, 900, l_base["font_weight"]),
                "line_height": _clamp_float(l_raw.get("line_height"), 0.9, 2.4, l_base["line_height"]),
                "max_width": _clamp_int(l_raw.get("max_width"), 15, 100, l_base["max_width"]),
                "color": _clean_hex(l_raw.get("color"), l_base["color"]),
                "shadow_enabled": bool(l_raw.get("shadow_enabled", l_base["shadow_enabled"])),
                "shadow_opacity": _clamp_int(l_raw.get("shadow_opacity"), 0, 100, l_base["shadow_opacity"]),
            }

        c_base = bp_base["cta"]
        c_raw = bp_raw.get("cta") if isinstance(bp_raw.get("cta"), dict) else {}
        c_align = str(c_raw.get("align") or c_base["align"]).lower()
        if c_align not in ALIGN_VALUES:
            c_align = c_base["align"]
        c_variant = str(c_raw.get("variant") or c_base["variant"]).lower()
        if c_variant not in CTA_VARIANTS:
            c_variant = c_base["variant"]
        bp_out["cta"] = {
            "x": _clamp_float(c_raw.get("x"), 0.0, 100.0, c_base["x"]),
            "y": _clamp_float(c_raw.get("y"), 0.0, 100.0, c_base["y"]),
            "align": c_align,
            "font_size": _clamp_int(c_raw.get("font_size"), 11, 32, c_base["font_size"]),
            "font_weight": _clamp_int(c_raw.get("font_weight"), 400, 800, c_base["font_weight"]),
            "bg_color": _clean_hex(c_raw.get("bg_color"), c_base["bg_color"]),
            "text_color": _clean_hex(c_raw.get("text_color"), c_base["text_color"]),
            "border_radius": _clamp_int(c_raw.get("border_radius"), 0, 999, c_base["border_radius"]),
            "padding_x": _clamp_int(c_raw.get("padding_x"), 8, 56, c_base["padding_x"]),
            "padding_y": _clamp_int(c_raw.get("padding_y"), 4, 32, c_base["padding_y"]),
            "border_enabled": bool(c_raw.get("border_enabled", c_base["border_enabled"])),
            "border_color": _clean_hex(c_raw.get("border_color"), c_base["border_color"]),
            "show_arrow": bool(c_raw.get("show_arrow", c_base["show_arrow"])),
            "variant": c_variant,
        }
        result[bp] = bp_out
    return result


def build_layer_inline_style(layer_name: str, desktop_cfg: dict, mobile_cfg: dict) -> str:
    """Build safe CSS variable string applied consistently in Studio & Storefront."""
    d = desktop_cfg[layer_name]
    m = mobile_cfg[layer_name]

    if layer_name == "cta":
        d_bg = "transparent" if d["variant"] == "outline" else d["bg_color"]
        m_bg = "transparent" if m["variant"] == "outline" else m["bg_color"]
        d_border = f"1px solid {d['border_color']}" if (d["border_enabled"] or d["variant"] == "outline") else "1px solid transparent"
        m_border = f"1px solid {m['border_color']}" if (m["border_enabled"] or m["variant"] == "outline") else "1px solid transparent"
        return (
            f"--dx:{d['x']}%;--dy:{d['y']}%;--d-fs:{d['font_size']}px;--d-fw:{d['font_weight']};"
            f"--d-bg:{d_bg};--d-fg:{d['text_color']};--d-rad:{d['border_radius']}px;"
            f"--d-px:{d['padding_x']}px;--d-py:{d['padding_y']}px;--d-bd:{d_border};"
            f"--mx:{m['x']}%;--my:{m['y']}%;--m-fs:{m['font_size']}px;--m-fw:{m['font_weight']};"
            f"--m-bg:{m_bg};--m-fg:{m['text_color']};--m-rad:{m['border_radius']}px;"
            f"--m-px:{m['padding_x']}px;--m-py:{m['padding_y']}px;--m-bd:{m_border};"
        )

    d_sh = f"0 2px 14px rgba(0,0,0,{d['shadow_opacity']/100:.2f})" if d["shadow_enabled"] and d["shadow_opacity"] > 0 else "none"
    m_sh = f"0 2px 14px rgba(0,0,0,{m['shadow_opacity']/100:.2f})" if m["shadow_enabled"] and m["shadow_opacity"] > 0 else "none"
    return (
        f"--dx:{d['x']}%;--dy:{d['y']}%;--d-align:{d['align']};"
        f"--d-fs:{d['font_size']}px;--d-fw:{d['font_weight']};--d-lh:{d['line_height']};"
        f"--d-mw:{d['max_width']}%;--d-fg:{d['color']};--d-sh:{d_sh};"
        f"--mx:{m['x']}%;--my:{m['y']}%;--m-align:{m['align']};"
        f"--m-fs:{m['font_size']}px;--m-fw:{m['font_weight']};--m-lh:{m['line_height']};"
        f"--m-mw:{m['max_width']}%;--m-fg:{m['color']};--m-sh:{m_sh};"
    )
