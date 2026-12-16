"use strict";

document.addEventListener("DOMContentLoaded", () => {

    initializeScrolledHeader();
    initializeNavigation();
    initializeSearchOverlay();
    initializeHeroCarousel();
    initializeShopFilterDrawer();
    initializeScrollReveal();
    initializeProductGallery();
    initializeProductVariants();
    initializeStickyProductBar();

});


function initializeScrolledHeader() {

    const header = document.getElementById("site-header");

    if (!header) {
        return;
    }

    function updateScrollState() {
        header.classList.toggle("is-scrolled", window.scrollY > 24);
    }

    window.addEventListener("scroll", updateScrollState, { passive: true });
    updateScrollState();

}


function initializeNavigation() {

    const toggle = document.getElementById("menu-toggle");
    const navigation = document.getElementById("main-navigation");

    if (!toggle || !navigation) {
        return;
    }

    function closeMenu() {
        navigation.classList.remove("is-open");
        toggle.setAttribute("aria-expanded", "false");
    }

    toggle.addEventListener("click", () => {
        const isOpen = navigation.classList.toggle("is-open");
        toggle.setAttribute("aria-expanded", String(isOpen));
    });

    navigation.querySelectorAll("a").forEach(link => {
        link.addEventListener("click", closeMenu);
    });

    document.addEventListener("keydown", event => {
        if (event.key === "Escape" && navigation.classList.contains("is-open")) {
            closeMenu();
            toggle.focus();
        }
    });

    document.addEventListener("click", event => {
        if (!navigation.contains(event.target) && !toggle.contains(event.target)) {
            closeMenu();
        }
    });

}


function initializeSearchOverlay() {

    const overlay = document.getElementById("p3d-search-overlay");
    const triggers = document.querySelectorAll("[data-search-trigger]");

    if (!overlay || !triggers.length) {
        return;
    }

    const input = document.getElementById("p3d-global-search-input");
    const closeButtons = overlay.querySelectorAll("[data-search-close]");
    let lastTrigger = null;

    function openOverlay(trigger) {
        lastTrigger = trigger || null;
        overlay.hidden = false;
        triggers.forEach(t => t.setAttribute("aria-expanded", "true"));
        if (input) {
            window.setTimeout(() => input.focus(), 40);
        }
    }

    function closeOverlay() {
        overlay.hidden = true;
        triggers.forEach(t => t.setAttribute("aria-expanded", "false"));
        if (lastTrigger && typeof lastTrigger.focus === "function") {
            lastTrigger.focus();
        }
    }

    triggers.forEach(trigger => {
        trigger.addEventListener("click", event => {
            event.preventDefault();
            openOverlay(trigger);
        });
    });

    closeButtons.forEach(btn => {
        btn.addEventListener("click", closeOverlay);
    });

    document.addEventListener("keydown", event => {
        if (event.key === "Escape" && !overlay.hidden) {
            closeOverlay();
        }
    });

}


function initializeShopFilterDrawer() {

    const openBtn = document.getElementById("shop-filter-open");
    const closeBtn = document.getElementById("shop-filter-close");
    const sidebar = document.getElementById("shop-filter-sidebar");
    const backdrop = document.getElementById("shop-filter-backdrop");

    if (!openBtn || !sidebar) {
        return;
    }

    function openFilters() {
        sidebar.classList.add("is-open");
        if (backdrop) {
            backdrop.hidden = false;
        }
        openBtn.setAttribute("aria-expanded", "true");
        if (closeBtn) {
            closeBtn.focus();
        }
    }

    function closeFilters() {
        sidebar.classList.remove("is-open");
        if (backdrop) {
            backdrop.hidden = true;
        }
        openBtn.setAttribute("aria-expanded", "false");
    }

    openBtn.addEventListener("click", openFilters);
    if (closeBtn) {
        closeBtn.addEventListener("click", () => {
            closeFilters();
            openBtn.focus();
        });
    }
    if (backdrop) {
        backdrop.addEventListener("click", closeFilters);
    }

    document.addEventListener("keydown", event => {
        if (event.key === "Escape" && sidebar.classList.contains("is-open")) {
            closeFilters();
            openBtn.focus();
        }
    });

}


function initializeScrollReveal() {

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    if (reducedMotion || !("IntersectionObserver" in window)) {
        return;
    }

    const elements = document.querySelectorAll("[data-reveal]");

    if (!elements.length) {
        return;
    }

    const observer = new IntersectionObserver(
        entries => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    entry.target.classList.add("is-visible");
                    observer.unobserve(entry.target);
                }
            });
        },
        { threshold: 0.05 }
    );

    elements.forEach(element => {
        const rect = element.getBoundingClientRect();
        if (rect.top < window.innerHeight * 0.92) {
            return;
        }
        element.classList.add("reveal-ready");
        observer.observe(element);
    });

}


function initializeProductGallery() {

    const mainImage = document.getElementById("main-product-image");

    if (!mainImage) {
        return;
    }

    const mainSource = document.getElementById("main-product-source");
    const thumbnails = Array.from(document.querySelectorAll("[data-gallery-image]"));
    const counter = document.getElementById("gallery-counter");
    const stage = document.getElementById("product-gallery-stage");
    const lightbox = document.getElementById("p3d-lightbox");
    const lightboxImg = document.getElementById("p3d-lightbox-img");
    const lightboxCounter = document.getElementById("p3d-lightbox-counter");
    const lightboxStage = document.getElementById("p3d-lightbox-stage");
    const lightboxTrigger = document.getElementById("gallery-lightbox-trigger");
    const lightboxZoom = document.getElementById("p3d-lightbox-zoom");
    const lightboxPrev = document.getElementById("p3d-lightbox-prev");
    const lightboxNext = document.getElementById("p3d-lightbox-next");

    let activeIndex = 0;

    function selectIndex(idx) {
        if (!thumbnails.length) {
            return;
        }
        activeIndex = (idx + thumbnails.length) % thumbnails.length;
        const thumbnail = thumbnails[activeIndex];

        if (mainSource) {
            mainSource.srcset = thumbnail.dataset.galleryWebp || thumbnail.dataset.galleryImage;
            mainSource.type = thumbnail.dataset.galleryWebp ? "image/webp" : "";
        }

        mainImage.src = thumbnail.dataset.galleryImage;
        mainImage.alt = thumbnail.dataset.galleryAlt || "";

        thumbnails.forEach((item, i) => {
            const isSelected = i === activeIndex;
            item.classList.toggle("selected", isSelected);
            item.setAttribute("aria-pressed", String(isSelected));
        });

        if (counter) {
            counter.textContent = `${activeIndex + 1} / ${thumbnails.length}`;
        }

        if (lightbox && !lightbox.hidden && lightboxImg) {
            lightboxImg.src = thumbnail.dataset.galleryImage;
            lightboxImg.alt = thumbnail.dataset.galleryAlt || "";
            if (lightboxCounter) {
                lightboxCounter.textContent = `${activeIndex + 1} / ${thumbnails.length}`;
            }
        }
    }

    thumbnails.forEach((thumbnail, index) => {
        thumbnail.addEventListener("click", () => selectIndex(index));
    });

    function attachSwipe(target) {
        if (!target || thumbnails.length < 2) {
            return;
        }
        let startX = null;
        target.addEventListener("touchstart", event => {
            if (event.touches.length === 1) {
                startX = event.touches[0].clientX;
            }
        }, { passive: true });
        target.addEventListener("touchend", event => {
            if (startX === null || !event.changedTouches.length) {
                return;
            }
            const dx = event.changedTouches[0].clientX - startX;
            startX = null;
            if (Math.abs(dx) > 40) {
                selectIndex(dx < 0 ? activeIndex + 1 : activeIndex - 1);
            }
        }, { passive: true });
    }

    attachSwipe(stage);
    attachSwipe(lightboxStage);

    if (lightbox && lightboxTrigger && lightboxImg) {
        function openLightbox() {
            const current = thumbnails[activeIndex];
            lightboxImg.src = current ? current.dataset.galleryImage : mainImage.src;
            lightboxImg.alt = current ? (current.dataset.galleryAlt || "") : mainImage.alt;
            if (lightboxCounter) {
                lightboxCounter.textContent = `${activeIndex + 1} / ${Math.max(thumbnails.length, 1)}`;
            }
            if (lightboxStage) {
                lightboxStage.classList.remove("is-zoomed");
            }
            if (lightboxZoom) {
                lightboxZoom.setAttribute("aria-pressed", "false");
            }
            lightbox.hidden = false;
            if (lightboxZoom) {
                lightboxZoom.focus();
            }
        }

        function closeLightbox() {
            lightbox.hidden = true;
            if (lightboxStage) {
                lightboxStage.classList.remove("is-zoomed");
            }
            lightboxTrigger.focus();
        }

        lightboxTrigger.addEventListener("click", openLightbox);
        lightbox.querySelectorAll("[data-lightbox-close]").forEach(el => {
            el.addEventListener("click", closeLightbox);
        });

        if (lightboxZoom && lightboxStage) {
            lightboxZoom.addEventListener("click", () => {
                const zoomed = lightboxStage.classList.toggle("is-zoomed");
                lightboxZoom.setAttribute("aria-pressed", String(zoomed));
            });
        }

        if (lightboxPrev) {
            lightboxPrev.addEventListener("click", () => selectIndex(activeIndex - 1));
        }
        if (lightboxNext) {
            lightboxNext.addEventListener("click", () => selectIndex(activeIndex + 1));
        }

        document.addEventListener("keydown", event => {
            if (lightbox.hidden) {
                return;
            }
            if (event.key === "Escape") {
                closeLightbox();
            } else if (event.key === "ArrowLeft" && thumbnails.length > 1) {
                selectIndex(activeIndex - 1);
            } else if (event.key === "ArrowRight" && thumbnails.length > 1) {
                selectIndex(activeIndex + 1);
            }
        });
    }

}


function initializeProductVariants() {

    const select = document.getElementById("variant-select");
    const dataElement = document.getElementById("product-variants-data");
    const detail = document.getElementById("product-detail");

    if (!select || !dataElement || !detail) {
        return;
    }

    const variants = JSON.parse(dataElement.textContent);
    const visualPicker = document.getElementById("variant-visual-picker");
    const price = document.getElementById("selected-price");
    const stickyPrice = document.getElementById("sticky-bar-price");
    const originalPrice = document.getElementById("original-price");
    const originalDiscount = document.getElementById("original-discount");
    const availability = document.getElementById("availability");
    const availabilityDot = availability.querySelector(".availability-dot");
    const availabilityText = availability.querySelector("span:last-child");
    const variantInfo = document.getElementById("selected-variant-info");
    const colorSwatch = document.getElementById("variant-color-swatch");
    const description = document.getElementById("variant-description");

    const initialPrice = price.textContent.trim();
    const initialOriginal = originalPrice ? originalPrice.textContent.trim() : "";
    const initialDiscount = originalDiscount ? originalDiscount.textContent.trim() : "";
    const initialHidden = !originalPrice || originalPrice.hidden;
    const madeToOrder = availability.dataset.madeToOrder === "true";

    const currency = new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR",
        minimumFractionDigits: 2
    });

    if (visualPicker && variants.length) {
        variants.forEach(item => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "variant-pill";
            if (!item.available) {
                btn.classList.add("is-unavailable");
            }
            btn.dataset.variantId = String(item.id);
            btn.setAttribute("aria-pressed", "false");

            if (/^#[0-9A-Fa-f]{6}$/.test(item.color_hex || "")) {
                const dot = document.createElement("span");
                dot.className = "variant-pill-dot";
                dot.style.backgroundColor = item.color_hex;
                dot.setAttribute("aria-hidden", "true");
                btn.appendChild(dot);
            }

            const label = [item.color || "Standard", item.size, item.material]
                .filter(Boolean)
                .join(" / ");
            const text = document.createElement("span");
            text.textContent = label;
            btn.appendChild(text);

            btn.addEventListener("click", () => {
                select.value = select.value === String(item.id) ? "" : String(item.id);
                select.dispatchEvent(new Event("change", { bubbles: true }));
            });

            visualPicker.appendChild(btn);
        });
    }

    function syncVisualButtons() {
        if (!visualPicker) {
            return;
        }
        visualPicker.querySelectorAll(".variant-pill").forEach(btn => {
            const active = btn.dataset.variantId === select.value;
            btn.classList.toggle("is-selected", active);
            btn.setAttribute("aria-pressed", String(active));
        });
    }

    function updateAvailability(available, message) {
        availabilityDot.classList.toggle("available", available);
        availabilityDot.classList.toggle("unavailable", !available);
        availabilityText.textContent = message;
    }

    function updateVariant() {
        syncVisualButtons();

        const variant = variants.find(item => String(item.id) === select.value);

        if (!variant) {
            price.textContent = initialPrice;
            if (stickyPrice) {
                stickyPrice.textContent = initialPrice;
            }
            if (originalPrice) {
                originalPrice.textContent = initialOriginal;
                originalPrice.hidden = initialHidden;
            }
            if (originalDiscount) {
                originalDiscount.textContent = initialDiscount;
                originalDiscount.hidden = initialHidden;
            }

            variantInfo.hidden = true;

            const anyAvailable = variants.some(item => item.available);
            updateAvailability(
                anyAvailable,
                anyAvailable
                    ? "Select an option to check availability"
                    : "Currently unavailable"
            );
            return;
        }

        const formattedPrice = currency.format(Number(variant.price));
        price.textContent = formattedPrice;
        if (stickyPrice) {
            stickyPrice.textContent = formattedPrice;
        }

        if (originalPrice) {
            originalPrice.hidden = !variant.original_price;
            if (variant.original_price) {
                originalPrice.textContent = currency.format(Number(variant.original_price));
            }
        }

        if (originalDiscount) {
            originalDiscount.hidden = !variant.original_price;
            if (variant.original_price) {
                originalDiscount.textContent = `${variant.discount}% OFF`;
            }
        }

        description.textContent = [
            variant.color,
            variant.size,
            variant.material
        ].filter(Boolean).join(" / ");

        variantInfo.hidden = false;

        if (/^#[0-9A-Fa-f]{6}$/.test(variant.color_hex || "")) {
            colorSwatch.style.backgroundColor = variant.color_hex;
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

    select.addEventListener("change", updateVariant);
    updateVariant();

}


function initializeStickyProductBar() {

    const bar = document.getElementById("p3d-sticky-bar");
    const purchaseBox = document.getElementById("product-purchase-box");
    const cta = document.getElementById("sticky-bar-cta");

    if (!bar || !purchaseBox || !cta) {
        return;
    }

    cta.addEventListener("click", () => {
        const select = document.getElementById("variant-select");
        if (select && !select.value) {
            select.scrollIntoView({ behavior: "smooth", block: "center" });
            select.focus();
            return;
        }
        const addBtn = document.querySelector("[data-add-cart-button]");
        if (addBtn) {
            addBtn.click();
        }
    });

    if (!("IntersectionObserver" in window)) {
        return;
    }

    const observer = new IntersectionObserver(entries => {
        entries.forEach(entry => {
            const show = !entry.isIntersecting && entry.boundingClientRect.top < 0;
            bar.classList.toggle("is-visible", show);
            bar.setAttribute("aria-hidden", String(!show));
        });
    }, { threshold: 0 });

    observer.observe(purchaseBox);

}


function initializeHeroCarousel() {

    const carousel = document.querySelector("[data-hero-carousel]");
    if (!carousel) {
        return;
    }

    const slides = Array.from(carousel.querySelectorAll("[data-hero-slide]"));
    if (slides.length <= 1) {
        return;
    }

    const prevBtn = carousel.querySelector("[data-hero-prev]");
    const nextBtn = carousel.querySelector("[data-hero-next]");
    const pauseBtn = carousel.querySelector("[data-hero-pause]");
    const pauseLabel = carousel.querySelector("[data-hero-pause-label]");
    const dots = Array.from(carousel.querySelectorAll("[data-hero-dot]"));

    const intervalMs = Math.max(2000, Number(carousel.getAttribute("data-interval")) || 5000);
    const reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let current = slides.findIndex(s => s.classList.contains("is-active"));
    if (current < 0) {
        current = 0;
    }
    let userPaused = reducedMotion;
    let hovering = false;
    let focusing = false;
    let timerId = null;
    let touchStartX = null;
    let touchStartY = null;

    function hydrateSlide(idx) {
        const slide = slides[(idx + slides.length) % slides.length];
        if (!slide || slide.dataset.hydrated === "1") {
            return;
        }
        slide.querySelectorAll("source[data-deferred-srcset]").forEach(source => {
            source.setAttribute("srcset", source.getAttribute("data-deferred-srcset"));
            source.removeAttribute("data-deferred-srcset");
        });
        slide.querySelectorAll("img[data-deferred-src]").forEach(img => {
            img.setAttribute("src", img.getAttribute("data-deferred-src"));
            img.removeAttribute("data-deferred-src");
        });
        slide.dataset.hydrated = "1";
    }

    function syncPauseUi() {
        if (!pauseBtn) {
            return;
        }
        pauseBtn.setAttribute("aria-pressed", String(userPaused));
        pauseBtn.setAttribute("aria-label", userPaused ? "Play slide rotation" : "Pause slide rotation");
        if (pauseLabel) {
            pauseLabel.textContent = userPaused ? "Play" : "Pause";
        }
    }

    function goTo(targetIdx) {
        const nextIdx = ((targetIdx % slides.length) + slides.length) % slides.length;
        if (nextIdx === current) {
            return;
        }
        hydrateSlide(nextIdx);
        hydrateSlide((nextIdx + 1) % slides.length);

        slides.forEach((slide, idx) => {
            const active = idx === nextIdx;
            slide.classList.toggle("is-active", active);
            slide.setAttribute("aria-hidden", String(!active));
        });

        dots.forEach((dot, idx) => {
            const active = idx === nextIdx;
            dot.classList.toggle("is-active", active);
            dot.setAttribute("aria-selected", String(active));
        });

        current = nextIdx;
    }

    function stopTimer() {
        if (timerId !== null) {
            window.clearInterval(timerId);
            timerId = null;
        }
    }

    function startTimer() {
        stopTimer();
        if (userPaused || hovering || focusing || document.hidden) {
            return;
        }
        timerId = window.setInterval(() => {
            goTo(current + 1);
        }, intervalMs);
    }

    if (prevBtn) {
        prevBtn.addEventListener("click", () => {
            goTo(current - 1);
            startTimer();
        });
    }

    if (nextBtn) {
        nextBtn.addEventListener("click", () => {
            goTo(current + 1);
            startTimer();
        });
    }

    dots.forEach(dot => {
        dot.addEventListener("click", () => {
            const idx = Number(dot.getAttribute("data-hero-dot"));
            if (!Number.isNaN(idx)) {
                goTo(idx);
                startTimer();
            }
        });
    });

    if (pauseBtn) {
        pauseBtn.addEventListener("click", () => {
            userPaused = !userPaused;
            syncPauseUi();
            if (userPaused) {
                stopTimer();
            } else {
                startTimer();
            }
        });
    }

    carousel.addEventListener("keydown", event => {
        if (event.key === "ArrowLeft") {
            goTo(current - 1);
            startTimer();
        } else if (event.key === "ArrowRight") {
            goTo(current + 1);
            startTimer();
        }
    });

    carousel.addEventListener("mouseenter", () => {
        hovering = true;
        stopTimer();
    });
    carousel.addEventListener("mouseleave", () => {
        hovering = false;
        startTimer();
    });
    carousel.addEventListener("focusin", () => {
        focusing = true;
        stopTimer();
    });
    carousel.addEventListener("focusout", event => {
        if (!carousel.contains(event.relatedTarget)) {
            focusing = false;
            startTimer();
        }
    });

    carousel.addEventListener("touchstart", event => {
        if (event.touches.length === 1) {
            touchStartX = event.touches[0].clientX;
            touchStartY = event.touches[0].clientY;
        }
    }, { passive: true });

    carousel.addEventListener("touchend", event => {
        if (touchStartX === null || event.changedTouches.length !== 1) {
            return;
        }
        const dx = event.changedTouches[0].clientX - touchStartX;
        const dy = event.changedTouches[0].clientY - touchStartY;
        touchStartX = null;
        touchStartY = null;
        if (Math.abs(dx) > 42 && Math.abs(dx) > Math.abs(dy)) {
            goTo(dx < 0 ? current + 1 : current - 1);
            startTimer();
        }
    }, { passive: true });

    document.addEventListener("visibilitychange", () => {
        if (document.hidden) {
            stopTimer();
        } else {
            startTimer();
        }
    });

    // Hydrate slide 0 immediately and prefetch only slide 1 asynchronously
    hydrateSlide(current);
    syncPauseUi();
    startTimer();

}
