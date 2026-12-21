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
        let opener = null;
        const field = (selector, value) => {
            const node = dialog.querySelector(selector);
            node.textContent = value;
            node.hidden = !value;
        };
        image.addEventListener("error", () => {
            image.hidden = true;
            placeholder.hidden = false;
        });
        dialog.querySelector("[data-quick-close]").addEventListener("click", () => dialog.close());
        // Only close on a true backdrop click, not while selecting content.
        let backdropDown = false;
        function outside(event) {
            const {left, right, top, bottom} = dialog.getBoundingClientRect();
            return event.target === dialog && (event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom);
        }
        dialog.addEventListener("pointerdown", event => { backdropDown = outside(event); });
        dialog.addEventListener("click", event => {
            if (backdropDown && outside(event)) dialog.close();
            backdropDown = false;
        });
        dialog.addEventListener("close", () => {
            image.removeAttribute("src");
            image.hidden = true;
            placeholder.hidden = false;
            if (opener?.isConnected) opener.focus({preventScroll: true});
            opener = null;
        });

        document.querySelectorAll("[data-quick-view]").forEach(button => {
            const card = button.closest(".product-card");
            const heading = card?.querySelector(".product-card-info h3 a");
            const path = safePath(heading?.getAttribute("href"), "product");
            if (!path || !heading) return;
            button.hidden = false;
            button.addEventListener("click", () => {
                if (dialog.open) return;
                const name = text(heading);
                const primary = card.querySelector(".product-card-img-primary img, img.product-card-img-primary");
                const src = safePath(primary?.currentSrc || primary?.getAttribute("src"), "image");
                title.textContent = name;
                field("[data-quick-category]", text(card.querySelector(".product-category")));
                field("[data-quick-price]", text(card.querySelector(".price-row strong")));
                field("[data-quick-original]", text(card.querySelector(".price-row del")));
                field("[data-quick-summary]", shortText(button.dataset.summary, 220));
                field("[data-quick-options]", text(card.querySelector(".product-options")));
                image.alt = name;
                image.hidden = !src;
                placeholder.hidden = !!src;
                if (src) image.src = src;
                link.href = path;
                opener = button;
                dialog.showModal();
            });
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
