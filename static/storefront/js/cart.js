"use strict";

document.addEventListener("DOMContentLoaded", () => {

    initializeCartDrawer();
    initializeCartForms();
    initializeQuantityControls();
    initializeCartAvailability();

});


let openCartDrawerFn = null;


function initializeCartDrawer() {

    const drawer = document.getElementById("cart-drawer");
    const body = document.getElementById("cart-drawer-body");

    if (!drawer || !body) {
        return;
    }

    const cartUrl = drawer.dataset.cartUrl || "/cart/";
    const closeButtons = drawer.querySelectorAll("[data-cart-drawer-close]");
    let lastTrigger = null;
    let closeTimer;
    let focusTimer;
    let loadVersion = 0;

    function showSkeleton() {
        const row = '<div class="p3d-skeleton-row">' +
            '<div class="p3d-skeleton p3d-skeleton-thumb"></div>' +
            '<div class="p3d-skeleton-copy">' +
            '<div class="p3d-skeleton p3d-skeleton-line"></div>' +
            '<div class="p3d-skeleton p3d-skeleton-line short"></div>' +
            '</div></div>';
        body.innerHTML = '<span class="sr-only">Loading your bag…</span>' +
            '<div class="p3d-drawer-loading" aria-hidden="true">' + row + row + '</div>';
    }

    async function loadDrawerContent() {
        const version = ++loadVersion;
        showSkeleton();
        body.setAttribute("aria-busy", "true");
        try {
            const response = await fetch(cartUrl, { credentials: "same-origin" });
            if (!response.ok) {
                throw new Error("Unable to load bag.");
            }
            const html = await response.text();
            if (version !== loadVersion) return;
            const parsed = new DOMParser().parseFromString(html, "text/html");
            const cartContent = parsed.getElementById("cart-content");
            if (cartContent) {
                body.innerHTML = cartContent.innerHTML;
            } else {
                body.innerHTML = '<p class="muted">Unable to preview bag right now.</p>';
            }
        } catch {
            if (version === loadVersion) {
                body.innerHTML = `<p class="muted">Unable to load your bag. <a href="${cartUrl}" class="text-link">Open full bag page &rarr;</a></p>`;
            }
        } finally {
            if (version === loadVersion) body.removeAttribute("aria-busy");
        }
    }

    function openDrawer(trigger, skipFetch = false) {
        window.clearTimeout(closeTimer);
        window.clearTimeout(focusTimer);
        drawer.classList.remove("is-closing");
        lastTrigger = trigger || null;
        drawer.hidden = false;
        if (!skipFetch) {
            loadDrawerContent();
        } else {
            // Do not let an older drawer GET overwrite fresh POST content.
            ++loadVersion;
            body.removeAttribute("aria-busy");
        }
        const closeBtn = drawer.querySelector("button[data-cart-drawer-close]");
        if (closeBtn) {
            focusTimer = window.setTimeout(() => {
                if (!drawer.hidden && !drawer.classList.contains("is-closing")) closeBtn.focus();
            }, 40);
        }
    }

    function closeDrawer() {
        if (drawer.hidden || drawer.classList.contains("is-closing")) return;
        window.clearTimeout(focusTimer);
        const finish = () => {
            drawer.hidden = true;
            drawer.classList.remove("is-closing");
            if (lastTrigger?.isConnected && typeof lastTrigger.focus === "function") {
                lastTrigger.focus();
            }
        };
        if (window.Pocket3DMotion?.motionEnabled()) {
            drawer.classList.add("is-closing");
            closeTimer = window.setTimeout(finish, 200);
        } else {
            finish();
        }
    }

    openCartDrawerFn = openDrawer;

    document.addEventListener("click", event => {
        const trigger = event.target.closest("[data-cart-drawer-trigger], a.cart-header-link");
        if (!trigger) return;

        const isExplicitTrigger = trigger.hasAttribute("data-cart-drawer-trigger");
        let isCartLink = false;
        if (trigger.tagName === "A") {
            try {
                isCartLink = new URL(trigger.href, window.location.origin).pathname === new URL(cartUrl, window.location.origin).pathname;
            } catch {
                isCartLink = false;
            }
        }

        if (!isExplicitTrigger && !isCartLink) return;
        if (document.getElementById("cart-content")) return;

        event.preventDefault();
        openDrawer(trigger, false);
    });

    closeButtons.forEach(btn => btn.addEventListener("click", closeDrawer));

    document.addEventListener("keydown", event => {
        if (event.key === "Escape" && !drawer.hidden) {
            closeDrawer();
        }
    });

}


function initializeQuantityControls() {

    document.addEventListener("click", (event) => {

        const button = event.target.closest("[data-quantity-step]");
        if (!button) return;

        const control = button.closest("[data-quantity-control]");
        const input = control?.querySelector('input[name="quantity"]');
        if (!input) return;

        const step = Number(button.dataset.quantityStep);
        const minimum = Number(input.min || 1);
        const maximum = Number(input.max || 100);
        const current = Number(input.value) || minimum;
        const next = Math.max(minimum, Math.min(maximum, current + step));

        input.value = next;
        input.dispatchEvent(new Event("change", { bubbles: true }));

    });

}


function initializeCartForms() {

    let requestInProgress = false;

    document.addEventListener("submit", async (event) => {

        const form = event.target.closest("[data-cart-form]");
        if (!form) return;

        event.preventDefault();

        if (requestInProgress) return;
        if (!form.reportValidity()) return;

        const confirmation = form.dataset.cartConfirm;
        if (confirmation && !window.confirm(confirmation)) {
            return;
        }

        const formData = new FormData(form);
        const submitter = event.submitter || form.querySelector("[data-add-cart-button]");
        const motionSource = window.Pocket3DMotion?.captureCartSource(form, submitter);
        const buttons = Array.from(form.querySelectorAll("button"));
        const originalStates = buttons.map(button => button.disabled);

        requestInProgress = true;
        form.classList.add("is-loading");
        form.setAttribute("aria-busy", "true");
        buttons.forEach(button => {
            button.disabled = true;
        });

        try {
            const response = await fetch(form.action, {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "X-Requested-With": "XMLHttpRequest",
                    "Accept": "application/json"
                },
                body: formData
            });

            const contentType = response.headers.get("content-type") || "";
            if (!contentType.includes("application/json")) {
                if (response.status === 403) {
                    throw new Error("Request denied. Refresh the page and try again.");
                }
                throw new Error("Unable to update your shopping bag.");
            }

            const data = await response.json();

            if (Number.isInteger(data.cart_count)) {
                updateCartCount(data.cart_count);
            }

            const cartContent = document.getElementById("cart-content");
            const drawerBody = document.getElementById("cart-drawer-body");

            if (typeof data.html === "string") {
                if (cartContent) {
                    cartContent.innerHTML = data.html;
                }
                if (drawerBody) {
                    drawerBody.innerHTML = data.html;
                }
            }

            if (!response.ok || !data.success) {
                showCartToast(data.message || "Unable to update your bag.", true);
                return;
            }

            const isAddForm = form.hasAttribute("data-add-cart-form");
            // Only after the existing server-confirmed successful add.
            // The optional visual has a bounded duration and no extra request.
            if (isAddForm && !cartContent && typeof openCartDrawerFn === "function" && typeof data.html === "string") {
                await window.Pocket3DMotion?.flyToBag(motionSource);
                openCartDrawerFn(submitter || document.activeElement, true);
            }

            showCartToast(data.message, false, isAddForm);

        } catch (error) {
            showCartToast(error.message || "Something went wrong.", true);
        } finally {
            requestInProgress = false;
            form.classList.remove("is-loading");
            form.removeAttribute("aria-busy");
            buttons.forEach((button, index) => {
                button.disabled = originalStates[index];
            });
            refreshAddCartAvailability();
        }

    });

}


function updateCartCount(count) {

    document.querySelectorAll("[data-cart-count]").forEach(element => {
        element.textContent = String(count);
        element.hidden = count === 0;
    });

}


function initializeCartAvailability() {

    const select = document.getElementById("variant-select");
    if (select) {
        select.addEventListener("change", refreshAddCartAvailability);
    }
    refreshAddCartAvailability();

}


function refreshAddCartAvailability() {

    const form = document.querySelector("[data-add-cart-form]");
    const select = document.getElementById("variant-select");
    const dataElement = document.getElementById("product-variants-data");

    if (!form || !select || !dataElement) return;
    if (form.classList.contains("is-loading")) return;

    let variants;
    try {
        variants = JSON.parse(dataElement.textContent);
    } catch {
        return;
    }

    const button = form.querySelector("[data-add-cart-button]");
    const label = form.querySelector("[data-add-cart-label]");
    if (!button || !label) return;

    const selected = variants.find(variant => String(variant.id) === select.value);
    const available = Boolean(selected && selected.available);

    button.disabled = !available;

    if (!selected) {
        label.textContent = "Select an option";
    } else if (!available) {
        label.textContent = "Unavailable";
    } else {
        label.textContent = "Add to bag";
    }

}


let cartToastTimer;


function showCartToast(message, isError = false, showBagLink = false) {

    document.getElementById("cart-toast")?.remove();
    window.clearTimeout(cartToastTimer);

    const toast = document.createElement("div");
    toast.id = "cart-toast";
    toast.className = isError ? "cart-toast is-error" : "cart-toast";
    toast.setAttribute("role", isError ? "alert" : "status");

    const text = document.createElement("div");
    text.textContent = message;
    toast.appendChild(text);

    if (showBagLink) {
        const bagLink = document.querySelector('.cart-header-link[href*="/cart"]');
        if (bagLink) {
            const link = document.createElement("a");
            link.href = bagLink.href;
            link.textContent = "View shopping bag \u2192";
            toast.appendChild(link);
        }
    }

    const close = document.createElement("button");
    close.type = "button";
    close.className = "cart-toast-close";
    close.textContent = "Dismiss";
    close.addEventListener("click", () => toast.remove());
    toast.appendChild(close);

    document.body.appendChild(toast);

    if (!isError) {
        cartToastTimer = window.setTimeout(() => toast.remove(), 4500);
    }

}
