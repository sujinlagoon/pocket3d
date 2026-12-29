(() => {
  "use strict";
  const form = document.querySelector("[data-variant-form]");
  if (!form) return;
  const preview = form.querySelector("[data-preview]");
  const confirm = form.querySelector("[data-confirm]");
  const results = form.querySelector("[data-results]");
  const ack = form.querySelector("[data-ack]");
  const status = form.querySelector("[data-status]");
  const rows = form.querySelector("[data-rows]");
  const summary = form.querySelector("[data-summary]");
  const warning = form.querySelector("[data-warning]");
  const file = form.elements.variants;
  const fallback = form.elements.fallback;
  let token = "", busy = false, canConfirm = false;
  function message(value, type = "") {
    status.textContent = value;
    status.dataset.error = String(type === "error");
    status.dataset.success = String(type === "success");
  }
  function sync() {
    preview.disabled = busy || !file.files.length;
    confirm.disabled = busy || !token || !canConfirm || !ack.checked;
    file.disabled = fallback.disabled = ack.disabled = busy;
  }
  function clear() {
    token = ""; canConfirm = false; ack.checked = false; results.hidden = true;
    rows.replaceChildren(); summary.replaceChildren(); warning.hidden = true;
    sync();
  }
  function cell(tr, text, detail, style) {
    const td = document.createElement("td");
    td.textContent = text;
    if (style) td.className = style;
    if (detail) {
      const small = document.createElement("small");
      small.textContent = detail;
      td.append(small);
    }
    tr.append(td);
  }
  function stat(label, value) {
    const div = document.createElement("div"), small = document.createElement("small"),
          strong = document.createElement("strong");
    small.textContent = label; strong.textContent = value; div.append(small, strong); summary.append(div);
  }
  function render(data) {
    token = data.token; canConfirm = data.new_count > 0;
    stat("Products", data.product_count); stat("New variants", data.new_count);
    stat("Already exists", data.skip_count);
    for (const row of data.rows) {
      const tr = document.createElement("tr");
      cell(tr, row.product, row.product_sku);
      cell(tr, [row.color, row.size, row.material.toUpperCase()].filter(Boolean).join(" / "),
           [row.variant_sku, row.color_hex, row.material_source].filter(Boolean).join(" · "));
      cell(tr, "₹" + row.price, row.price_override ? "Override" : "Product price");
      cell(tr, row.fulfillment === "made_to_order" ? "Made to order" : row.stock + " in stock",
           row.active ? "Active" : "Inactive");
      cell(tr, row.action, row.first_variant ? "First options" : "", row.action === "Add" ? "add" : "skip");
      rows.append(tr);
    }
    warning.hidden = data.first_count === 0;
    results.hidden = false;
    message(canConfirm ? "Preview ready. Review every row before confirming." : "All options already exist. Nothing to import.");
  }
  async function send(action) {
    if (busy) return;
    const formData = new FormData(form);
    formData.set("action", action);
    if (action === "confirm") {
      if (!token || !ack.checked || !canConfirm) return;
      formData.set("token", token); formData.set("acknowledged", "true");
    } else clear();
    busy = true; sync();
    message(action === "preview" ? "Checking CSV..." : "Adding variants...");
    try {
      const response = await fetch(form.action || location.href, {method:"POST", body:formData, credentials:"same-origin",
        headers:{"Accept":"application/json", "X-Requested-With":"XMLHttpRequest"}});
      const data = await response.json();
      if (!response.ok || data.error) throw new Error(data.error || "Request failed.");
      if (action === "preview") render(data);
      else {
        clear(); file.value = "";
        message("Imported " + data.created_count + " variant(s) across " + data.product_count +
          " product(s). Skipped " + data.skip_count + " existing option(s).", "success");
      }
    } catch (error) {
      clear();
      message(error.message === "Failed to fetch" ? "Connection interrupted. Preview again before retrying." :
        (error instanceof SyntaxError ? "Unexpected server response. Check your session and preview again." : error.message), "error");
    } finally { busy = false; sync(); }
  }
  file.addEventListener("change", () => { clear(); message(""); });
  fallback.addEventListener("change", () => { clear(); message(""); });
  ack.addEventListener("change", sync);
  form.addEventListener("submit", event => { event.preventDefault(); send("preview"); });
  confirm.addEventListener("click", () => send("confirm"));
  sync();
})();
