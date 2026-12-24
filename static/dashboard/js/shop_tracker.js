(() => {
  const form = document.querySelector('[data-tracker-form]');
  if (!form) return;
  const prices = JSON.parse(document.getElementById('tracker-prices').textContent);
  const items = form.querySelector('[data-items]');
  const template = form.querySelector('[data-item-template]');
  const count = form.querySelector('[name="items-TOTAL_FORMS"]');
  const add = form.querySelector('[data-add]');
  const received = form.querySelector('[name="received_now"]');
  const money = new Intl.NumberFormat('en-IN', {style:'currency',currency:'INR'});
  function fields(row) {
    return { item:row.querySelector('[name$="-item"]'), qty:row.querySelector('[name$="-quantity"]'),
      rate:row.querySelector('[name$="-unit_price"]'), deleted:row.querySelector('[name$="-DELETE"]'),
      total:row.querySelector('[data-line-total]') };
  }
  function visible() {
    return [...items.querySelectorAll('[data-item]')].filter(row => !fields(row).deleted.checked);
  }
  // Convert to integer paisa; the server rechecks all values using Decimal.
  function paisa(value) {
    const raw = String(value).trim();
    if (!/^\d+(\.\d{1,2})?$/.test(raw)) return null;
    const [whole, decimal=''] = raw.split('.');
    const result = Number(whole)*100+Number(decimal.padEnd(2,'0'));
    return Number.isSafeInteger(result) ? result : null;
  }
  function update() {
    let total=0, valid=true;
    for (const row of visible()) {
      const f=fields(row);
      const price=paisa(f.rate.value || prices[f.item.value] || '');
      const qty=Number(f.qty.value);
      const cents=price===null ? null : price*qty;
      if (!f.item.value || !Number.isInteger(qty) || qty<1 || qty>100000 || price===null || price<=0 || !Number.isSafeInteger(cents)) {
        f.total.textContent='—';valid=false;continue;
      }
      total+=cents;
      f.total.textContent=money.format(cents/100);
    }
    valid=valid&&Number.isSafeInteger(total);
    form.querySelector('[data-total]').textContent=valid?money.format(total/100):'—';
    const pending=form.querySelector('[data-pending]');
    if (pending) {
      const paid=paisa(received.value||'0');
      pending.textContent=valid&&paid!==null&&paid<=total?money.format((total-paid)/100):'—';
    }
    const rows=visible();
    rows.forEach(row=>row.querySelector('[data-remove]').disabled=rows.length<=1);
    add.disabled=Number(count.value)>=30;
  }
  function bind(row) {
    const f=fields(row);
    row.hidden=f.deleted.checked;
    f.item.addEventListener('change',()=>{
      f.rate.value=prices[f.item.value]||'';
      update();
    });
    f.qty.addEventListener('input',update);
    f.rate.addEventListener('input',update);
    row.querySelector('[data-remove]').addEventListener('click',()=>{
      if(visible().length<=1)return;
      f.deleted.checked=true;row.hidden=true;update();
    });
  }
  add.addEventListener('click',()=>{
    const index=Number(count.value);
    if(index>=30)return;
    const node=document.createElement('template');
    node.innerHTML=template.innerHTML.replace(/__prefix__/g,String(index));
    items.append(node.content);count.value=String(index+1);
    const row=items.lastElementChild;bind(row);fields(row).item.focus();update();
  });
  items.querySelectorAll('[data-item]').forEach(bind);
  received?.addEventListener('input',update);
  update();
})();
