/* Pocket3D: compact public suggestions, no dependency or tracking request. */
(() => {
    "use strict";
    const overlay = document.getElementById("p3d-search-overlay");
    const input = document.getElementById("p3d-global-search-input");
    const panel = document.getElementById("p3d-live-search");
    if (!overlay || !input || !panel || !window.fetch || !window.AbortController || !window.MutationObserver) return;
    const form = input.closest("form");
    const resultHost = panel.querySelector("[data-live-results]");
    const status = panel.querySelector("[data-live-status]");
    if (!form || !resultHost || !status) return;
    const HISTORY_KEY = "pocket3d.recent-searches.v1";
    const LIMIT = 6;
    const MAX_QUERY = 80;
    const DELAY = 350;
    let timer = null;
    let controller = null;
    let revision = 0;
    let composing = false;
    let recent = [];

    function safeURL(value, kind) {
        if (typeof value !== "string" || !value || value.length > 2048) return null;
        try {
            const url = new URL(value, window.location.origin);
            if (url.origin !== window.location.origin || !/^https?:$/.test(url.protocol) || url.username || url.password) return null;
            if (kind === "product" && !/^\/product\/[A-Za-z0-9_-]+\/$/.test(url.pathname)) return null;
            if (kind === "shop" && url.pathname !== "/shop/") return null;
            if (kind === "image" && !url.pathname.startsWith("/media/")) return null;
            if (kind === "endpoint" && url.pathname !== "/search/suggestions/") return null;
            return url;
        } catch (_) { return null; }
    }
    const endpoint = safeURL(panel.dataset.searchSuggestionsUrl, "endpoint");
    const shop = safeURL(form.getAttribute("action"), "shop");
    if (!endpoint || !shop) return;

    const queryText = () => input.value.trim();
    const short = (value, max = 200) => typeof value === "string" ? value.trim().slice(0, max) : "";
    function normalizeRecent(values) {
        if (!Array.isArray(values)) return [];
        const seen = new Set();
        const items = [];
        for (const value of values.slice(0, 30)) {
            const term = short(value, MAX_QUERY);
            const key = term.toLowerCase();
            if (term.length < 2 || seen.has(key)) continue;
            seen.add(key);
            items.push(term);
            if (items.length === LIMIT) break;
        }
        return items;
    }
    try {
        const raw = localStorage.getItem(HISTORY_KEY);
        if (raw && raw.length <= 12000) recent = normalizeRecent(JSON.parse(raw));
    } catch (_) { /* Blocked or invalid browser storage must not break search. */ }
    function remember(query) {
        if (query.length < 2 || query.length > MAX_QUERY) return;
        recent = normalizeRecent([query, ...recent]);
        try { localStorage.setItem(HISTORY_KEY, JSON.stringify(recent)); } catch (_) {}
    }
    function clearHistory() {
        recent = [];
        try { localStorage.removeItem(HISTORY_KEY); } catch (_) {}
        if (!queryText()) showRecent();
    }
    function element(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }
    function searchURL(query) {
        const url = new URL(shop.href);
        url.searchParams.set("search", query);
        return url.href;
    }
    function heading(label, clear = false) {
        const item = element("div", "p3d-live-heading");
        item.append(element("h3", "", label));
        if (clear) {
            const button = element("button", "p3d-live-clear", "Clear");
            button.type = "button";
            button.setAttribute("aria-label", "Clear recent searches");
            button.addEventListener("click", () => { clearHistory(); input.focus(); });
            item.append(button);
        }
        resultHost.append(item);
    }
    function linkRow(url, name, meta, query, price, image, fallback) {
        const li = element("li");
        const link = element("a", "p3d-live-row");
        link.href = url;
        link.setAttribute("data-live-link", "");
        link.addEventListener("click", () => remember(query));
        if (price !== undefined) {
            const thumb = element("span", "p3d-live-thumb");
            thumb.setAttribute("aria-hidden", "true");
            const src = safeURL(image, "image");
            const backup = safeURL(fallback, "image");
            if (src) {
                const img = element("img");
                img.alt = "";
                img.decoding = "async";
                img.addEventListener("error", () => {
                    if (backup && img.src !== backup.href) img.src = backup.href;
                    else thumb.replaceChildren(element("span", "", "3D"));
                });
                img.src = src.href;
                thumb.append(img);
            } else {
                thumb.append(element("span", "", "3D"));
            }
            link.append(thumb);
        }
        const info = element("span", "p3d-live-info");
        info.append(element("span", "p3d-live-name", name));
        if (meta) info.append(element("span", "p3d-live-meta", meta));
        if (price) info.append(element("span", "p3d-live-price", price));
        const arrow = element("span", "p3d-live-chevron", "›");
        arrow.setAttribute("aria-hidden", "true");
        link.append(info, arrow);
        li.append(link);
        return li;
    }
    function reset(message = "") {
        resultHost.replaceChildren();
        status.textContent = message;
        panel.hidden = false;
    }
    function showRecent() {
        reset();
        if (!recent.length) { panel.hidden = true; return; }
        heading("Recent searches", true);
        const list = element("ul", "p3d-live-list");
        for (const term of recent) list.append(linkRow(searchURL(term), term, "", term));
        resultHost.append(list);
    }
    function showAll(query) {
        const link = element("a", "p3d-live-all", "View all results");
        link.href = searchURL(query);
        link.setAttribute("data-live-link", "");
        link.addEventListener("click", () => remember(query));
        resultHost.append(link);
    }
    function showResults(data, query) {
        reset();
        const products = Array.isArray(data?.products) ? data.products.slice(0, 6) : [];
        const categories = Array.isArray(data?.categories) ? data.categories.slice(0, 4) : [];
        let productCount = 0;
        let categoryCount = 0;
        const productList = element("ul", "p3d-live-list");
        for (const item of products) {
            const url = safeURL(item?.url, "product");
            const name = short(item?.name);
            if (!url || !name) continue;
            productList.append(linkRow(url.href, name, short(item?.category), query, short(item?.price, 80), item?.image, item?.image_fallback));
            productCount++;
        }
        if (productCount) { heading("Products"); resultHost.append(productList); }
        const categoryList = element("ul", "p3d-live-list");
        for (const item of categories) {
            const url = safeURL(item?.url, "shop");
            const name = short(item?.name);
            if (!url || !name || !url.searchParams.get("category")) continue;
            const parent = short(item?.parent);
            categoryList.append(linkRow(url.href, name, parent ? parent + " / Subcategory" : "Category", query));
            categoryCount++;
        }
        if (categoryCount) { heading("Collections"); resultHost.append(categoryList); }
        status.textContent = productCount || categoryCount
            ? productCount + " product and " + categoryCount + " collection suggestions"
            : "No suggestions found. Try another search.";
        showAll(query);
    }
    function cancel() {
        revision++;
        if (timer !== null) { window.clearTimeout(timer); timer = null; }
        if (controller) { controller.abort(); controller = null; }
    }
    async function lookup(query, token) {
        if (overlay.hidden || token !== revision) return;
        const active = new AbortController();
        controller = active;
        try {
            const url = new URL(endpoint.href);
            url.searchParams.set("q", query);
            const response = await fetch(url.href, {
                method: "GET", credentials: "same-origin", cache: "no-store",
                signal: active.signal, headers: {"Accept": "application/json"}
            });
            if (!response.ok) throw new Error("Search unavailable");
            const data = await response.json();
            if (token !== revision || overlay.hidden || queryText() !== query) return;
            showResults(data, query);
        } catch (_) {
            if (token !== revision || active.signal.aborted || overlay.hidden) return;
            reset("Suggestions are unavailable. Use Search for full results.");
            showAll(query);
        } finally {
            if (controller === active) controller = null;
        }
    }
    function schedule() {
        cancel();
        if (overlay.hidden || composing) return;
        const query = queryText();
        if (!query) { showRecent(); return; }
        if (query.length < 2) { reset("Type at least 2 characters."); return; }
        if (query.length > MAX_QUERY) { reset("Press Search for full results."); return; }
        reset("Searching…");
        const token = revision;
        timer = window.setTimeout(() => { timer = null; lookup(query, token); }, DELAY);
    }

    input.addEventListener("compositionstart", () => { composing = true; cancel(); reset(); panel.hidden = true; });
    input.addEventListener("compositionend", () => { composing = false; schedule(); });
    input.addEventListener("input", event => { if (!event.isComposing) schedule(); });
    form.addEventListener("submit", () => remember(queryText()));

    // Keep ordinary link/submit behavior and Tab navigation; arrows move focus.
    overlay.addEventListener("keydown", event => {
        if (overlay.hidden || panel.hidden || event.isComposing ||
            event.altKey || event.ctrlKey || event.metaKey || event.shiftKey ||
            (event.key !== "ArrowDown" && event.key !== "ArrowUp")) return;
        const links = [...resultHost.querySelectorAll("[data-live-link]")];
        if (!links.length) return;
        if (event.target === input && event.key === "ArrowDown") {
            event.preventDefault(); links[0].focus(); return;
        }
        const index = links.indexOf(event.target);
        if (index < 0) return;
        event.preventDefault();
        const next = index + (event.key === "ArrowDown" ? 1 : -1);
        if (next < 0 || next >= links.length) input.focus();
        else links[next].focus();
    });

    // Observe the original overlay's lifecycle without replacing its handlers.
    new MutationObserver(() => {
        if (overlay.hidden) { composing = false; cancel(); panel.hidden = true; }
        else schedule();
    }).observe(overlay, {attributes: true, attributeFilter: ["hidden"]});
    window.addEventListener("pagehide", cancel);
    window.addEventListener("pageshow", event => { if (event.persisted && !overlay.hidden) schedule(); });
    if (!overlay.hidden) schedule();
})();
