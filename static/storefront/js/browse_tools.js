/* Pocket3D: browsing tools. No cart mutations, requests, or dependencies. */
(() => {
    "use strict";
    const HISTORY_KEY = "pocket3d.recent-products.v1";
    const HISTORY_LIMIT = 6;
    const HISTORY_TTL = 7 * 24 * 60 * 60 * 1000;
    const text = (element) => (element?.textContent || "").trim().replace(/\s+/g, " ");
    const shortText = (value, limit) => typeof value === "string" ? value.trim().slice(0, limit) : "";

    function safePath(value, type) {
        if (typeof value !== "string" || !value || value.length > 2048) return "";
        try {
            const url = new URL(value, window.location.origin);
            if (url.origin !== window.location.origin || !/^https?:$/.test(url.protocol) || url.username || url.password) return "";
            if (type === "product" && !/^\/product\/[A-Za-z0-9_-]+\/$/.test(url.pathname)) return "";
            if (type === "image" && !url.pathname.startsWith("/media/")) return "";
            return url.pathname;
        } catch (_) { return ""; }
    }

    function initQuickView() {
        const dialog = document.querySelector("[data-quick-dialog]");
        if (!dialog || typeof dialog.showModal !== "function") return;
        const image = dialog.querySelector("[data-quick-image]");
        const placeholder = dialog.querySelector("[data-quick-placeholder]");
        const title = dialog.querySelector("#p3d-quick-title");
        const link = dialog.querySelector("[data-quick-link]");
        const groupLabel = dialog.querySelector("[data-quick-section]");
        const counter = dialog.querySelector("[data-quick-counter]");
        const navigation = dialog.querySelector("[data-quick-navigation]");
        const status = dialog.querySelector("[data-quick-status]");
        const media = dialog.querySelector("[data-quick-media]");
        const info = dialog.querySelector("[data-quick-info]");
        const reducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)");
        const swipeSurfaces = [media, info];
        let slideAnimations = [];
        // A group is the actual product-grid element, not a page-wide list or slug.
        // The same product may appear in several groups; each occurrence stays local.
        const groups = new Map();
        let opener = null;
        let active = [];
        let index = 0;
        let swipe = null;
        const field = (selector, value) => {
            const node = dialog.querySelector(selector);
            node.textContent = value;
            node.hidden = !value;
        };

        function render() {
            const {card, heading, button, path} = active[index];
            const name = text(heading);
            const primary = card.querySelector(".product-card-img-primary img, img.product-card-img-primary");
            const src = safePath(primary?.currentSrc || primary?.getAttribute("src"), "image");
            title.textContent = name;
            field("[data-quick-category]", text(card.querySelector(".product-category")));
            field("[data-quick-price]", text(card.querySelector(".price-row strong")));
            field("[data-quick-original]", text(card.querySelector(".price-row del")));
            field("[data-quick-summary]", shortText(button.dataset.summary, 220));
            field("[data-quick-options]", text(card.querySelector(".product-options")));
            image.removeAttribute("src");
            image.alt = name;
            image.hidden = !src;
            placeholder.hidden = !!src;
            if (src) image.src = src;
            link.href = path;
            counter.textContent = (index + 1) + " / " + active.length;
            navigation.hidden = active.length < 2;
            status.textContent = name + ", product " + (index + 1) + " of " + active.length + " in " + groupLabel.textContent;
            dialog.scrollTop = 0;
        }
        function clearSlide() {
            slideAnimations.forEach(animation => animation.cancel());
            slideAnimations = [];
        }
        function step(direction) {
            if (!dialog.open || active.length < 2) return;
            clearSlide();
            index = (index + direction + active.length) % active.length;
            render();
            // A short directional entrance gives swiping a carousel feel.
            if (reducedMotion && !reducedMotion.matches) {
                swipeSurfaces.forEach(surface => {
                    if (typeof surface.animate !== "function") return;
                    slideAnimations.push(surface.animate(
                        [{transform: "translateX(" + (direction * 18) + "px)", opacity: 0.7},
                         {transform: "translateX(0)", opacity: 1}],
                        {duration: 160, easing: "ease-out"}
                    ));
                });
            }
        }
        image.addEventListener("error", () => {
            image.hidden = true;
            placeholder.hidden = false;
        });
        image.addEventListener("load", () => {
            if (!dialog.open || !image.getAttribute("src")) return;
            image.hidden = false;
            placeholder.hidden = true;
        });
        dialog.querySelector("[data-quick-prev]").addEventListener("click", () => step(-1));
        dialog.querySelector("[data-quick-next]").addEventListener("click", () => step(1));
        dialog.querySelector("[data-quick-close]").addEventListener("click", () => dialog.close());

        // Keyboard navigation is local to the open dialog.
        dialog.addEventListener("keydown", event => {
            if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey ||
                event.target?.closest?.("input, textarea, select, [contenteditable]") ||
                !dialog.open || active.length < 2) return;
            if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
                event.preventDefault();
                step(event.key === "ArrowLeft" ? -1 : 1);
            }
        });
        // Swipe across the photo or non-interactive product details. A tap is
        // never navigation. Leave links, vertical scrolling and pinch zoom alone.
        swipeSurfaces.forEach(surface => {
            surface.addEventListener("pointerdown", event => {
                if (event.pointerType !== "touch" || !event.isPrimary ||
                    !dialog.open || active.length < 2 ||
                    event.target?.closest?.("a, button, input, textarea, select, [contenteditable]")) {
                    swipe = null;
                    return;
                }
                swipe = {id: event.pointerId, x: event.clientX, y: event.clientY};
            });
            surface.addEventListener("pointercancel", () => { swipe = null; });
            surface.addEventListener("pointerup", event => {
                const start = swipe;
                swipe = null;
                if (!start || start.id !== event.pointerId) return;
                const dx = event.clientX - start.x;
                const dy = event.clientY - start.y;
                if (Math.abs(dx) >= 56 && Math.abs(dx) > Math.abs(dy) * 1.4) step(dx < 0 ? 1 : -1);
            });
        });

        // Only close on a true backdrop click, not while selecting content.
        let backdropDown = false;
        function outside(event) {
            const {left, right, top, bottom} = dialog.getBoundingClientRect();
            return event.target === dialog && (event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom);
        }
        dialog.addEventListener("pointerdown", event => {
            backdropDown = outside(event);
            if (event.pointerType === "touch" && !event.isPrimary) swipe = null;
        });
        dialog.addEventListener("click", event => {
            if (backdropDown && outside(event)) dialog.close();
            backdropDown = false;
        });
        dialog.addEventListener("close", () => {
            clearSlide();
            image.removeAttribute("src");
            image.hidden = true;
            placeholder.hidden = false;
            active = [];
            index = 0;
            swipe = null;
            backdropDown = false;
            if (opener?.isConnected) opener.focus({preventScroll: true});
            opener = null;
        });

        const registered = new WeakSet();
        function registerCards(scope) {
            scope.querySelectorAll("[data-quick-view]").forEach(button => {
                if (registered.has(button)) return;
                const card = button.closest(".product-card");
                const heading = card?.querySelector(".product-card-info h3 a");
                const path = safePath(heading?.getAttribute("href"), "product");
                if (!path || !heading) return;
                const group = card.closest("[data-quick-group]");
                // An unmarked card is intentionally standalone, never mixed with others.
                const key = group || button;
                if (!groups.has(key)) groups.set(key, []);
                const entries = groups.get(key);
                const entry = {card, heading, button, path};
                entries.push(entry);
                registered.add(button);
                button.hidden = false;
                button.addEventListener("click", () => {
                    if (dialog.open) return;
                    active = entries;
                    index = active.indexOf(entry);
                    groupLabel.textContent = group?.dataset.quickGroup || "Quick view";
                    opener = button;
                    render();
                    dialog.showModal();
                });
            });
        }
        registerCards(document);
        document.addEventListener("p3d:shop-cards-added", event => {
            const container = event.detail?.container;
            if (container && typeof container.querySelectorAll === "function") registerCards(container);
        });
    }

    function readHistory() {
        try {
            const raw = localStorage.getItem(HISTORY_KEY);
            if (!raw || raw.length > 24000) return [];
            const saved = JSON.parse(raw);
            if (!Array.isArray(saved)) return [];
            const now = Date.now();
            const unique = new Map();
            for (const entry of saved.slice(0, 24)) {
                const path = safePath(entry?.path, "product");
                const name = shortText(entry?.name, 160);
                const viewed = entry?.viewed;
                if (!path || !name || !Number.isFinite(viewed) || viewed > now || now - viewed >= HISTORY_TTL) continue;
                if (!unique.has(path) || unique.get(path).viewed < viewed) {
                    unique.set(path, {path, name, image: safePath(entry.image, "image"), viewed});
                }
            }
            return [...unique.values()].sort((a, b) => b.viewed - a.viewed).slice(0, HISTORY_LIMIT);
        } catch (_) { return []; }
    }

    function writeHistory(entries) {
        try { localStorage.setItem(HISTORY_KEY, JSON.stringify(entries.slice(0, HISTORY_LIMIT))); }
        catch (_) { /* Storage may be disabled/full. Browsing still works. */ }
    }

    function currentProduct() {
        const detail = document.getElementById("product-detail");
        const path = safePath(window.location.pathname, "product");
        const name = shortText(text(detail?.querySelector("h1")), 160);
        if (!detail || !path || !name) return null;
        // Prefer the already-rendered gallery thumbnail over the large original.
        const thumb = document.querySelector(".gallery-thumbnail img") || document.getElementById("main-product-image");
        return {path, name, image: safePath(thumb?.currentSrc || thumb?.getAttribute("src"), "image"), viewed: Date.now()};
    }

    function initRecent() {
        const section = document.querySelector("[data-recent-section]");
        if (!section) return;
        const list = section.querySelector("[data-recent-list]");
        const clear = section.querySelector("[data-recent-clear]");
        const current = currentProduct();

        function render(entries) {
            list.replaceChildren();
            for (const item of entries.filter(entry => entry.path !== current?.path)) {
                const li = document.createElement("li");
                const anchor = document.createElement("a");
                anchor.className = "p3d-recent-item";
                anchor.href = item.path;
                const media = document.createElement("span");
                media.className = "p3d-recent-image";
                media.setAttribute("aria-hidden", "true");
                if (item.image) {
                    const img = document.createElement("img");
                    img.alt = "";
                    img.loading = "lazy";
                    img.decoding = "async";
                    img.width = 58;
                    img.height = 58;
                    img.addEventListener("error", () => { media.textContent = "P3D"; }, {once: true});
                    img.src = item.image;
                    media.append(img);
                } else media.textContent = "P3D";
                const name = document.createElement("span");
                name.className = "p3d-recent-name";
                name.textContent = item.name;
                anchor.append(media, name);
                li.append(anchor);
                list.append(li);
            }
            section.hidden = !list.children.length;
        }
        function refresh(record) {
            let entries = readHistory();
            if (record && current) {
                entries = [{...current, viewed: Date.now()}, ...entries.filter(entry => entry.path !== current.path)].slice(0, HISTORY_LIMIT);
                writeHistory(entries);
            }
            render(entries);
        }
        refresh(true);
        clear.addEventListener("click", () => {
            try { localStorage.removeItem(HISTORY_KEY); } catch (_) {}
            render([]);
        });
        window.addEventListener("storage", event => {
            if (event.key === HISTORY_KEY || event.key === null) refresh(false);
        });
        window.addEventListener("pageshow", event => { if (event.persisted) refresh(false); });
    }

    function initShare() {
        const share = document.querySelector("[data-product-share]");
        const current = currentProduct();
        if (!share || !current) return;
        const url = new URL(current.path, window.location.origin).href;
        const copy = share.querySelector("[data-copy-product-link]");
        const native = share.querySelector("[data-native-product-share]");
        const input = share.querySelector("[data-share-fallback]");
        const status = share.querySelector("[data-share-status]");
        const whatsapp = share.querySelector('a[href^="https://wa.me/"]');
        if (whatsapp) whatsapp.href = "https://wa.me/?text=" + encodeURIComponent(current.name + " " + url);
        copy.hidden = false;
        input.value = url;
        copy.addEventListener("click", async () => {
            status.textContent = "";
            // Clipboard API requires HTTPS except for trusted local origins.
            try {
                if (navigator.clipboard?.writeText) {
                    await navigator.clipboard.writeText(url);
                    input.hidden = true;
                    status.textContent = "Link copied.";
                    return;
                }
            } catch (_) {}
            input.hidden = false;
            input.focus();
            input.select();
            let copied = false;
            try { copied = document.execCommand("copy"); } catch (_) {}
            if (copied) {
                input.hidden = true;
                copy.focus();
                status.textContent = "Link copied.";
            } else {
                status.textContent = "Select and copy the product link.";
            }
        });
        if (typeof navigator.share === "function") {
            native.hidden = false;
            native.addEventListener("click", async () => {
                try { await navigator.share({title: current.name, url}); }
                catch (error) {
                    if (error.name !== "AbortError") {
                        status.textContent = "Sharing unavailable. Use Copy link or WhatsApp.";
                    }
                }
            });
        }
    }
    initQuickView();
    initRecent();
    initShare();
})();
