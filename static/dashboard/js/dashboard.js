"use strict";

document.addEventListener("DOMContentLoaded", () => {
    const body = document.body;
    const sidebar = document.getElementById("studio-sidebar");
    const toggle = document.getElementById("sidebar-toggle");
    const collapseBtn = document.getElementById("sidebar-collapse");

    if (collapseBtn && body) {
        try {
            if (window.sessionStorage.getItem("p3d_studio_collapsed") === "1") {
                body.classList.add("is-sidebar-collapsed");
                collapseBtn.setAttribute("aria-expanded", "false");
            }
        } catch {
            // ignore storage errors
        }

        collapseBtn.addEventListener("click", () => {
            const collapsed = body.classList.toggle("is-sidebar-collapsed");
            collapseBtn.setAttribute("aria-expanded", String(!collapsed));
            try {
                window.sessionStorage.setItem("p3d_studio_collapsed", collapsed ? "1" : "0");
            } catch {
                // ignore storage errors
            }
        });
    }

    if (sidebar && toggle) {
        function setSidebar(open) {
            sidebar.classList.toggle("is-open", open);
            toggle.setAttribute("aria-expanded", String(open));
        }

        toggle.addEventListener("click", () => {
            setSidebar(!sidebar.classList.contains("is-open"));
        });

        document.addEventListener("click", (event) => {
            if (
                window.innerWidth <= 900 &&
                !sidebar.contains(event.target) &&
                !toggle.contains(event.target)
            ) {
                setSidebar(false);
            }
        });

        document.addEventListener("keydown", (event) => {
            if (event.key === "Escape") {
                setSidebar(false);
            }
        });

        window.addEventListener("resize", () => {
            if (window.innerWidth > 900) {
                setSidebar(false);
            }
        });
    }

    const CHECK_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>';

    document.addEventListener("click", async (event) => {
        const copyBtn = event.target.closest("[data-copy-text]");
        if (!copyBtn) {
            return;
        }
        const value = copyBtn.getAttribute("data-copy-text") || "";
        if (!value) {
            return;
        }
        const originalHtml = copyBtn.innerHTML;
        try {
            if (navigator.clipboard && navigator.clipboard.writeText) {
                await navigator.clipboard.writeText(value);
            }
            copyBtn.innerHTML = CHECK_ICON;
            copyBtn.classList.add("is-copied");
            window.setTimeout(() => {
                copyBtn.innerHTML = originalHtml;
                copyBtn.classList.remove("is-copied");
            }, 1500);
        } catch {
            // clipboard denied; ignore gracefully
        }
    });

    initializeStudioImageCompare();
});


function initializeStudioImageCompare() {
    const dialog = document.getElementById("studio-image-compare-dialog");
    if (!dialog) {
        return;
    }
    const origImg = dialog.querySelector("[data-compare-orig-img]");
    const optImg = dialog.querySelector("[data-compare-opt-img]");
    const origMeta = dialog.querySelector("[data-compare-orig-meta]");
    const optMeta = dialog.querySelector("[data-compare-opt-meta]");
    const zoomBtn = dialog.querySelector("[data-compare-zoom-toggle]");
    const closeBtns = dialog.querySelectorAll("[data-compare-close]");
    const panes = dialog.querySelectorAll(".studio-compare-pane");

    function close() {
        dialog.hidden = true;
        panes.forEach(p => p.classList.remove("is-zoomed"));
        if (zoomBtn) {
            zoomBtn.setAttribute("aria-pressed", "false");
            zoomBtn.textContent = "Zoom 1.6x";
        }
    }

    document.addEventListener("click", (event) => {
        const trigger = event.target.closest("[data-compare-trigger]");
        if (!trigger) {
            return;
        }
        event.preventDefault();
        if (origImg) origImg.src = trigger.getAttribute("data-orig-url") || "";
        if (optImg) optImg.src = trigger.getAttribute("data-opt-url") || trigger.getAttribute("data-orig-url") || "";
        if (origMeta) origMeta.textContent = trigger.getAttribute("data-orig-meta") || "";
        if (optMeta) optMeta.textContent = trigger.getAttribute("data-opt-meta") || "";
        dialog.hidden = false;
    });

    closeBtns.forEach(btn => btn.addEventListener("click", close));
    dialog.addEventListener("click", (event) => {
        if (event.target === dialog) {
            close();
        }
    });
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && !dialog.hidden) {
            close();
        }
    });

    if (zoomBtn) {
        zoomBtn.addEventListener("click", () => {
            const next = zoomBtn.getAttribute("aria-pressed") !== "true";
            zoomBtn.setAttribute("aria-pressed", String(next));
            zoomBtn.textContent = next ? "Reset Zoom" : "Zoom 1.6x";
            panes.forEach(p => p.classList.toggle("is-zoomed", next));
        });
    }
}
