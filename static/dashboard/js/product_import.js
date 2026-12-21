(() => {
    "use strict";
    const form = document.querySelector("[data-import-form]");
    if (!form) return;
    const previewButton = form.querySelector("[data-preview]");
    const confirmButton = form.querySelector("[data-confirm]");
    const status = form.querySelector("[data-import-status]");
    const results = document.querySelector("[data-import-results]");
    const rows = results.querySelector("[data-preview-rows]");
    const uploads = Array.from(form.querySelectorAll('input[type="file"]'));
    const images = form.querySelector('[name="images"]');
    let token = "", busy = false;
    const objectUrls = [];
    function message(value, error = false) {
        status.textContent = value;
        status.dataset.error = String(error);
    }
    function setBusy(value) {
        busy = value;
        previewButton.disabled = value;
        confirmButton.disabled = value;
        for (const input of uploads) input.disabled = value;
    }
    function clearPreview() {
        token = "";
        while (objectUrls.length) URL.revokeObjectURL(objectUrls.pop());
        rows.replaceChildren();
        results.hidden = true;
        confirmButton.hidden = true;
    }
    function node(tag, value, cls) {
        const element = document.createElement(tag);
        if (value !== undefined) element.textContent = value;
        if (cls) element.className = cls;
        return element;
    }
    function detail(parent, title, values) {
        const block = node("details");
        block.append(node("summary", title));
        const dl = node("dl");
        for (const [key, value] of Object.entries(values)) {
            dl.append(node("dt", key.replaceAll("_", " ")), node("dd", value === null || value === "" ? "—" : String(value)));
        }
        block.append(dl);
        parent.append(block);
    }
    function showPreview(products) {
        rows.replaceChildren();
        for (const item of products) {
            const card = node("article", undefined, "import-preview-card");
            card.append(node("h3", item.details.name + " · " + item.details.sku));
            card.append(node("p", item.category + (item.subcategory ? " / " + item.subcategory : "")
                + " · " + item.details.status + " · ₹" + item.details.price + " · "
                + item.images.length + " images · " + item.variants.length + " variants"));
            detail(card, "Product details", item.details);
            if (item.images.length) {
                const gallery = node("div", undefined, "import-thumbnails");
                for (const image of item.images) {
                    const file = Array.from(images.files).find(selected => selected.name === image.file);
                    if (!file) continue;
                    const figure = node("figure");
                    const img = node("img");
                    const url = URL.createObjectURL(file);
                    objectUrls.push(url);
                    img.src = url;
                    img.alt = image.alt_text || image.file;
                    img.loading = "lazy";
                    img.decoding = "async";
                    figure.append(img, node("figcaption", image.file));
                    gallery.append(figure);
                }
                card.append(gallery);
            }
            item.images.forEach((image, i) => detail(card, "Image " + (i + 1) + " · " + image.file, image));
            item.variants.forEach((variant, i) => detail(card, "Variant " + (i + 1) + " · " + variant.sku, variant));
            if (item.print_specification) detail(card, "Print specification", item.print_specification);
            else card.append(node("p", "No print specification in CSV."));
            rows.append(card);
        }
        results.hidden = false;
        confirmButton.hidden = false;
    }
    async function submit(action) {
        if (busy || (action === "confirm" && !token)) return;
        if (!form.reportValidity()) return;
        const payload = new FormData(form);
        payload.set("action", action);
        if (action === "confirm") payload.set("token", token);
        else clearPreview();
        const total = uploads.reduce((n, input) => n + Array.from(input.files).reduce((sum, file) => sum + file.size, 0), 0);
        if (total > 20 * 1024 * 1024 || images.files.length > 40) {
            clearPreview();
            message("Batch limit exceeded. Choose at most 40 images and 20 MiB total.", true);
            return;
        }
        setBusy(true);
        message(action === "confirm" ? "Creating products and optimizing images. Keep this page open." : "Validating product details and images…");
        try {
            const response = await fetch(form.action || location.href, {method: "POST", body: payload, credentials: "same-origin", headers: {"Accept": "application/json"}});
            const data = await response.json();
            if (!response.ok || data.error) {
                clearPreview();
                message(data.error || "Unable to process upload. Preview again.", true);
                return;
            }
            if (action === "preview" && Array.isArray(data.products) && typeof data.token === "string") {
                token = data.token;
                showPreview(data.products);
                message(data.products.length + " products validated. Review the details, then confirm within 15 minutes.");
            } else if (action === "confirm" && Array.isArray(data.created)) {
                clearPreview();
                form.reset();
                form.querySelector("[data-file-count]").textContent = "Match each filename to the products CSV.";
                message(data.created.length + " products created: " + data.created.map(item => item.sku).join(", ") + ".");
            } else throw Error("Unexpected response");
        } catch (_) {
            clearPreview();
            message(action === "confirm" ? "Response unavailable. Check the product list before retrying the import."
                : "Preview failed. Check your connection, session and server upload limit.", true);
        } finally {
            setBusy(false);
        }
    }
    form.addEventListener("submit", event => { event.preventDefault(); submit("preview"); });
    confirmButton.addEventListener("click", () => submit("confirm"));
    uploads.forEach(input => input.addEventListener("change", () => {
        clearPreview();
        message("");
        form.querySelector("[data-file-count]").textContent = images.files.length + " image files selected.";
    }));
    previewButton.disabled = false;
})();
