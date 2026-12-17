(function(root){
'use strict';
function summary(state){
 if(state.update_hold)return 'Automatic installation is held while this local preview awaits its requested review and publication. The daily business review continues.';
 const update=state.approval||{},pending=['queued','running'].includes(update.status);
 if(update.status==='blocked')return 'Version '+update.version+' could not update automatically. Your existing setup and data are preserved. See update diagnostics below.';
 if(state.status==='unavailable')return state.message||'The update check is unavailable. The existing installation is preserved.';
 if(pending)return 'Version '+update.version+(update.status==='running'?' is updating.':' will update during the existing daily review.')+' No approval is needed.';
 if(state.ahead)return 'This local build ('+state.installed+') is ahead of the published release ('+state.latest+').';
 if(state.available)return state.daily_enabled!==false&&state.auto_install_enabled!==false?'Version '+state.latest+' will update during the existing daily review. No approval is needed.':'Version '+state.latest+' is available. Automatic updates are paused in saved settings.';
 return state.status==='checked'?'You’re up to date · '+state.installed:'Updates run during the existing daily review.';
}
function render(state,doc=root.document){
 // Remove the former normal-work card, including obsolete approval/copy controls.
 doc.getElementById('workbench-update')?.remove();
 const target=doc.getElementById('release-result');if(target)target.textContent=summary(state);
 const version=doc.getElementById('workbench-footer-version');
 if(version)version.textContent=state.installed?'Workbench v'+state.installed:'Workbench';
 const button=doc.getElementById('workbench-update-now');
 if(button){
  const running=state.approval?.status==='running';
  button.hidden=!state.available||!state.managed_install||Boolean(state.update_hold);
  button.disabled=running;
  button.dataset.version=state.latest||'';
  button.textContent=running?'Updating…':'Update now';
  const notice=doc.getElementById('workbench-footer-update-notice');
  if(notice){notice.hidden=button.hidden;notice.textContent=running?'Installing v'+state.latest:'Update available · v'+state.latest;}
 }
 const automatic=doc.getElementById('release-install-auto');automatic?.closest('label')?.remove();
 let diagnostics=doc.getElementById('release-update-diagnostics');
 const blocked=Boolean(state.update_hold)||state.approval?.status==='blocked';
 if(!diagnostics&&blocked&&target){diagnostics=doc.createElement('details');diagnostics.id='release-update-diagnostics';const heading=doc.createElement('summary');heading.textContent='Update diagnostics';const detail=doc.createElement('p');detail.id='release-update-detail';diagnostics.append(heading,detail);target.after(diagnostics);}
 if(diagnostics){diagnostics.hidden=!blocked;const detail=doc.getElementById('release-update-detail');if(detail)detail.textContent=blocked?(state.update_hold?.reason||state.approval?.detail||'The updater stopped before replacing local changes. The assistant should diagnose the saved blocker during the existing review.'):'';}
 const launch=doc.getElementById('release-launch');
 if(launch){launch.checked=state.install_at_launch===true;launch.disabled=state.daily_enabled===false||state.auto_install_enabled===false;}
 const checkbox=doc.getElementById('release-auto');if(checkbox)checkbox.checked=state.daily_enabled;
 const gear=doc.getElementById('settings-toggle');if(gear){gear.dataset.updateAvailable='false';gear.title='Settings';}
}
async function install(doc){
 let busy=false;
 const footer=doc.createElement('footer');footer.className='workbench-version-footer';
 const version=doc.createElement('span');version.id='workbench-footer-version';version.textContent='Workbench';
 const notice=doc.createElement('span');notice.id='workbench-footer-update-notice';notice.hidden=true;notice.setAttribute('role','status');
 const update=doc.createElement('button');update.id='workbench-update-now';update.type='button';update.className='quiet-button';update.hidden=true;
 footer.append(version,notice,update);(doc.querySelector('main')||doc.body).append(footer);
 async function request(body){const mode=new URLSearchParams(root.location.search).get('mode'),response=await root.fetch('/api/workbench-update'+(mode?'?mode='+encodeURIComponent(mode):''),body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{}),state=await response.json();if(!response.ok)throw Error(state.error||'Update status is unavailable.');return state;}
 async function act(body){if(busy)return;busy=true;try{render(await request(body),doc);}catch(error){const target=doc.getElementById('release-result');if(target)target.textContent=error.message;}finally{busy=false;}}
 update.addEventListener('click',async()=>{
  if(update.disabled||!update.dataset.version)return;
  const wanted=update.dataset.version;
  update.disabled=true;notice.textContent='Checking release v'+wanted+'…';
  try{
   await request({action:'update_now',version:wanted});
   for(let polls=0;polls<120;polls++){
    await new Promise(resolve=>root.setTimeout(resolve,2500));
    const current=await request().catch(()=>null);
    if(!current)continue;
    if(current.installed===wanted){root.location.reload();return;}
    render(current,doc);
    if(current.approval?.status==='blocked')throw Error('Update stopped. See Settings for details.');
   }
   throw Error('Update is still running. Check Settings for its status.');
  }catch(error){notice.textContent=error.message;update.disabled=false;}
 });
 await act();
 doc.getElementById('release-check')?.addEventListener('click',()=>act({action:'check'}));
 doc.getElementById('release-launch')?.addEventListener('change',event=>act({action:'install_at_launch',enabled:event.target.checked}));
 doc.getElementById('release-auto')?.addEventListener('change',event=>act({action:'daily_enabled',enabled:event.target.checked}));
 root.setInterval(()=>{if(doc.visibilityState==='visible')void act();},300000);
}
root.WorkbenchUpdates={summary,render,install};if(typeof module!=='undefined')module.exports=root.WorkbenchUpdates;
if(root.document){if(root.document.readyState==='loading')root.document.addEventListener('DOMContentLoaded',()=>install(root.document));else void install(root.document);}
})(typeof globalThis!=='undefined'?globalThis:this);
