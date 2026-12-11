(function(root){
'use strict';

function install(doc){
  const button=doc.getElementById('manual-review-run');
  const note=doc.getElementById('manual-review-message');
  if(!button||!note||doc.body.hasAttribute('data-manager-preview'))return;
  const settings=doc.getElementById('settings-toggle');
  if(settings)settings.before(button.closest('.manual-review-controls'));
  const mode=new URLSearchParams(root.location.search).get('mode');
  const endpoint='/api/manual-review'+(mode==='personal'?'?mode=personal':'');
  let status, sending=false, error='';

  function render(){
    const active=sending||status?.active;
    const available=status?.available===true;
    const label=sending||status?.state==='starting'?'Starting review…':active?'Daily review running':'Run daily review';
    button.closest('.manual-review-controls').hidden=!status;
    button.setAttribute('aria-disabled',String(active||!available));
    button.querySelector('[data-manual-review-label]').textContent=label;
    button.setAttribute('aria-label',label);
    button.dataset.running=String(Boolean(active));
    button.title=(!available&&status?.message)||label;
    const recent=Date.now()-Date.parse(status?.finished_at||'')<3600000;
    const message=error||((active||!available||recent||status?.state==='interrupted')?status?.message:'')||'';
    if(note.textContent!==message)note.textContent=message;
    note.hidden=!message;
  }

  doc.addEventListener('workbench-live-activity',event=>{
    const latest=event.detail?.manual_review;
    if(!latest||sending)return;
    const previous=status;
    status=latest;
    if(latest.active||latest.finished_at!==previous?.finished_at)error='';
    render();
    if(previous?.active&&status.finished_at&&!status.active){
      doc.dispatchEvent(new root.CustomEvent('workbench-manual-review-finished',{detail:status.state}));
    }
  });

  button.addEventListener('click',async()=>{
    if(sending||status?.active||!status?.available)return;
    sending=true;error='';render();
    try{
      const result=await root.fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({action:'run_now'})});
      const receipt=await result.json();
      if(!result.ok)throw Error(receipt.error||'Could not start the daily review.');
      if(receipt.state==='starting'||receipt.state==='active'){
        status={...status,...receipt,active:true};
      }else error=receipt.message||'Could not start the daily review.';
    }catch(e){error=e.message||'Could not start the daily review.';}
    finally{sending=false;render();}
  });
}

root.document?.addEventListener('DOMContentLoaded',()=>install(root.document));
})(globalThis);
