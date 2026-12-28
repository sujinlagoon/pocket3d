// Build the optional navigation from the saved, sanitized CMS headings.
// No HTML injection, external dependencies, content changes or storage.
(() => {
    "use strict";

    const root = document.querySelector(".p3d-cms-legal");
    if (!root) return;
    const nav = root.querySelector("[data-cms-toc]");
    const list = root.querySelector("[data-cms-toc-links]");
    const body = root.querySelector("[data-cms-body]");
    if (!nav || !list || !body) return;

    const headings = Array.from(body.querySelectorAll("h2"))
        .filter((heading) => heading.textContent.trim());
    if (headings.length < 2) return;

    const details = nav.querySelector("details");
    if (!details) return;
    const wide = window.matchMedia("(min-width: 900px)");
    details.open = wide.matches;

    const fragment = document.createDocumentFragment();
    headings.forEach((heading, index) => {
        let id = "p3d-policy-section-" + (index + 1);
        while (document.getElementById(id)) id += "-heading";
        heading.id = id;
        const li = document.createElement("li");
        const link = document.createElement("a");
        link.href = "#" + id;
        link.textContent = heading.textContent.trim();
        link.addEventListener("click", () => {
            if (!wide.matches) details.open = false;
        });
        li.appendChild(link);
        fragment.appendChild(li);
    });

    list.appendChild(fragment);
    const layout = nav.parentElement;
    if (layout) layout.classList.add("has-cms-toc");
    nav.hidden = false;

    // A deep link may have been opened before the heading IDs existed.
    const current = headings.find((heading) => window.location.hash === "#" + heading.id);
    if (current) window.requestAnimationFrame(() => current.scrollIntoView());
})();
