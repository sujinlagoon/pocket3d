"use strict";

// No requests, overlays, artificial waits or navigation interception.
// A fast/cached page may finish before this indicator ever becomes visible.
(() => {
    const loader = document.querySelector("[data-print-loader]");
    if (!loader || document.readyState === "complete" || document.hidden) return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    if (reducedMotion.matches) return;

    let showTimer;
    let expiryTimer;
    let stopped = false;

    function stop() {
        if (stopped) return;
        stopped = true;
        window.clearTimeout(showTimer);
        window.clearTimeout(expiryTimer);
        loader.hidden = true;
        window.removeEventListener("load", stop);
        window.removeEventListener("pageshow", stop);
        window.removeEventListener("pagehide", stop);
        window.removeEventListener("pointerdown", stop, true);
        window.removeEventListener("keydown", stop, true);
        document.removeEventListener("visibilitychange", onVisibility);
        reducedMotion.removeEventListener?.("change", onMotion);
    }

    function onVisibility() {
        if (document.hidden) stop();
    }
    function onMotion(event) {
        if (event.matches) stop();
    }

    window.addEventListener("load", stop, { once: true });
    window.addEventListener("pageshow", stop, { once: true });
    window.addEventListener("pagehide", stop, { once: true });
    window.addEventListener("pointerdown", stop, { capture: true, once: true });
    window.addEventListener("keydown", stop, { capture: true, once: true });
    document.addEventListener("visibilitychange", onVisibility);
    reducedMotion.addEventListener?.("change", onMotion);

    // A short threshold avoids a flash on fast loads; it never delays the page.
    showTimer = window.setTimeout(() => {
        if (stopped || document.readyState === "complete" || document.hidden || reducedMotion.matches) {
            stop();
            return;
        }
        loader.hidden = false;
    }, 160);
    expiryTimer = window.setTimeout(stop, 3500);
    // Defend against completing between the initial check and the listeners.
    if (document.readyState === "complete") stop();
})();
