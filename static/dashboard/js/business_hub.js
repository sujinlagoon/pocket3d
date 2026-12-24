(() => {
  const form = document.querySelector('[data-supply-form]');
  if (!form) return;
  const rows = form.querySelector('[data-lines]');
  const template = form.querySelector('[data-line-template]');
  const total = form.querySelector('[name="lines-TOTAL_FORMS"]');
  const partner = form.querySelector('[name="partner"]');
  const add = form.querySelector('[data-add]');
  const timers = new WeakMap();
  const controllers = new WeakMap();
  function fields(row) {
    return {
      profile: row.querySelector('[name$="-profile"]'),
      quantity: row.querySelector('[name$="-quantity"]'),
      rate: row.querySelector('[name$="-unit_price"]'),
      deleted: row.querySelector('[name$="-DELETE"]'),
      hint: row.querySelector('[data-hint]')
    };
  }
  function refresh(row) {
    const f = fields(row);
    clearTimeout(timers.get(row));
    controllers.get(row)?.abort();
    if (f.deleted.checked) return;
    f.rate.placeholder = '';
    f.hint.textContent = 'Leave rate blank to use the saved shop quantity rate.';
    if (!partner.value || !f.profile.value || !Number.isInteger(Number(f.quantity.value)) ||
        Number(f.quantity.value) < 1 || Number(f.quantity.value) > 100000) return;
    timers.set(row, setTimeout(async () => {
      const controller = new AbortController();
      controllers.set(row, controller);
      const url = new URL(form.dataset.rateUrl, location.origin);
      url.searchParams.set('partner', partner.value);
      url.searchParams.set('profile', f.profile.value);
      url.searchParams.set('quantity', f.quantity.value);
      try {
        const response = await fetch(url, {credentials: 'same-origin', signal: controller.signal, cache: 'no-store'});
        if (!response.ok) throw Error('preview unavailable');
        const data = await response.json();
        f.rate.placeholder = data.suggested || 'Manual rate';
        f.hint.textContent = 'Private minimum ₹' + data.minimum + ' before delivery. ' +
          (data.suggested !== null ? 'Shop rate ₹' + data.suggested + ' if left blank.' : 'Enter a manual rate.');
      } catch (err) {
        if (err.name !== 'AbortError') f.hint.textContent = 'Rate checked on save.';
      }
    }, 200));
  }
  function visible() {
    return [...rows.querySelectorAll('[data-line]')].filter(row => !fields(row).deleted.checked);
  }
  function updateRemove() {
    const list = visible();
    list.forEach(row => row.querySelector('[data-remove]').disabled = list.length === 1);
    add.disabled = Number(total.value) >= 30;
  }
  function bind(row) {
    const f = fields(row);
    row.hidden = f.deleted.checked;
    row.querySelector('[data-remove]').addEventListener('click', () => {
      if (visible().length <= 1) return;
      f.deleted.checked = true;
      row.hidden = true;
      clearTimeout(timers.get(row));
      controllers.get(row)?.abort();
      updateRemove();
    });
    f.profile.addEventListener('change', () => refresh(row));
    f.quantity.addEventListener('input', () => refresh(row));
    refresh(row);
  }
  add.addEventListener('click', () => {
    const index = Number(total.value);
    if (index >= 30) return;
    const clone = document.createElement('template');
    clone.innerHTML = template.innerHTML.replace(/__prefix__/g, String(index));
    rows.append(clone.content);
    total.value = String(index + 1);
    const row = rows.lastElementChild;
    bind(row);
    updateRemove();
    fields(row).profile.focus();
  });
  partner.addEventListener('change', () => visible().forEach(refresh));
  rows.querySelectorAll('[data-line]').forEach(bind);
  updateRemove();
})();
