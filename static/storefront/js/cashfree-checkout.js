(() => {
 const form=document.getElementById('cf-action');
 const button=document.getElementById('cf-pay');
 const error=document.getElementById('cf-error');
 let busy=false;
 async function openPayment(){
  if(busy || !button) return;
  busy=true; button.disabled=true;
  try {
   const result=await Cashfree({mode:'sandbox'}).checkout({paymentSessionId:JSON.parse(document.getElementById('cf-session').textContent),redirectTarget:'_self'});
   if(result?.error) throw new Error('Checkout unavailable');
  } catch(e){ if(error) error.textContent='Unable to open payment. Continue securely or check status.'; }
  finally {busy=false;button.disabled=false;}
 }
 if(button){button.addEventListener('click',openPayment);if(button.dataset.autoOpen==='yes') openPayment();}
 if(form){
  let submitted=false;
  form.addEventListener('submit',e=>{if(submitted){e.preventDefault();return;}submitted=true;form.setAttribute('aria-busy','true');});
  const action=form.dataset.autoAction;
  if(action){const submitter=Array.from(form.querySelectorAll('button')).find(b=>b.value===action);if(submitter) form.requestSubmit(submitter);}
 }
})();
