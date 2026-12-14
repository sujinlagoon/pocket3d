document.addEventListener("DOMContentLoaded", () => {
    const sidebar = document.getElementById("studio-sidebar");
    const toggle = document.getElementById("sidebar-toggle");

    if (!sidebar || !toggle) {
        return;
    }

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
});