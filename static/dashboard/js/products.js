"use strict";

document.addEventListener("DOMContentLoaded", () => {

    initializeImagePreview();
    initializeCostCalculator();
    initializeConfirmations();
    initializeColorSwatches();

});


function initializeImagePreview() {

    const input = document.getElementById("product-images");
    const preview = document.getElementById("image-preview");

    if (!input || !preview) {
        return;
    }

    let objectUrls = [];

    input.addEventListener("change", () => {

        objectUrls.forEach(url => {
            URL.revokeObjectURL(url);
        });

        objectUrls = [];
        preview.replaceChildren();
        input.setCustomValidity("");

        const files = Array.from(input.files);

        if (files.length > 10) {
            input.setCustomValidity(
                "Select a maximum of 10 images."
            );
            input.reportValidity();
            return;
        }

        const allowedTypes = [
            "image/jpeg",
            "image/png",
            "image/webp"
        ];

        for (const file of files) {

            if (
                !allowedTypes.includes(file.type) ||
                file.size > 5 * 1024 * 1024
            ) {
                input.setCustomValidity(
                    "Use JPEG, PNG or WebP images below 5 MB."
                );

                input.reportValidity();
                return;
            }

        }

        files.forEach(file => {

            const url = URL.createObjectURL(file);
            objectUrls.push(url);

            const image = document.createElement("img");

            image.src = url;
            image.alt = file.name;

            preview.appendChild(image);

        });

    });

    window.addEventListener("pagehide", () => {

        objectUrls.forEach(url => {
            URL.revokeObjectURL(url);
        });

    });

}


function initializeConfirmations() {

    document.querySelectorAll("form[data-confirm]")
        .forEach(form => {

            form.addEventListener("submit", event => {

                const confirmed = window.confirm(
                    form.dataset.confirm
                );

                if (!confirmed) {
                    event.preventDefault();
                }

            });

        });

}


function initializeColorSwatches() {

    document.querySelectorAll("[data-color]")
        .forEach(element => {

            const color = element.dataset.color;

            if (/^#[0-9A-Fa-f]{6}$/.test(color)) {
                element.style.backgroundColor = color;
            }

        });

}


function initializeCostCalculator() {

    const calculator = document.getElementById(
        "cost-calculator"
    );

    if (!calculator) {
        return;
    }

    const filamentCost = document.getElementById(
        "id_filament_cost"
    );

    const electricityCost = document.getElementById(
        "id_electricity_cost"
    );

    const packagingCost = document.getElementById(
        "id_packaging_cost"
    );

    const otherCost = document.getElementById(
        "id_other_cost"
    );

    const totalOutput = document.getElementById(
        "total-cost"
    );

    const profitOutput = document.getElementById(
        "estimated-profit"
    );

    const marginOutput = document.getElementById(
        "profit-margin"
    );

    const errorOutput = document.getElementById(
        "calculator-error"
    );

    const sellingPrice = Number(calculator.dataset.price);

    const currency = new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR"
    });

    function readNumber(id) {

        const field = document.getElementById(id);

        return Number(field.value || 0);

    }

    function updateSummary() {

        const total =
            Number(filamentCost.value || 0) +
            Number(electricityCost.value || 0) +
            Number(packagingCost.value || 0) +
            Number(otherCost.value || 0);

        const profit = sellingPrice - total;

        const margin = sellingPrice > 0
            ? (profit / sellingPrice) * 100
            : 0;

        totalOutput.textContent = currency.format(total);

        profitOutput.textContent = currency.format(profit);

        marginOutput.textContent = margin.toFixed(2) + "%";

        profitOutput.style.color =
            profit < 0 ? "#c62828" : "#247844";

    }

    document.getElementById("calculate-cost")
        .addEventListener("click", () => {

            errorOutput.textContent = "";

            const rateIds = [
                "filament-rate",
                "printer-power",
                "electricity-rate"
            ];

            const invalid = rateIds.some(id => {

                const field = document.getElementById(id);

                return (
                    field.value.trim() === "" ||
                    !field.checkValidity()
                );

            });

            if (invalid) {

                errorOutput.textContent =
                    "Enter valid filament and electricity rates.";

                return;

            }

            const weight = readNumber(
                "id_filament_weight_grams"
            );

            const duration = readNumber(
                "id_print_duration_minutes"
            );

            if (
                !Number.isFinite(weight) ||
                !Number.isFinite(duration) ||
                weight < 0 ||
                duration < 0
            ) {

                errorOutput.textContent =
                    "Enter valid weight and print duration.";

                return;

            }

            const filamentRate = readNumber("filament-rate");

            const power = readNumber("printer-power");

            const electricityRate = readNumber(
                "electricity-rate"
            );

            const filament =
                (weight / 1000) * filamentRate;

            const electricity =
                (power / 1000) *
                (duration / 60) *
                electricityRate;

            filamentCost.value = filament.toFixed(2);

            electricityCost.value = electricity.toFixed(2);

            updateSummary();

        });

    [
        filamentCost,
        electricityCost,
        packagingCost,
        otherCost
    ].forEach(field => {

        field.addEventListener("input", updateSummary);

    });

    updateSummary();

}