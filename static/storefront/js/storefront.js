"use strict";

document.addEventListener("DOMContentLoaded", () => {

    initializeNavigation();
    initializeScrollReveal();
    initializeProductGallery();
    initializeProductVariants();

});


function initializeNavigation() {

    const toggle = document.getElementById(
        "menu-toggle"
    );

    const navigation = document.getElementById(
        "main-navigation"
    );

    if (!toggle || !navigation) {
        return;
    }

    function closeMenu() {

        navigation.classList.remove("is-open");

        toggle.setAttribute(
            "aria-expanded",
            "false"
        );

    }

    toggle.addEventListener("click", () => {

        const isOpen = navigation.classList.toggle(
            "is-open"
        );

        toggle.setAttribute(
            "aria-expanded",
            String(isOpen)
        );

    });

    navigation.querySelectorAll("a").forEach(link => {

        link.addEventListener("click", closeMenu);

    });

    document.addEventListener("keydown", event => {

        if (
            event.key === "Escape" &&
            navigation.classList.contains("is-open")
        ) {

            closeMenu();
            toggle.focus();

        }

    });

    document.addEventListener("click", event => {

        if (
            !navigation.contains(event.target) &&
            !toggle.contains(event.target)
        ) {
            closeMenu();
        }

    });

}


function initializeScrollReveal() {

    const reducedMotion = window.matchMedia(
        "(prefers-reduced-motion: reduce)"
    ).matches;

    if (
        reducedMotion ||
        !("IntersectionObserver" in window)
    ) {
        return;
    }

    const elements = document.querySelectorAll(
        "[data-reveal]"
    );

    const observer = new IntersectionObserver(
        entries => {

            entries.forEach(entry => {

                if (entry.isIntersecting) {

                    entry.target.classList.add(
                        "is-visible"
                    );

                    observer.unobserve(entry.target);

                }

            });

        },
        {
            threshold: 0.05
        }
    );

    elements.forEach(element => {

        element.classList.add("reveal-ready");

        observer.observe(element);

    });

}


function initializeProductGallery() {

    const mainImage = document.getElementById(
        "main-product-image"
    );

    if (!mainImage) {
        return;
    }

    const thumbnails = document.querySelectorAll(
        "[data-gallery-image]"
    );

    thumbnails.forEach(thumbnail => {

        thumbnail.addEventListener("click", () => {

            mainImage.src = thumbnail.dataset.galleryImage;

            mainImage.alt =
                thumbnail.dataset.galleryAlt || "";

            thumbnails.forEach(item => {

                item.classList.remove("selected");

                item.setAttribute(
                    "aria-pressed",
                    "false"
                );

            });

            thumbnail.classList.add("selected");

            thumbnail.setAttribute(
                "aria-pressed",
                "true"
            );

        });

    });

}


function initializeProductVariants() {

    const select = document.getElementById(
        "variant-select"
    );

    const dataElement = document.getElementById(
        "product-variants-data"
    );

    const detail = document.getElementById(
        "product-detail"
    );

    if (!select || !dataElement || !detail) {
        return;
    }

    const variants = JSON.parse(
        dataElement.textContent
    );

    const price = document.getElementById(
        "selected-price"
    );

    const originalPrice = document.getElementById(
        "original-price"
    );

    const originalDiscount = document.getElementById(
        "original-discount"
    );

    const availability = document.getElementById(
        "availability"
    );

    const availabilityDot = availability.querySelector(
        ".availability-dot"
    );

    const availabilityText = availability.querySelector(
        "span:last-child"
    );

    const variantInfo = document.getElementById(
        "selected-variant-info"
    );

    const colorSwatch = document.getElementById(
        "variant-color-swatch"
    );

    const description = document.getElementById(
        "variant-description"
    );

    const initialPrice = price.textContent.trim();
    const initialOriginal = originalPrice ? originalPrice.textContent.trim() : "";
    const initialDiscount = originalDiscount ? originalDiscount.textContent.trim() : "";
    const initialHidden = !originalPrice || originalPrice.hidden;

    const madeToOrder =
        availability.dataset.madeToOrder === "true";

    const currency = new Intl.NumberFormat(
        "en-IN",
        {
            style: "currency",
            currency: "INR",
            minimumFractionDigits: 2
        }
    );

    function updateAvailability(
        available,
        message
    ) {

        availabilityDot.classList.toggle(
            "available",
            available
        );

        availabilityDot.classList.toggle(
            "unavailable",
            !available
        );

        availabilityText.textContent = message;

    }

    function updateVariant() {

        const variant = variants.find(
            item => String(item.id) === select.value
        );

        if (!variant) {

            price.textContent = initialPrice;
            if (originalPrice) { originalPrice.textContent = initialOriginal; originalPrice.hidden = initialHidden; }
            if (originalDiscount) { originalDiscount.textContent = initialDiscount; originalDiscount.hidden = initialHidden; }

            variantInfo.hidden = true;

            const anyAvailable = variants.some(
                item => item.available
            );

            updateAvailability(
                anyAvailable,
                anyAvailable
                    ? "Select an option to check availability"
                    : "Currently unavailable"
            );

            return;

        }

        price.textContent = currency.format(
            Number(variant.price)
        );

        if (originalPrice) {
            originalPrice.hidden = !variant.original_price;
            if (variant.original_price) originalPrice.textContent = currency.format(Number(variant.original_price));
        }

        if (originalDiscount) {
            originalDiscount.hidden = !variant.original_price;
            if (variant.original_price) originalDiscount.textContent = `${variant.discount}% OFF`;
        }

        description.textContent = [
            variant.color,
            variant.size,
            variant.material
        ].filter(Boolean).join(" / ");

        variantInfo.hidden = false;

        if (
            /^#[0-9A-Fa-f]{6}$/.test(
                variant.color_hex || ""
            )
        ) {

            colorSwatch.style.backgroundColor =
                variant.color_hex;

            colorSwatch.hidden = false;

        } else {

            colorSwatch.hidden = true;

        }

        updateAvailability(
            variant.available,
            variant.available
                ? madeToOrder
                    ? "Made to order"
                    : "In stock"
                : "Out of stock"
        );

    }

    select.addEventListener(
        "change",
        updateVariant
    );

    updateVariant();

}