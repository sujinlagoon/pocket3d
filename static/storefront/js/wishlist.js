"use strict";

(() => {

    let requestInProgress = false;
    let toastTimer;

    document.addEventListener("submit", handleSubmit);


    async function handleSubmit(event) {

        const form = event.target.closest(
            "[data-wishlist-form]"
        );

        if (!form) return;

        event.preventDefault();

        if (requestInProgress) return;

        const buttons = Array.from(
            form.querySelectorAll("button")
        );

        const originalStates = buttons.map(
            button => button.disabled
        );

        const formData = new FormData(form);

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
                    "Unable to update your wishlist."
                );

            }

            const data = await response.json();

            if (
                response.status === 401 &&
                data.login_url
            ) {

                window.location.assign(
                    data.login_url
                );

                return;

            }

            if (!response.ok || !data.success) {

                showToast(
                    data.message || "Unable to update wishlist.",
                    true
                );

                return;

            }

            if (Number.isInteger(data.wishlist_count)) {

                updateWishlistCount(
                    data.wishlist_count
                );

            }

            if (Number.isInteger(data.cart_count)) {

                updateCartCount(
                    data.cart_count
                );

            }

            if (
                Number.isInteger(data.product_id) &&
                typeof data.saved === "boolean"
            ) {

                updateHeartButtons(
                    data.product_id,
                    data.saved,
                    form
                );

                if (!data.saved) {

                    removeWishlistCard(
                        data.product_id
                    );

                }

            }

            showToast(
                data.message,
                false,
                data.saved === true,
                Number.isInteger(data.cart_count)
            );

        } catch (error) {

            showToast(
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

        }

    }


    function updateWishlistCount(count) {

        document.querySelectorAll(
            "[data-wishlist-count]"
        ).forEach(element => {

            element.textContent = String(count);

            if (
                element.closest(".wishlist-header-link")
            ) {

                element.hidden = count === 0;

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


    function updateHeartButtons(productId, saved, sourceForm) {

        document.querySelectorAll(
            "[data-wishlist-heart]"
        ).forEach(form => {

            if (
                Number(form.dataset.productId)
                !== productId
            ) return;

            const button = form.querySelector(
                ".wishlist-heart"
            );

            if (!button) return;
            const changed = button.classList.contains("is-saved") !== saved;

            form.action = saved
                ? form.dataset.removeUrl
                : form.dataset.addUrl;

            button.classList.toggle(
                "is-saved",
                saved
            );

            button.setAttribute(
                "aria-pressed",
                String(saved)
            );

            const label = saved
                ? "Remove from wishlist"
                : "Save to wishlist";

            button.setAttribute(
                "aria-label",
                label
            );

            button.title = label;
            if (changed && form === sourceForm) {
                window.Pocket3DMotion?.heart(button, saved);
            }

        });

    }


    function removeWishlistCard(productId) {

        const page = document.querySelector(
            "[data-wishlist-page]"
        );

        if (!page) return;

        page.querySelectorAll(
            "[data-wishlist-item]"
        ).forEach(item => {

            if (
                Number(item.dataset.productId)
                === productId
            ) {

                item.remove();

            }

        });

        const remaining = page.querySelectorAll(
            "[data-wishlist-item]"
        ).length;

        const empty = page.querySelector(
            "[data-wishlist-empty]"
        );

        const heading = page.querySelector(
            "[data-wishlist-heading]"
        );

        if (empty) {

            empty.hidden = remaining > 0;

        }

        if (heading) {

            heading.hidden = remaining === 0;

        }

    }


    function showToast(
        message,
        isError = false,
        showWishlistLink = false,
        showCartLink = false
    ) {

        document.getElementById(
            "wishlist-toast"
        )?.remove();

        window.clearTimeout(toastTimer);

        const toast = document.createElement("div");

        toast.id = "wishlist-toast";

        toast.className = isError
            ? "wishlist-toast is-error"
            : "wishlist-toast";

        toast.setAttribute(
            "role",
            isError ? "alert" : "status"
        );

        const text = document.createElement("div");

        text.textContent = message;

        toast.appendChild(text);

        const sourceLink = showCartLink
            ? document.querySelector(".cart-header-link")
            : showWishlistLink
                ? document.querySelector(".wishlist-header-link")
                : null;

        if (sourceLink) {

            const link = document.createElement("a");

            link.href = sourceLink.href;

            link.textContent = showCartLink
                ? "View shopping bag →"
                : "View wishlist →";

            toast.appendChild(link);

        }

        const close = document.createElement("button");

        close.type = "button";

        close.textContent = "Dismiss";

        close.addEventListener("click", () => {

            toast.remove();

        });

        toast.appendChild(close);

        document.body.appendChild(toast);

        if (
            !isError &&
            !showWishlistLink &&
            !showCartLink
        ) {

            toastTimer = window.setTimeout(() => {

                toast.remove();

            }, 5000);

        }

    }

})();