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
 async function request(body){const mode=new URLSearchParams(root.location.search).get('mode'),response=await root.fetch('/api/workbench-update'+(mode?'?mode='+encodeURIComponent(mode):''),body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{}),state=await response.json();if(!response.ok)throw Error(state.error||'Update status is unavailable.');return state;}
 async function act(body){if(busy)return;busy=true;try{render(await request(body),doc);}catch(error){const target=doc.getElementById('release-result');if(target)target.textContent=error.message;}finally{busy=false;}}
 await act();
 doc.getElementById('release-check')?.addEventListener('click',()=>act({action:'check'}));
 doc.getElementById('release-launch')?.addEventListener('change',event=>act({action:'install_at_launch',enabled:event.target.checked}));
 doc.getElementById('release-auto')?.addEventListener('change',event=>act({action:'daily_enabled',enabled:event.target.checked}));
 root.setInterval(()=>{if(doc.visibilityState==='visible')void act();},3600000);
}
root.WorkbenchUpdates={summary,render,install};if(typeof module!=='undefined')module.exports=root.WorkbenchUpdates;
if(root.document){if(root.document.readyState==='loading')root.document.addEventListener('DOMContentLoaded',()=>install(root.document));else void install(root.document);}
})(typeof globalThis!=='undefined'?globalThis:this);
