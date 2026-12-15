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
});
