(() => {
  "use strict";
  const form = document.querySelector("[data-finance-form]");
  if (!form) return;
  const list = form.querySelector("[data-lines]");
  if (!list) return;
  const count = form.querySelector('[name="items-TOTAL_FORMS"]');
  const template = form.querySelector("[data-line-template]");
  const add = form.querySelector("[data-add-line]");
  const money = n => new Intl.NumberFormat("en-IN", {style:"currency",currency:"INR"}).format(n);
  const round = n => Math.round((n + Number.EPSILON)*100)/100;
  const value = (scope, suffix) => Number(scope.querySelector('[name$="-'+suffix+'"]')?.value || 0);
  function recalc() {
    let sum = 0;
    for (const row of list.querySelectorAll("[data-line]")) {
      const removed = row.querySelector('[name$="-DELETE"]')?.checked;
      const base = round(value(row,"quantity") * value(row,"unit_price"));
      const gst = value(row,"gst_value");
      const rate = row.querySelector('[name$="-gst_mode"]')?.value === "rate";
      const tax = rate ? round(base * gst / 100) : gst;
      const total = round(base + tax);
      row.classList.toggle("fin-line-removed", Boolean(removed));
      row.querySelector("[data-line-total]").textContent = removed ? "Excluded" : "Estimated line: "+money(total)+" · GST "+money(tax);
      if (!removed && Number.isFinite(total)) sum += total;
    }
    sum += Number(form.querySelector('[name="delivery"]')?.value || 0);
    form.querySelector("[data-estimate]").textContent = money(sum);
  }
  add.addEventListener("click", () => {
    const i = Number(count.value);
    if (!Number.isInteger(i) || i >= 50) return;
    list.insertAdjacentHTML("beforeend", template.innerHTML.replace(/__prefix__/g, String(i)));
    count.value = i+1;
    add.disabled = i+1 >= 50;
    list.lastElementChild.querySelector("input")?.focus();
    recalc();
  });
  form.addEventListener("input", recalc);
  form.addEventListener("change", recalc);
  add.disabled = Number(count.value) >= 50;
  recalc();
})();
