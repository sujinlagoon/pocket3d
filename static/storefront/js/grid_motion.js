"use strict";

// Pocket3D product-card entrance: a quiet wave, not a different grid layout.
// Nothing is hidden before an animation. No requests or navigation handlers.
(() => {
    if (typeof IntersectionObserver !== "function" ||
        typeof window.matchMedia !== "function") return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    if (reducedMotion.matches) return;

    // Returning to a catalog from a product should not replay its entrance.
    if (window.performance?.getEntriesByType?.("navigation")?.[0]?.type === "back_forward") return;

    const gridSelector = ".product-grid[data-quick-group]";
    const mobile = window.matchMedia("(max-width: 768px)");
    const seen = new WeakSet();
    const running = new Map();
    let disabled = false;

    function cancelCard(card) {
        const animation = running.get(card);
        if (!animation) return;
        running.delete(card);
        try { animation.cancel(); } catch (_) { /* Presentation only. */ }
    }

    function cancelAll() {
        for (const card of running.keys()) cancelCard(card);
    }

    function animateCard(card, index) {
        if (disabled || reducedMotion.matches || document.hidden ||
            !card.isConnected || card.contains(document.activeElement) ||
            typeof card.animate !== "function") return;

        // A maximum 120ms offset means no distant card waits for a long
        // animation chain. Smaller mobile lift keeps touch targets steady.
        const compact = mobile.matches;
        const delay = Math.min(index * (compact ? 26 : 30), compact ? 78 : 120);
        try {
            const animation = card.animate(
                [
                    { opacity: .78, transform: `translateY(${compact ? 6 : 9}px)` },
                    { opacity: 1, transform: "translateY(0)" },
                ],
                {
                    duration: compact ? 260 : 320,
                    delay,
                    easing: "cubic-bezier(.2,.75,.25,1)",
                    fill: "backwards",
                }
            );
            running.set(card, animation);
            const cleanup = () => {
                if (running.get(card) === animation) running.delete(card);
            };
            animation.finished.then(cleanup, cleanup);
        } catch (_) { /* Unsupported effects must never hide a product. */ }
    }

    const observer = new IntersectionObserver(entries => {
        const visible = entries.filter(entry => entry.isIntersecting);
        // Stable reading order among newly visible items, including responsive
        // rows. Already observed/animated cards never replay on scroll back.
        visible.sort((a, b) =>
            a.boundingClientRect.top - b.boundingClientRect.top ||
            a.boundingClientRect.left - b.boundingClientRect.left
        );
        visible.forEach((entry, index) => {
            const card = entry.target;
            observer.unobserve(card);
            if (seen.has(card)) return;
            seen.add(card);
            animateCard(card, index);
        });
    }, {threshold: .08});

    function registerGrid(grid) {
        if (disabled || reducedMotion.matches || !grid?.matches?.(gridSelector)) return;
        for (const card of grid.children) {
            if (!card.matches("article.product-card") || seen.has(card)) continue;
            // Re-observing an existing, not-yet-visible card is harmless.
            observer.observe(card);
        }
    }

    function initialize() {
        document.querySelectorAll(gridSelector).forEach(registerGrid);
    }
    // Defer script executes after parse; handle both current and late loading.
    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initialize, {once: true});
    } else {
        initialize();
    }

    // Continuous-scroll batches are registered with the same observer.
    document.addEventListener("p3d:shop-cards-added", event => registerGrid(event.detail?.container));

    // Cancel immediately if someone starts using a card during its entrance.
    function onInteraction(event) {
        const card = event.target?.closest?.(gridSelector + " > article.product-card");
        if (card) {
            seen.add(card);
            observer.unobserve(card);
            cancelCard(card);
        }
    }
    document.addEventListener("focusin", onInteraction);
    document.addEventListener("pointerdown", onInteraction, {passive: true});
    document.addEventListener("visibilitychange", () => {
        if (document.hidden) cancelAll();
    });
    window.addEventListener("pagehide", cancelAll);
    reducedMotion.addEventListener?.("change", event => {
        if (event.matches) {
            disabled = true;
            cancelAll();
            observer.disconnect();
        }
    });
})();
