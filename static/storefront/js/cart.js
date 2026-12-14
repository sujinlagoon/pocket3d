"use strict";

document.addEventListener("DOMContentLoaded", () => {

    initializeCartForms();
    initializeQuantityControls();
    initializeCartAvailability();

});


function initializeQuantityControls() {

    document.addEventListener("click", (event) => {

        const button = event.target.closest(
            "[data-quantity-step]"
        );

        if (!button) return;

        const control = button.closest(
            "[data-quantity-control]"
        );

        const input = control?.querySelector(
            'input[name="quantity"]'
        );

        if (!input) return;

        const step = Number(
            button.dataset.quantityStep
        );

        const minimum = Number(input.min || 1);
        const maximum = Number(input.max || 100);

        const current = Number(input.value) || minimum;

        const next = Math.max(
            minimum,
            Math.min(maximum, current + step)
        );

        input.value = next;

        input.dispatchEvent(
            new Event("change", {
                bubbles: true
            })
        );

    });

}


function initializeCartForms() {

    let requestInProgress = false;

    document.addEventListener("submit", async (event) => {

        const form = event.target.closest(
            "[data-cart-form]"
        );

        if (!form) return;

        event.preventDefault();

        if (requestInProgress) return;

        if (!form.reportValidity()) return;

        const confirmation = form.dataset.cartConfirm;

        if (
            confirmation &&
            !window.confirm(confirmation)
        ) {
            return;
        }

        const formData = new FormData(form);

        const buttons = Array.from(
            form.querySelectorAll("button")
        );

        const originalStates = buttons.map(
            button => button.disabled
        );

        requestInProgress = true;

        form.classList.add("is-loading");

        form.setAttribute("aria-busy", "true");

        buttons.forEach(button => {

            button.disabled = true;

        });

        try {

            const response = await fetch(
                form.action,
                {
                    method: "POST",

                    credentials: "same-origin",

                    headers: {
                        "X-Requested-With": "XMLHttpRequest",
                        "Accept": "application/json"
                    },

                    body: formData
                }
            );

            const contentType = (
                response.headers.get("content-type") || ""
            );

            if (!contentType.includes("application/json")) {

                if (response.status === 403) {

                    throw new Error(
                        "Request denied. Refresh the page and try again."
                    );

                }

                throw new Error(
                    "Unable to update your shopping bag."
                );

            }

            const data = await response.json();

            if (Number.isInteger(data.cart_count)) {

                updateCartCount(data.cart_count);

            }

            const cartContent = document.getElementById(
                "cart-content"
            );

            if (
                cartContent &&
                typeof data.html === "string"
            ) {

                cartContent.innerHTML = data.html;

            }

            if (!response.ok || !data.success) {

                showCartToast(
                    data.message || "Unable to update your bag.",
                    true
                );

                return;

            }

            showCartToast(
                data.message,
                false,
                form.hasAttribute("data-add-cart-form")
            );

        } catch (error) {

            showCartToast(
                error.message || "Something went wrong.",
                true
            );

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

    document.querySelectorAll(
        "[data-cart-count]"
    ).forEach(element => {

        element.textContent = String(count);

        element.hidden = count === 0;

    });

}


function initializeCartAvailability() {

    const select = document.getElementById(
        "variant-select"
    );

    if (select) {

        select.addEventListener(
            "change",
            refreshAddCartAvailability
        );

    }

    refreshAddCartAvailability();

}


function refreshAddCartAvailability() {

    const form = document.querySelector(
        "[data-add-cart-form]"
    );

    const select = document.getElementById(
        "variant-select"
    );

    const dataElement = document.getElementById(
        "product-variants-data"
    );

    if (!form || !select || !dataElement) return;

    if (form.classList.contains("is-loading")) return;

    let variants;

    try {

        variants = JSON.parse(
            dataElement.textContent
        );

    } catch {

        return;

    }

    const button = form.querySelector(
        "[data-add-cart-button]"
    );

    const label = form.querySelector(
        "[data-add-cart-label]"
    );

    if (!button || !label) return;

    const selected = variants.find(
        variant => String(variant.id) === select.value
    );

    const available = Boolean(
        selected && selected.available
    );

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


function showCartToast(
    message,
    isError = false,
    showBagLink = false
) {

    document.getElementById(
        "cart-toast"
    )?.remove();

    window.clearTimeout(cartToastTimer);

    const toast = document.createElement("div");

    toast.id = "cart-toast";

    toast.className = (
        isError
            ? "cart-toast is-error"
            : "cart-toast"
    );

    toast.setAttribute(
        "role",
        isError ? "alert" : "status"
    );

    const text = document.createElement("div");

    text.textContent = message;

    toast.appendChild(text);

    if (showBagLink) {

        const bagLink = document.querySelector(
            ".cart-header-link"
        );

        if (bagLink) {

            const link = document.createElement("a");

            link.href = bagLink.href;

            link.textContent = "View shopping bag →";

            toast.appendChild(link);

        }

    }

    const close = document.createElement("button");

    close.type = "button";

    close.className = "cart-toast-close";

    close.textContent = "Dismiss";

    close.addEventListener("click", () => {

        toast.remove();

    });

    toast.appendChild(close);

    document.body.appendChild(toast);

    if (!isError && !showBagLink) {

        cartToastTimer = window.setTimeout(() => {

            toast.remove();

        }, 5000);

    }

}