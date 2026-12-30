"use strict";

// Progressive enhancement: the real paginated URLs are still available for
// browsers without JavaScript, crawlers, and network failures.
document.addEventListener("DOMContentLoaded", () => {
    const grid = document.querySelector("[data-shop-grid]");
    const pagination = document.querySelector("[data-shop-pagination]");
    const nextLink = pagination?.querySelector("[data-shop-next]");
    const progress = document.querySelector("[data-shop-progress]");
    const status = progress?.querySelector("[data-shop-status]");
    const fallback = progress?.querySelector("[data-shop-retry]");
    if (!grid || !pagination || !nextLink || !progress || !status || !fallback ||
        typeof IntersectionObserver !== "function" || typeof fetch !== "function" ||
        typeof AbortController !== "function" || Number(grid.dataset.shopPage) !== 1) return;

    let page = 1;
    let next = nextLink.getAttribute("href");
    let pending = false;
    let failed = false;
    let observer;
    let controller;
    let stopped = false;
    let restoring = false;
    let interrupted = false;
    const origin = new URL(window.location.href);

    function filterKey(url) {
        const params = new URLSearchParams(url.search);
        params.delete("page");
        params.sort();
        return params.toString();
    }
    const filters = filterKey(origin);

    function validNext(value, expected) {
        if (typeof value !== "string" || !value) return null;
        try {
            const url = new URL(value, origin);
            if (url.origin !== origin.origin || url.pathname !== origin.pathname ||
                url.hash || url.username || url.password ||
                filterKey(url) !== filters || url.searchParams.get("page") !== String(expected)) return null;
            return url;
        } catch (_) { return null; }
    }

    if (!validNext(next, 2)) return;

    function productKey(card) {
        return card.querySelector(".product-card-info h3 a")?.getAttribute("href") || "";
    }
    const seen = new Set(Array.from(grid.querySelectorAll(".product-card"), productKey).filter(Boolean));
    const currentCount = () => grid.querySelectorAll(".product-card").length;

    function report(total, done = false) {
        const count = currentCount();
        status.textContent = done
            ? (count === total ? "All " + count + " products shown." : count + " products shown. Refresh to see the latest catalog.")
            : "Showing " + count + " of " + total + " products.";
    }

    function armObserver() {
        if (!next || failed || stopped || restoring) return;
        observer.unobserve(progress);
        observer.observe(progress);
    }

    async function loadNext() {
        if (pending || stopped || failed || !next) return;
        const url = validNext(next, page + 1);
        if (!url) return;
        pending = true;
        interrupted = false;
        observer?.unobserve(progress);
        grid.setAttribute("aria-busy", "true");
        progress.classList.add("is-loading");
        status.textContent = "Loading more products…";
        fallback.hidden = true;
        controller = new AbortController();
        const timeout = window.setTimeout(() => controller.abort(), 15000);
        try {
            const response = await fetch(url.href, {
                method: "GET",
                credentials: "same-origin",
                redirect: "error",
                headers: {"X-Pocket3D-Shop-Page": "1", "Accept": "application/json"},
                signal: controller.signal,
            });
            if (!response.ok || !(response.headers.get("content-type") || "").includes("application/json"))
                throw new Error("Catalog response unavailable.");
            const data = await response.json();
            if (stopped || interrupted) return;
            if (!data || data.page !== page + 1 || typeof data.html !== "string" ||
                !Number.isSafeInteger(data.total) || data.total < 0 ||
                (data.next_url !== "" && !validNext(data.next_url, data.page + 1)))
                throw new Error("Unexpected catalog page.");

            // Render only the server's existing product-card template. A template
            // fragment is inert before the validated cards are attached.
            const template = document.createElement("template");
            template.innerHTML = data.html;
            const cards = Array.from(template.content.children);
            if (!cards.length || cards.length > 12 || cards.some(card =>
                !card.matches("article.product-card") || !productKey(card) || card.querySelector("script")))
                throw new Error("Unexpected product markup.");

            const batch = document.createDocumentFragment();
            for (const card of cards) {
                const key = productKey(card);
                if (seen.has(key)) continue;
                seen.add(key);
                batch.append(card);
            }
            grid.append(batch);
            page = data.page;
            grid.dataset.shopPage = String(page);
            grid.dataset.shopTotal = String(data.total);
            next = data.next_url;
            document.dispatchEvent(new CustomEvent("p3d:shop-cards-added", {detail: {container: grid}}));
            if (next) fallback.href = next;
            report(data.total, !next);
        } catch (_) {
            if (!stopped && !interrupted) {
                failed = true;
                status.textContent = "Couldn't load more products automatically.";
                fallback.href = url.href;
                fallback.hidden = false;
            }
        } finally {
            window.clearTimeout(timeout);
            pending = false;
            controller = null;
            grid.removeAttribute("aria-busy");
            progress.classList.remove("is-loading");
            if (!failed && !stopped) armObserver();
        }
    }

    // IntersectionObserver re-arms after each batch, including short grids.
    // Only one GET may be outstanding at a time.
    observer = new IntersectionObserver(entries => {
        if (entries.some(entry => entry.isIntersecting)) void loadNext();
    }, {rootMargin: "0px 0px 280px 0px", threshold: 0});

    pagination.hidden = true;
    progress.hidden = false;
    report(Number(grid.dataset.shopTotal));
    // The browser's bfcache normally keeps the appended DOM. If it cannot,
    // restore only the batches the customer previously browsed on Back/Forward.
    const saved = window.history.state?.p3dShopScroll;
    const isBack = window.performance?.getEntriesByType?.("navigation")?.[0]?.type === "back_forward";
    const limit = Math.ceil(Number(grid.dataset.shopTotal) / 12);
    if (isBack && saved?.filters === filters && Number.isInteger(saved.page) &&
        saved.page > 1 && saved.page <= limit && Number.isFinite(saved.y) && saved.y >= 0) {
        restoring = true;
        void (async () => {
            try {
                while (page < saved.page && next && !failed && !stopped) {
                    const previous = page;
                    await loadNext();
                    if (page === previous) break;
                }
                if (!stopped && !failed) window.requestAnimationFrame(() => {
                    if (!stopped) window.scrollTo(0, saved.y);
                });
            } finally {
                restoring = false;
                armObserver();
            }
        })();
    } else armObserver();

    // Do not allow an outgoing request to alter a cached/back-forward page.
    window.addEventListener("pagehide", () => {
        stopped = true;
        interrupted = true;
        try {
            window.history.replaceState({...window.history.state,
                p3dShopScroll: {filters, page, y: window.scrollY}}, "");
        } catch (_) { /* Browser history may be restricted. */ }
        observer.disconnect();
        controller?.abort();
    });
    window.addEventListener("pageshow", event => {
        if (event.persisted && stopped) {
            stopped = false;
            if (pending) return; // aborted request settles and re-arms
            if (!failed && next) {
                report(Number(grid.dataset.shopTotal));
                armObserver();
            }
        }
    });
});
