"use strict";

document.addEventListener("DOMContentLoaded", () => {
    const editor = document.getElementById("banner-hero-studio-editor");
    const layoutInput = document.getElementById("id_layout_config");
    const initScript = document.getElementById("hero-initial-layout-data");
    const defaultScript = document.getElementById("hero-default-layout-data");

    if (!editor || !layoutInput || !initScript || !defaultScript) {
        return;
    }

    const deepClone = (obj) => JSON.parse(JSON.stringify(obj));
    const DEFAULT_CFG = JSON.parse(defaultScript.textContent);
    let state = JSON.parse(initScript.textContent);

    let activeViewport = "desktop"; // "desktop" | "mobile"
    let editorMode = "edit"; // "edit" | "clean"
    let selectedLayer = "heading"; // "eyebrow" | "heading" | "description" | "group" | "cta"

    // Canvas elements
    const workspace = document.getElementById("studio-editor-workspace");
    const expandBackdrop = document.getElementById("studio-editor-backdrop");
    const expandBtn = document.getElementById("hero-editor-expand-btn");
    const frame = document.getElementById("studio-hero-preview-frame");
    const previewImg = document.getElementById("studio-hero-preview-img");
    const emptyMsg = document.getElementById("studio-hero-preview-empty");
    const scrim = document.getElementById("studio-hero-preview-scrim");
    const guideV = document.getElementById("studio-guide-v");
    const guideH = document.getElementById("studio-guide-h");

    const canvasLayers = {
        eyebrow: document.getElementById("canvas-layer-eyebrow"),
        heading: document.getElementById("canvas-layer-heading"),
        description: document.getElementById("canvas-layer-description"),
        cta: document.getElementById("canvas-layer-cta"),
    };

    // Form fields
    const fields = {
        showTextContent: document.getElementById("id_show_text_content"),
        showEyebrow: document.getElementById("id_show_eyebrow"),
        showHeading: document.getElementById("id_show_heading"),
        showDescription: document.getElementById("id_show_description"),
        showCta: document.getElementById("id_show_cta"),
        makeClickable: document.getElementById("id_make_banner_clickable"),
        overlayEnabled: document.getElementById("id_overlay_enabled"),
        overlayMode: document.getElementById("id_overlay_mode"),
        overlayDir: document.getElementById("id_overlay_gradient_direction"),
        overlayColor: document.getElementById("id_overlay_color"),
        overlayOpacity: document.getElementById("id_overlay_opacity"),
        eyebrow: document.getElementById("id_eyebrow"),
        heading: document.getElementById("id_heading"),
        description: document.getElementById("id_description"),
        ctaText: document.getElementById("id_cta_text"),
        ctaUrl: document.getElementById("id_cta_url"),
        destUrl: document.getElementById("id_destination_url"),
        desktopFile: document.getElementById("id_image"),
        mobileFile: document.getElementById("id_mobile_image"),
    };

    // Inspector controls
    const insp = {
        label: document.getElementById("insp-active-layer-label"),
        posXRange: document.getElementById("insp-pos-x-range"),
        posXNum: document.getElementById("insp-pos-x-num"),
        posYRange: document.getElementById("insp-pos-y-range"),
        posYNum: document.getElementById("insp-pos-y-num"),
        textGroupPanel: document.getElementById("insp-text-style-group"),
        ctaGroupPanel: document.getElementById("insp-cta-style-group"),
        textAlign: document.getElementById("insp-text-align"),
        textFontSize: document.getElementById("insp-text-font-size"),
        textFontWeight: document.getElementById("insp-text-font-weight"),
        textLineHeight: document.getElementById("insp-text-line-height"),
        textMaxWidth: document.getElementById("insp-text-max-width"),
        textColor: document.getElementById("insp-text-color"),
        textShadowEnabled: document.getElementById("insp-text-shadow"),
        textShadowOpacity: document.getElementById("insp-text-shadow-opacity"),
        ctaVariant: document.getElementById("insp-cta-variant"),
        ctaBgColor: document.getElementById("insp-cta-bg-color"),
        ctaTextColor: document.getElementById("insp-cta-text-color"),
        ctaFontSize: document.getElementById("insp-cta-font-size"),
        ctaRadius: document.getElementById("insp-cta-radius"),
        ctaPadX: document.getElementById("insp-cta-pad-x"),
        ctaPadY: document.getElementById("insp-cta-pad-y"),
        ctaBorderEnabled: document.getElementById("insp-cta-border"),
        ctaBorderColor: document.getElementById("insp-cta-border-color"),
        ctaShowArrow: document.getElementById("insp-cta-arrow"),
    };

    let desktopSrc = previewImg?.getAttribute("data-desktop-src") || "";
    let mobileSrc = previewImg?.getAttribute("data-mobile-src") || "";

    function persistState() {
        layoutInput.value = JSON.stringify(state);
    }

    function clamp(val, min, max) {
        return Math.max(min, Math.min(max, val));
    }

    function hexToRgba(hex, opacityPct) {
        const clean = (hex || "#171717").replace("#", "");
        if (clean.length !== 6) return "rgba(23,23,23,0)";
        const r = parseInt(clean.slice(0, 2), 16) || 0;
        const g = parseInt(clean.slice(2, 4), 16) || 0;
        const b = parseInt(clean.slice(4, 6), 16) || 0;
        const a = clamp((Number(opacityPct) || 0) / 100, 0, 1);
        return { r, g, b, rgba: `rgba(${r}, ${g}, ${b}, ${a.toFixed(2)})` };
    }

    function isLayerVisible(name) {
        if (name === "cta") {
            const text = (fields.ctaText?.value || "").trim();
            return Boolean(fields.showCta?.checked && text.length > 0);
        }
        if (!fields.showTextContent?.checked) return false;
        if (name === "eyebrow") {
            return Boolean(fields.showEyebrow?.checked && (fields.eyebrow?.value || "").trim().length > 0);
        }
        if (name === "heading") {
            return Boolean(fields.showHeading?.checked && (fields.heading?.value || "").trim().length > 0);
        }
        if (name === "description") {
            return Boolean(fields.showDescription?.checked && (fields.description?.value || "").trim().length > 0);
        }
        return false;
    }

    function getScaleRatio() {
        if (!frame) return 1;
        const width = frame.getBoundingClientRect().width || (activeViewport === "mobile" ? 310 : 600);
        const refWidth = activeViewport === "mobile" ? 390 : 1280;
        return clamp(width / refWidth, 0.25, 1.35);
    }

    function syncPreviewMedia() {
        if (!previewImg || !frame) return;
        const chosen = activeViewport === "mobile" ? (mobileSrc || desktopSrc) : desktopSrc;
        frame.classList.toggle("is-mobile", activeViewport === "mobile");
        if (chosen) {
            previewImg.src = chosen;
            previewImg.hidden = false;
            if (emptyMsg) emptyMsg.hidden = true;
        } else {
            previewImg.hidden = true;
            if (emptyMsg) emptyMsg.hidden = false;
        }
    }

    function renderOverlay() {
        if (!scrim) return;
        const enabled = Boolean(fields.overlayEnabled?.checked);
        const opacity = clamp(Number(fields.overlayOpacity?.value) || 0, 0, 100);
        const gradientDirRow = document.getElementById("banner-overlay-gradient-row");
        const mode = fields.overlayMode?.value || "solid";
        if (gradientDirRow) {
            gradientDirRow.hidden = mode !== "gradient";
        }
        if (!enabled || opacity <= 0) {
            scrim.hidden = true;
            scrim.style.background = "none";
            return;
        }
        scrim.hidden = false;
        const { r, g, b, rgba } = hexToRgba(fields.overlayColor?.value, opacity);
        if (mode === "gradient") {
            const dir = fields.overlayDir?.value || "to right";
            scrim.style.background = `linear-gradient(${dir}, ${rgba} 0%, rgba(${r}, ${g}, ${b}, 0.00) 100%)`;
        } else {
            scrim.style.background = rgba;
        }
    }

    function renderCanvas() {
        const cfg = state[activeViewport];
        const scale = getScaleRatio();

        if (frame) {
            frame.classList.toggle("is-clean-mode", editorMode === "clean");
        }

        // Toggle sub-visibility disabled visual cue when master Show Text Content is off
        const textChildrenWrap = document.getElementById("text-sub-visibility-wrap");
        if (textChildrenWrap && fields.showTextContent) {
            textChildrenWrap.style.opacity = fields.showTextContent.checked ? "1" : "0.45";
        }

        const textValues = {
            eyebrow: (fields.eyebrow?.value || "").trim(),
            heading: (fields.heading?.value || "").trim(),
            description: (fields.description?.value || "").trim(),
        };

        ["eyebrow", "heading", "description"].forEach((name) => {
            const el = canvasLayers[name];
            if (!el) return;
            const visible = isLayerVisible(name);
            el.hidden = !visible;
            const c = cfg[name];
            el.textContent = textValues[name];
            el.style.left = `${c.x}%`;
            el.style.top = `${c.y}%`;
            el.style.width = `${c.max_width}%`;
            el.style.textAlign = c.align;
            el.style.color = c.color;
            el.style.fontSize = `${Math.max(8, c.font_size * scale).toFixed(1)}px`;
            el.style.fontWeight = String(c.font_weight);
            el.style.lineHeight = String(c.line_height);
            el.style.textShadow =
                c.shadow_enabled && c.shadow_opacity > 0
                    ? `0 2px 12px rgba(0, 0, 0, ${(c.shadow_opacity / 100).toFixed(2)})`
                    : "none";
            el.classList.toggle("is-selected", selectedLayer === name);
            el.classList.toggle("is-group-member", selectedLayer === "group" && visible);
        });

        const ctaEl = canvasLayers.cta;
        if (ctaEl) {
            const visible = isLayerVisible("cta");
            ctaEl.hidden = !visible;
            const c = cfg.cta;
            const label = (fields.ctaText?.value || "").trim();
            ctaEl.textContent = visible ? (c.show_arrow ? `${label} ↗` : label) : "";
            ctaEl.style.left = `${c.x}%`;
            ctaEl.style.top = `${c.y}%`;
            ctaEl.style.fontSize = `${Math.max(9, c.font_size * scale).toFixed(1)}px`;
            ctaEl.style.fontWeight = String(c.font_weight);
            ctaEl.style.background = c.variant === "outline" ? "transparent" : c.bg_color;
            ctaEl.style.color = c.text_color;
            ctaEl.style.borderRadius = `${Math.round(c.border_radius * scale)}px`;
            ctaEl.style.padding = `${Math.max(3, c.padding_y * scale).toFixed(1)}px ${Math.max(7, c.padding_x * scale).toFixed(1)}px`;
            ctaEl.style.border =
                c.border_enabled || c.variant === "outline"
                    ? `1.5px solid ${c.border_color}`
                    : "1.5px solid transparent";
            ctaEl.classList.toggle("is-selected", selectedLayer === "cta");
        }

        renderOverlay();
        persistState();
    }

    function getGroupCentroid(cfg) {
        const visibleText = ["eyebrow", "heading", "description"].filter((l) => isLayerVisible(l));
        const list = visibleText.length ? visibleText : ["eyebrow", "heading", "description"];
        const sumX = list.reduce((acc, k) => acc + cfg[k].x, 0);
        const sumY = list.reduce((acc, k) => acc + cfg[k].y, 0);
        return {
            x: Number((sumX / list.length).toFixed(1)),
            y: Number((sumY / list.length).toFixed(1)),
            members: list,
        };
    }

    function syncInspector() {
        const cfg = state[activeViewport];
        const titles = {
            eyebrow: "Eyebrow",
            heading: "Heading",
            description: "Description",
            group: "Text Group (All Text)",
            cta: "CTA Button",
        };
        if (insp.label) {
            insp.label.textContent = `${titles[selectedLayer] || "Layer"} · ${activeViewport === "mobile" ? "Mobile" : "Desktop"}`;
        }

        document.querySelectorAll("[data-select-layer]").forEach((btn) => {
            btn.classList.toggle("is-active", btn.getAttribute("data-select-layer") === selectedLayer);
        });

        let xVal = 50;
        let yVal = 50;
        if (selectedLayer === "group") {
            const g = getGroupCentroid(cfg);
            xVal = g.x;
            yVal = g.y;
        } else {
            xVal = cfg[selectedLayer].x;
            yVal = cfg[selectedLayer].y;
        }
        if (insp.posXRange) insp.posXRange.value = String(xVal);
        if (insp.posXNum) insp.posXNum.value = String(xVal);
        if (insp.posYRange) insp.posYRange.value = String(yVal);
        if (insp.posYNum) insp.posYNum.value = String(yVal);

        const isCta = selectedLayer === "cta";
        if (insp.textGroupPanel) insp.textGroupPanel.hidden = isCta;
        if (insp.ctaGroupPanel) insp.ctaGroupPanel.hidden = !isCta;

        if (isCta) {
            const c = cfg.cta;
            if (insp.ctaVariant) insp.ctaVariant.value = c.variant;
            if (insp.ctaBgColor) insp.ctaBgColor.value = c.bg_color;
            if (insp.ctaTextColor) insp.ctaTextColor.value = c.text_color;
            if (insp.ctaFontSize) insp.ctaFontSize.value = String(c.font_size);
            if (insp.ctaRadius) insp.ctaRadius.value = String(c.border_radius);
            if (insp.ctaPadX) insp.ctaPadX.value = String(c.padding_x);
            if (insp.ctaPadY) insp.ctaPadY.value = String(c.padding_y);
            if (insp.ctaBorderEnabled) insp.ctaBorderEnabled.checked = Boolean(c.border_enabled);
            if (insp.ctaBorderColor) insp.ctaBorderColor.value = c.border_color;
            if (insp.ctaShowArrow) insp.ctaShowArrow.checked = Boolean(c.show_arrow);
        } else {
            const refKey = selectedLayer === "group" ? "heading" : selectedLayer;
            const c = cfg[refKey];
            if (insp.textAlign) insp.textAlign.value = c.align;
            if (insp.textFontSize) insp.textFontSize.value = String(c.font_size);
            if (insp.textFontWeight) insp.textFontWeight.value = String(c.font_weight);
            if (insp.textLineHeight) insp.textLineHeight.value = String(c.line_height);
            if (insp.textMaxWidth) insp.textMaxWidth.value = String(c.max_width);
            if (insp.textColor) insp.textColor.value = c.color;
            if (insp.textShadowEnabled) insp.textShadowEnabled.checked = Boolean(c.shadow_enabled);
            if (insp.textShadowOpacity) insp.textShadowOpacity.value = String(c.shadow_opacity);
        }
    }

    function selectLayer(layerName) {
        selectedLayer = layerName;
        renderCanvas();
        syncInspector();
    }

    function applyLayerPosition(layerName, rawX, rawY) {
        const cfg = state[activeViewport];
        const frameRect = frame?.getBoundingClientRect();
        if (layerName === "group") {
            const g = getGroupCentroid(cfg);
            let dx = Number(rawX) - g.x;
            let dy = Number(rawY) - g.y;
            // Constrain delta so no visible member leaves [0, 100]
            g.members.forEach((m) => {
                const el = canvasLayers[m];
                const elRect = el && !el.hidden && frameRect ? el.getBoundingClientRect() : null;
                const halfW = elRect && frameRect.width ? clamp((elRect.width / frameRect.width) * 50, 2, 46) : 5;
                const halfH = elRect && frameRect.height ? clamp((elRect.height / frameRect.height) * 50, 2, 46) : 5;
                const minDx = halfW - cfg[m].x;
                const maxDx = 100 - halfW - cfg[m].x;
                const minDy = halfH - cfg[m].y;
                const maxDy = 100 - halfH - cfg[m].y;
                dx = clamp(dx, minDx, maxDx);
                dy = clamp(dy, minDy, maxDy);
            });
            g.members.forEach((m) => {
                cfg[m].x = Number((cfg[m].x + dx).toFixed(2));
                cfg[m].y = Number((cfg[m].y + dy).toFixed(2));
            });
            return;
        }

        const el = canvasLayers[layerName];
        const elRect = el && !el.hidden && frameRect ? el.getBoundingClientRect() : null;
        const halfW = elRect && frameRect.width ? clamp((elRect.width / frameRect.width) * 50, 2, 46) : 4;
        const halfH = elRect && frameRect.height ? clamp((elRect.height / frameRect.height) * 50, 2, 46) : 4;
        cfg[layerName].x = Number(clamp(Number(rawX), halfW, 100 - halfW).toFixed(2));
        cfg[layerName].y = Number(clamp(Number(rawY), halfH, 100 - halfH).toFixed(2));
    }

    // Drag-and-drop via Pointer Events (no external libraries)
    let dragInfo = null;
    Object.entries(canvasLayers).forEach(([layerName, el]) => {
        if (!el) return;
        el.addEventListener("pointerdown", (event) => {
            if (editorMode !== "edit" || !frame) return;
            event.preventDefault();
            event.stopPropagation();

            const targetLayer = selectedLayer === "group" && layerName !== "cta" ? "group" : layerName;
            selectLayer(targetLayer);

            const frameRect = frame.getBoundingClientRect();
            const cfg = state[activeViewport];
            const startCenter =
                targetLayer === "group" ? getGroupCentroid(cfg) : { x: cfg[targetLayer].x, y: cfg[targetLayer].y };

            dragInfo = {
                layer: targetLayer,
                el,
                pointerId: event.pointerId,
                startClientX: event.clientX,
                startClientY: event.clientY,
                startX: startCenter.x,
                startY: startCenter.y,
                width: frameRect.width || 1,
                height: frameRect.height || 1,
            };
            try {
                el.setPointerCapture(event.pointerId);
            } catch {
                // ignore if synthetic pointer
            }
        });

        el.addEventListener("pointermove", (event) => {
            if (!dragInfo || dragInfo.el !== el) return;
            const dxPct = ((event.clientX - dragInfo.startClientX) / dragInfo.width) * 100;
            const dyPct = ((event.clientY - dragInfo.startClientY) / dragInfo.height) * 100;
            let nextX = dragInfo.startX + dxPct;
            let nextY = dragInfo.startY + dyPct;

            // Snap to center guides within ±1.5%
            const snappedX = Math.abs(nextX - 50) <= 1.5;
            const snappedY = Math.abs(nextY - 50) <= 1.5;
            if (snappedX) nextX = 50;
            if (snappedY) nextY = 50;
            if (guideV) guideV.classList.toggle("is-snapped", snappedX);
            if (guideH) guideH.classList.toggle("is-snapped", snappedY);

            applyLayerPosition(dragInfo.layer, nextX, nextY);
            renderCanvas();
            syncInspector();
        });

        const endDrag = (event) => {
            if (!dragInfo || dragInfo.el !== el) return;
            try {
                if (el.hasPointerCapture(event.pointerId)) {
                    el.releasePointerCapture(event.pointerId);
                }
            } catch {
                // ignore
            }
            dragInfo = null;
            if (guideV) guideV.classList.remove("is-snapped");
            if (guideH) guideH.classList.remove("is-snapped");
        };
        el.addEventListener("pointerup", endDrag);
        el.addEventListener("pointercancel", endDrag);

        // Keyboard arrow nudging on canvas layers
        el.addEventListener("keydown", (event) => {
            if (editorMode !== "edit") return;
            const step = event.shiftKey ? 2 : 0.5;
            let dx = 0;
            let dy = 0;
            if (event.key === "ArrowLeft") dx = -step;
            else if (event.key === "ArrowRight") dx = step;
            else if (event.key === "ArrowUp") dy = -step;
            else if (event.key === "ArrowDown") dy = step;
            else return;
            event.preventDefault();
            const target = selectedLayer === "group" && layerName !== "cta" ? "group" : layerName;
            const cfg = state[activeViewport];
            const cur = target === "group" ? getGroupCentroid(cfg) : cfg[target];
            applyLayerPosition(target, cur.x + dx, cur.y + dy);
            renderCanvas();
            syncInspector();
        });
    });

    // Viewport tabs (Desktop vs Mobile)
    document.querySelectorAll("[data-preview-viewport]").forEach((tab) => {
        tab.addEventListener("click", () => {
            activeViewport = tab.getAttribute("data-preview-viewport") === "mobile" ? "mobile" : "desktop";
            document.querySelectorAll("[data-preview-viewport]").forEach((btn) => {
                btn.classList.toggle("is-active", btn === tab);
            });
            syncPreviewMedia();
            renderCanvas();
            syncInspector();
        });
    });

    // Editor modes (Edit Mode vs Clean Preview)
    document.querySelectorAll("[data-editor-mode]").forEach((tab) => {
        tab.addEventListener("click", () => {
            editorMode = tab.getAttribute("data-editor-mode") === "clean" ? "clean" : "edit";
            document.querySelectorAll("[data-editor-mode]").forEach((btn) => {
                btn.classList.toggle("is-active", btn === tab);
            });
            renderCanvas();
        });
    });

    // Expand / collapse workspace
    if (expandBtn && workspace) {
        const setExpanded = (open) => {
            workspace.classList.toggle("is-expanded", open);
            if (expandBackdrop) expandBackdrop.hidden = !open;
            expandBtn.textContent = open ? "Exit Expanded" : "Expand Editor";
            expandBtn.setAttribute("aria-expanded", String(open));
            renderCanvas();
        };
        expandBtn.addEventListener("click", () => {
            setExpanded(!workspace.classList.contains("is-expanded"));
        });
        if (expandBackdrop) {
            expandBackdrop.addEventListener("click", () => setExpanded(false));
        }
        document.addEventListener("keydown", (event) => {
            if (event.key === "Escape" && workspace.classList.contains("is-expanded")) {
                setExpanded(false);
            }
        });
    }

    // Layer selector pills
    document.querySelectorAll("[data-select-layer]").forEach((btn) => {
        btn.addEventListener("click", () => {
            selectLayer(btn.getAttribute("data-select-layer"));
        });
    });

    // Inspector X/Y sliders & numbers
    function bindPositionInput(inputEl, axis) {
        if (!inputEl) return;
        inputEl.addEventListener("input", () => {
            const val = clamp(Number(inputEl.value) || 0, 0, 100);
            const cfg = state[activeViewport];
            const cur = selectedLayer === "group" ? getGroupCentroid(cfg) : cfg[selectedLayer];
            applyLayerPosition(selectedLayer, axis === "x" ? val : cur.x, axis === "y" ? val : cur.y);
            renderCanvas();
            syncInspector();
        });
    }
    bindPositionInput(insp.posXRange, "x");
    bindPositionInput(insp.posXNum, "x");
    bindPositionInput(insp.posYRange, "y");
    bindPositionInput(insp.posYNum, "y");

    // 9-point presets
    document.querySelectorAll("[data-pos-preset]").forEach((btn) => {
        btn.addEventListener("click", () => {
            const [px, py] = (btn.getAttribute("data-pos-preset") || "50,50").split(",").map(Number);
            applyLayerPosition(selectedLayer, px, py);
            renderCanvas();
            syncInspector();
        });
    });

    // Layout utility actions
    document.getElementById("btn-copy-desktop-to-mobile")?.addEventListener("click", () => {
        state.mobile = deepClone(state.desktop);
        // Scale down oversized desktop heading font size automatically if huge
        if (state.mobile.heading.font_size > 40) {
            state.mobile.heading.font_size = 34;
        }
        renderCanvas();
        syncInspector();
    });
    document.getElementById("btn-reset-desktop")?.addEventListener("click", () => {
        state.desktop = deepClone(DEFAULT_CFG.desktop);
        renderCanvas();
        syncInspector();
    });
    document.getElementById("btn-reset-mobile")?.addEventListener("click", () => {
        state.mobile = deepClone(DEFAULT_CFG.mobile);
        renderCanvas();
        syncInspector();
    });
    document.getElementById("btn-reset-layer")?.addEventListener("click", () => {
        if (selectedLayer === "group") {
            ["eyebrow", "heading", "description"].forEach((k) => {
                state[activeViewport][k] = deepClone(DEFAULT_CFG[activeViewport][k]);
            });
        } else {
            state[activeViewport][selectedLayer] = deepClone(DEFAULT_CFG[activeViewport][selectedLayer]);
        }
        renderCanvas();
        syncInspector();
    });

    // Inspector style bindings
    function updateTextStyle(prop, value) {
        const targets = selectedLayer === "group" ? ["eyebrow", "heading", "description"] : [selectedLayer];
        targets.forEach((k) => {
            state[activeViewport][k][prop] = value;
        });
        renderCanvas();
    }

    insp.textAlign?.addEventListener("change", () => updateTextStyle("align", insp.textAlign.value));
    insp.textFontSize?.addEventListener("input", () => updateTextStyle("font_size", clamp(Number(insp.textFontSize.value) || 16, 10, 96)));
    insp.textFontWeight?.addEventListener("change", () => updateTextStyle("font_weight", Number(insp.textFontWeight.value) || 600));
    insp.textLineHeight?.addEventListener("input", () => updateTextStyle("line_height", clamp(Number(insp.textLineHeight.value) || 1.3, 0.9, 2.4)));
    insp.textMaxWidth?.addEventListener("input", () => updateTextStyle("max_width", clamp(Number(insp.textMaxWidth.value) || 60, 15, 100)));
    insp.textColor?.addEventListener("input", () => updateTextStyle("color", insp.textColor.value.toUpperCase()));
    insp.textShadowEnabled?.addEventListener("change", () => updateTextStyle("shadow_enabled", insp.textShadowEnabled.checked));
    insp.textShadowOpacity?.addEventListener("input", () => updateTextStyle("shadow_opacity", clamp(Number(insp.textShadowOpacity.value) || 0, 0, 100)));

    function updateCtaStyle(prop, value) {
        state[activeViewport].cta[prop] = value;
        renderCanvas();
    }
    insp.ctaVariant?.addEventListener("change", () => updateCtaStyle("variant", insp.ctaVariant.value));
    insp.ctaBgColor?.addEventListener("input", () => updateCtaStyle("bg_color", insp.ctaBgColor.value.toUpperCase()));
    insp.ctaTextColor?.addEventListener("input", () => updateCtaStyle("text_color", insp.ctaTextColor.value.toUpperCase()));
    insp.ctaFontSize?.addEventListener("input", () => updateCtaStyle("font_size", clamp(Number(insp.ctaFontSize.value) || 14, 11, 32)));
    insp.ctaRadius?.addEventListener("input", () => updateCtaStyle("border_radius", clamp(Number(insp.ctaRadius.value) || 0, 0, 999)));
    insp.ctaPadX?.addEventListener("input", () => updateCtaStyle("padding_x", clamp(Number(insp.ctaPadX.value) || 16, 8, 56)));
    insp.ctaPadY?.addEventListener("input", () => updateCtaStyle("padding_y", clamp(Number(insp.ctaPadY.value) || 10, 4, 32)));
    insp.ctaBorderEnabled?.addEventListener("change", () => updateCtaStyle("border_enabled", insp.ctaBorderEnabled.checked));
    insp.ctaBorderColor?.addEventListener("input", () => updateCtaStyle("border_color", insp.ctaBorderColor.value.toUpperCase()));
    insp.ctaShowArrow?.addEventListener("change", () => updateCtaStyle("show_arrow", insp.ctaShowArrow.checked));

    // File upload live local preview without server upload
    fields.desktopFile?.addEventListener("change", (event) => {
        const file = event.target.files?.[0];
        if (file) {
            desktopSrc = URL.createObjectURL(file);
            syncPreviewMedia();
        }
    });
    fields.mobileFile?.addEventListener("change", (event) => {
        const file = event.target.files?.[0];
        if (file) {
            mobileSrc = URL.createObjectURL(file);
            syncPreviewMedia();
        }
    });

    // Form fields live reactive updates
    editor.addEventListener("input", (event) => {
        if (!event.target.closest("#studio-editor-workspace")) {
            renderCanvas();
            syncInspector();
        }
    });
    editor.addEventListener("change", (event) => {
        if (!event.target.closest("#studio-editor-workspace")) {
            renderCanvas();
            syncInspector();
        }
    });

    // Recompute responsive scale ratio cleanly when preview size changes
    if (window.ResizeObserver && frame) {
        new ResizeObserver(() => renderCanvas()).observe(frame);
    }

    const formEl = editor.querySelector("form");
    formEl?.addEventListener("submit", persistState);

    syncPreviewMedia();
    renderCanvas();
    syncInspector();
});
