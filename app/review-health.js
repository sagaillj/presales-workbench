/* Local, on-demand trace. A read receipt alone never represents full coverage. */
(function(root){
'use strict';
const doc=root.document;
if(!doc||doc.body.hasAttribute('data-manager-preview'))return;
const host=doc.getElementById('settings-panel-diagnostics')||doc.getElementById('manager-settings-general')||doc.getElementById('manager-settings');
if(!host)return;
const mode=new URLSearchParams(root.location.search).get('mode');
const suffix=mode==='personal'?'?mode=personal':'';
const button=(label,click)=>{const b=doc.createElement('button');b.type='button';b.textContent=label;b.addEventListener('click',click);return b;};
const el=(tag,text)=>{const item=doc.createElement(tag);item.textContent=text;return item;};
const dialog=doc.createElement('dialog');
dialog.className='review-health';dialog.setAttribute('aria-labelledby','health-heading');
const heading=el('h2','Review health');heading.id='health-heading';
const top=el('div','');top.className='health-actions';top.append(heading,button('Close',()=>dialog.close()));
const view=el('div',''),status=el('p','');status.setAttribute('role','status');
const actions=el('div','');actions.className='health-actions';
const retry=button('Retry unfinished reads',retryReads);
const refresh=button('Refresh',()=>load());
actions.append(refresh,retry);
dialog.append(top,view,status,actions);
doc.body.append(dialog);
const launch=button('Review health',()=>{if(!dialog.open)dialog.showModal();load();});
launch.className='rt-open review-health-launch';
if(host.id.startsWith('manager-settings'))host.append(launch);else host.prepend(launch);
let data,loading=false,sending=false,last=0;
const states={reading:'Reading',checked:'Read finished',gap:'Unverified',needs_user:'Needs you'};
function render(){
  view.replaceChildren();
  const rows=data?.lanes||[];
  retry.hidden=!['partial','failed','timed_out','usage_lease_expired','deadline_expired'].includes(data?.state)||!rows.some(r=>r.retryable);
  if(!data?.run){view.append(el('p','No daily timing evidence available yet.'));return;}
  const time=Math.max(0,Math.floor(data.elapsed_seconds||0));
  const summary=data.auditing?'Auditing unfinished checks':data.state==='running'?'Review in progress':'Last review';
  view.append(el('p',summary+' · '+Math.floor(time/60)+'m '+(time%60)+'s · Started '+new Date(data.started_at).toLocaleString()));
  for(const tip of data.actions||[]){
    const item=el('p',tip.remedy+' for '+tip.source+'. Other checks can continue.');item.className='health-action';view.append(item);
  }
  const list=el('ul','');
  for(const row of rows){
    const line=el('li',''),left=el('div','');
    left.append(el('strong',row.name));
    const checked=row.verified_at?'Last successful read '+new Date(row.verified_at*1000).toLocaleTimeString():'No successful read yet';
    left.append(el('small',checked+(row.recovered?' · '+row.recovered+' recovered':'')));
    const badge=el('span',states[row.state]||'Unknown');badge.dataset.state=row.state;
    line.append(left,badge);list.append(line);
  }
  if(!rows.length)view.append(el('p','No individual reads recorded. Coverage is unknown.'));
  view.append(list,el('small','Read times show when a source responded. Check the saved daily recap for verified coverage. A retry only requests missing safe reads.'));
}
async function load(){
  if(loading||sending||!dialog.open)return;
  last=Date.now();refresh.disabled=loading=true;retry.hidden=true;
  try{
    const res=await root.fetch('/api/review-health'+suffix,{cache:'no-store'});
    if(!res.ok)throw Error();
    data=await res.json();status.textContent='';render();
  }catch{status.textContent='Review health unavailable. Try again later.';}
  finally{refresh.disabled=loading=false;}
}
async function retryReads(){
  if(!data?.run||sending||loading||retry.hidden)return;
  sending=retry.disabled=true;
  try{
    const res=await root.fetch('/api/manual-review'+suffix,{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({action:'retry_reads',run:data.run})});
    const result=await res.json();
    status.textContent=result.message||result.error||'Refresh to see the latest state.';
    if(res.ok)retry.hidden=true;
  }catch{status.textContent='Refresh to check the review status before trying again.';}
  finally{retry.disabled=sending=false;}
}
doc.addEventListener('workbench-live-activity',e=>{
  if(dialog.open&&!doc.hidden&&Date.now()-last>12000&&e.detail?.active)load();
});
doc.addEventListener('workbench-manual-review-finished',load);
})(typeof globalThis!=='undefined'?globalThis:this);
