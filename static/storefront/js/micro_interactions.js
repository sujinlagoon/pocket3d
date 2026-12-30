"use strict";

// Presentation only. Existing cart/wishlist scripts own all requests and state.
(() => {
    const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
    const motionEnabled = () => !preference.matches && !document.hidden;

    function visibleRect(element) {
        if (!element || !element.isConnected) return null;
        const rect = element.getBoundingClientRect();
        if (!rect.width || !rect.height || rect.bottom <= 0 || rect.right <= 0 ||
            rect.top >= window.innerHeight || rect.left >= window.innerWidth ||
            getComputedStyle(element).visibility === "hidden") return null;
        return rect;
    }

    function bagTarget() {
        // The notifications link shares the header's cart-header-link class;
        // only actual bag links have a data-cart-count descendant.
        const targets = document.querySelectorAll("[data-cart-drawer-trigger], .cart-header-link");
        for (const target of Array.from(targets).reverse()) {
            if (target.querySelector("[data-cart-count]") && visibleRect(target)) return target;
        }
        return null;
    }

    function animate(element, frames, options) {
        if (!motionEnabled() || !element || typeof element.animate !== "function") return null;
        try {
            return element.animate(frames, options);
        } catch {
            return null;
        }
    }

    function pulseBag(target) {
        const icon = target?.querySelector("svg") || target;
        animate(icon, [
            { transform: "scale(1)" },
            { transform: "scale(1.14)", offset: 0.42 },
            { transform: "scale(1)" },
        ], { duration: 240, easing: "ease-out" });
    }

    function captureCartSource(form, submitter) {
        if (!motionEnabled() || !form.hasAttribute("data-add-cart-form")) return null;
        try {
            const scope = form.closest(".product-card, .product-detail-grid");
            const image = scope?.querySelector("#main-product-image, .product-card-media img:not(.product-card-img-alt)");
            if (!image?.complete || !image.naturalWidth || !image.naturalHeight) return null;
            const rect = visibleRect(image) || visibleRect(submitter || form.querySelector("[data-add-cart-button]"));
            if (!rect) return null;

            // Copy already-decoded pixels; never preload or request another image.
            const canvas = document.createElement("canvas");
            canvas.width = canvas.height = 112;
            const context = canvas.getContext("2d");
            if (!context) return null;
            const scale = Math.min(112 / image.naturalWidth, 112 / image.naturalHeight);
            const width = image.naturalWidth * scale;
            const height = image.naturalHeight * scale;
            context.drawImage(image, (112 - width) / 2, (112 - height) / 2, width, height);
            return { canvas, rect };
        } catch {
            return null;
        }
    }

    async function flyToBag(source) {
        if (!motionEnabled()) return;
        let animation = null;
        let timeout;
        const flyer = source?.canvas;
        try {
            const target = bagTarget();
            if (!target) return;
            if (!flyer || typeof flyer.animate !== "function") {
                pulseBag(target);
                return;
            }
            const end = visibleRect(target);
            if (!end) return;
            const start = source.rect;
            const size = Math.max(48, Math.min(76, start.width, start.height));
            const x = Math.max(size / 2, Math.min(window.innerWidth - size / 2, start.left + start.width / 2));
            const y = Math.max(size / 2, Math.min(window.innerHeight - size / 2, start.top + start.height / 2));
            const dx = end.left + end.width / 2 - x;
            const dy = end.top + end.height / 2 - y;
            flyer.className = "p3d-cart-flyer";
            flyer.setAttribute("aria-hidden", "true");
            Object.assign(flyer.style, {
                left: (x - size / 2) + "px",
                top: (y - size / 2) + "px",
                width: size + "px",
                height: size + "px",
            });
            document.body.append(flyer);
            animation = animate(flyer, [
                { transform: "translate(0, 0) scale(1)", opacity: 1 },
                { transform: `translate(${dx * 0.5}px, ${dy * 0.5 - 28}px) scale(.83)`, opacity: 1, offset: 0.52 },
                { transform: `translate(${dx}px, ${dy}px) scale(.18)`, opacity: 0.15 },
            ], { duration: 380, easing: "cubic-bezier(.22,.7,.35,1)", fill: "both" });
            if (animation) {
                // Finite timeout ensures presentation can never block the drawer.
                await Promise.race([
                    animation.finished.catch(() => {}),
                    new Promise(resolve => { timeout = window.setTimeout(resolve, 450); }),
                ]);
            }
            pulseBag(target);
        } catch {
            // Motion failure must not turn a successful cart update into an error.
        } finally {
            window.clearTimeout(timeout);
            animation?.cancel();
            flyer?.remove();
        }
    }

    function heart(button, saved) {
        const icon = button?.querySelector("svg");
        if (!visibleRect(button) || !icon) return;
        animate(icon, saved ? [
            { transform: "scale(.88)" },
            { transform: "scale(1.3)", offset: 0.42 },
            { transform: "scale(1)" },
        ] : [
            { transform: "scale(1)" },
            { transform: "scale(.77)", offset: 0.45 },
            { transform: "scale(1)" },
        ], { duration: 280, easing: "cubic-bezier(.22,1,.36,1)" });
    }

    const pendingImages = new WeakMap();

    function watchImage(img, surface) {
        if (!surface) return;
        const pending = pendingImages.get(img);
        if (img.complete) {
            pending?.();
            return;
        }
        if (pending) return;
        function done() {
            surface.classList.remove("p3d-image-pending");
            img.removeEventListener("load", done);
            img.removeEventListener("error", done);
            pendingImages.delete(img);
        }
        pendingImages.set(img, done);
        img.addEventListener("load", done);
        img.addEventListener("error", done);
        surface.classList.add("p3d-image-pending");
        if (img.complete) done();
    }

    function initializeCardSkeletons(scope) {
        scope.querySelectorAll(".product-card-media").forEach(surface => {
            const primary = surface.querySelector("img:not(.product-card-img-alt)");
            if (primary) watchImage(primary, surface);
        });
    }

    function initializeImageSkeletons() {
        initializeCardSkeletons(document);
        const main = document.getElementById("main-product-image");
        if (main) {
            const surface = main.closest(".main-product-image");
            watchImage(main, surface);
            // Existing gallery swaps sources; inspect only these mutations,
            // never issue a request or modify the gallery's src/srcset.
            if (typeof MutationObserver === "function") {
                const observer = new MutationObserver(() => watchImage(main, surface));
                observer.observe(main, { attributes: true, attributeFilter: ["src", "srcset"] });
            }
        }
    }

    function initializeCelebration() {
        const section = document.querySelector("[data-order-celebration]");
        if (!section || !motionEnabled()) return;
        const key = section.dataset.orderCelebration;
        if (!key || !/^\d+$/.test(key)) return;
        const heading = section.querySelector("h1");
        const rect = visibleRect(heading);
        if (!rect || typeof heading.animate !== "function") return;
        try {
            const storageKey = "p3d-celebrated-orders";
            const stored = JSON.parse(sessionStorage.getItem(storageKey) || "[]");
            const seen = Array.isArray(stored) ? stored.filter(value => typeof value === "string") : [];
            if (seen.includes(key)) return;
            sessionStorage.setItem(storageKey, JSON.stringify([...seen.slice(-19), key]));
        } catch {
            // Private browsing/storage restrictions do not affect checkout.
        }

        const layer = document.createElement("div");
        layer.className = "p3d-celebration";
        layer.setAttribute("aria-hidden", "true");
        layer.style.left = (rect.left + rect.width / 2) + "px";
        layer.style.top = (rect.top + rect.height / 2) + "px";
        document.body.append(layer);

        const count = window.innerWidth <= 768 ? 10 : 14;
        const colors = ["var(--color-accent)", "var(--color-accent-secondary)", "var(--color-accent-lavender)", "#d6a84b"];
        for (let i = 0; i < count; i++) {
            const piece = document.createElement("span");
            piece.className = "p3d-celebration-piece";
            piece.style.backgroundColor = colors[i % colors.length];
            layer.append(piece);
            const angle = Math.PI * 2 * i / count;
            const x = Math.cos(angle) * (54 + (i % 3) * 28);
            const y = Math.sin(angle) * 78 - 20;
            const spin = i % 2 ? 150 : -150;
            animate(piece, [
                { transform: "translate(0,0) scale(.4)", opacity: 0 },
                { transform: `translate(${x * 0.8}px,${y}px) rotate(${spin / 2}deg) scale(1)`, opacity: 1, offset: 0.35 },
                { transform: `translate(${x}px,${y + 48}px) rotate(${spin}deg) scale(.65)`, opacity: 0 },
            ], { duration: 780 + (i % 3) * 65, easing: "ease-out", fill: "both" });
        }
        window.setTimeout(() => layer.remove(), 1050);
    }

    window.Pocket3DMotion = { motionEnabled, captureCartSource, flyToBag, heart };
    document.addEventListener("p3d:shop-cards-added", event => {
        const container = event.detail?.container;
        if (container && typeof container.querySelectorAll === "function") initializeCardSkeletons(container);
    });
    document.addEventListener("DOMContentLoaded", () => {
        initializeImageSkeletons();
        initializeCelebration();
    });
})();
