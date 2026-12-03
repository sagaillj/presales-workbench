/* Local demo-flow preferences and a fresh, copy-only Codex handoff. */
(function(root){'use strict';
const E=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function safeUrl(value){try{const u=new URL(value);return u.protocol==='https:'&&!u.username&&!u.password?u.href:'';}catch{return '';}}
function when(value){if(!value)return 'Demo agreed; date to confirm';try{return 'Demo: '+new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'}).format(new Date(value));}catch{return 'Demo date needs verification';}}
function portalLabel(status){if(['in_progress','running','generating','generation_in_progress'].includes(status))return 'Demo account generating';if(['queued','pending','accepted'].includes(status))return 'Demo account queued';if(['complete','completed','generation_complete'].includes(status))return 'Demo account generated · verify demo readiness';if(status==='failed')return 'Demo account generation needs attention';return 'Recheck the saved demo account';}
function cardHTML(card,inline=false){
 const source=card.source||{},link=safeUrl(source.url),deal=safeUrl(card.deal_url);
 const help='Copies a prompt to paste and send in Codex. Codex checks the deal and existing DDG account or job, uses Breeze and available native tools to build the needed demo assets, then verifies and arranges the tabs. It reuses saved work and asks for any missing permissions.';
 return '<article class="demo-build-card" data-demo-build="'+E(card.id)+'"><p class="demo-build-eyebrow">Demo preparation</p><h'+(inline?'4':'3')+'>Prepare '+E(card.deal_name)+'</h'+(inline?'4':'3')+'><p>Prepare the customer story, reuse or generate the demo with DDG, and have Codex build the missing pieces and arrange your tabs.</p>'+(card.summary?'<p>'+E(card.summary)+'</p>':'')+'<p class="source-note">'+E(when(card.due_at))+' · '+E(card.flow_basis)+'</p>'+(card.portal?'<p class="source-note">'+E(portalLabel(card.portal.status))+'. Codex will recheck before building.</p>':'')+'<ol class="demo-build-flow">'+card.flow.map(step=>'<li>'+E(step)+'</li>').join('')+'</ol><div class="demo-build-actions"><button type="button" class="quiet-button" data-copy-demo-prep="'+E(card.id)+'">Have Codex build this demo for me</button><span class="demo-build-help"><button type="button" class="demo-build-info" aria-label="How demo preparation works" aria-describedby="' + E(card.id) + '-help">i</button><span class="demo-build-tooltip" role="tooltip" id="' + E(card.id) + '-help">' + E(help) + '</span></span>'+(deal?'<a href="'+E(deal)+'" target="_blank" rel="noopener">Deal ↗</a>':'')+'</div><p class="demo-build-status" role="status"></p><details><summary>Why this is here</summary><blockquote>'+E(source.excerpt)+'</blockquote><p>'+E(source.author)+' · '+E(source.at)+(link?' · <a href="'+E(link)+'" target="_blank" rel="noopener">Original source ↗</a>':'')+'</p>'+(card.portal?'<p>DDG observation: '+E(card.portal.observed_at||'Time unavailable')+' · '+E(card.portal.status)+'</p>':'')+'<p>Copying does not start a build or mark preparation complete. Codex rechecks current sources, existing portals and your permissions before acting.</p></details></article>';
}
function install(doc){
 let state=null,message='',busy=false,requestId=0,lastCards='';
 const query=root.location?.search||'';
 async function request(body,id){
  const params=new URLSearchParams(query);if(id)params.set('id',id);
  const response=await root.fetch('/api/demo-preparation'+(params.toString()?'?'+params.toString():''),body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{cache:'no-store'});
  const result=await response.json();if(!response.ok)throw Error(result.error||'Demo preparation is unavailable.');return result;
 }
 function settingsHost(){let host=doc.getElementById('demo-flow-settings');if(!host){const panel=doc.getElementById('settings-panel-general');if(!panel)return null;host=doc.createElement('div');host.id='demo-flow-settings';panel.append(host);}return host;}
 function dirty(){const f=doc.getElementById('demo-standard-flow'),n=doc.getElementById('demo-preferences-notes');return !!(f&&(f.value!==f.defaultValue||n?.value!==n?.defaultValue));}
 function renderSettings(force=false){
  const host=settingsHost();if(!host)return;
  if(!force&&(dirty()||host.contains(doc.activeElement))){const status=doc.getElementById('demo-flow-status');if(status)status.textContent=message;return;}
  const open=host.querySelector('details')?.open,prefs=state?.preferences;
  host.innerHTML='<details class="demo-flow-settings"'+(open?' open':'')+'><summary>Demo preparation · your standard flow</summary><p>Demo prep cards appear in Customer work when saved notes or a verified upcoming invitation support a demo you are preparing. A deal-specific agenda takes priority.</p><form id="demo-flow-form"><label for="demo-standard-flow">Standard demo flow</label><textarea id="demo-standard-flow" rows="9" maxlength="6000" '+(!prefs||busy?'disabled':'')+'>'+E((prefs?.flow||[]).join('\n'))+'</textarea><p class="settings-hint">One step per line, up to 12. Keep the flow focused on customer outcomes and omit irrelevant features.</p><label for="demo-preferences-notes">Additional demo preferences</label><textarea id="demo-preferences-notes" rows="3" maxlength="2000" '+(!prefs||busy?'disabled':'')+' placeholder="For example: keep the story brief; show reporting first.">'+E(prefs?.notes||'')+'</textarea><div class="demo-build-actions"><button type="submit" class="quiet-button" '+(!prefs||busy?'disabled':'')+'>Save demo flow</button><button type="button" class="text-button" id="demo-flow-default" '+(!prefs||busy?'disabled':'')+'>Use standard flow</button></div></form><p id="demo-flow-status" role="status">'+E(message)+'</p><p class="settings-hint">These preferences stay local. The card copies a prompt; it does not grant DDG, source, build or calendar permissions.</p></details>';
 }
 function renderCards(force=false){
  const panel=doc.getElementById('external-panel');if(!panel)return;
  let host=doc.getElementById('demo-preparation-cards');if(!host){host=doc.createElement('section');host.id='demo-preparation-cards';host.setAttribute('aria-label','Demo preparation');panel.prepend(host);}
  const cards=state?.cards||[],existing=[...doc.querySelectorAll('[data-task-card]')];
  const targets=new Map(cards.map(c=>[c.id,c.parent_task_id?existing.find(el=>el.dataset.taskCard===c.parent_task_id):null]));
  const signature=JSON.stringify(cards)+JSON.stringify(cards.map(c=>!!targets.get(c.id)));
  if(!force&&signature===lastCards&&cards.every(c=>doc.querySelector('[data-demo-build="'+c.id+'"]')))return;
  lastCards=signature;
  for(const old of doc.querySelectorAll('[data-demo-build]'))old.remove();
  const standalone=[];
  for(const card of cards){const target=targets.get(card.id);if(target){const node=doc.createElement('div');node.innerHTML=cardHTML(card,true);target.append(node.firstElementChild);}else standalone.push(card);}
  host.hidden=!standalone.length;host.innerHTML=standalone.map(c=>cardHTML(c)).join('');
 }
 async function load(){const id=++requestId;try{const next=await request();if(id!==requestId)return;state=next;message='';renderSettings();renderCards();}catch(error){if(id!==requestId)return;message=error.message;renderSettings();}}
 doc.addEventListener('submit',async event=>{
  if(event.target.id!=='demo-flow-form')return;event.preventDefault();if(busy||!state)return;
  const body={action:'preferences',revision:state.preferences.revision,flow:doc.getElementById('demo-standard-flow').value.split('\n').map(s=>s.trim()).filter(Boolean),notes:doc.getElementById('demo-preferences-notes').value};
  busy=true;++requestId;try{const prefs=await request(body);state={...state,preferences:prefs};message='Demo flow saved on this computer.';renderSettings(true);await load();message='Demo flow saved on this computer.';}catch(error){message=error.message;}finally{busy=false;if(!dirty())renderSettings(true);else renderSettings();renderCards(true);}
 });
 doc.addEventListener('click',async event=>{
  const button=event.target.closest?.('button');if(!button)return;
  if(button.id==='demo-flow-default'&&state&&!busy){doc.getElementById('demo-standard-flow').value=state.preferences.default_flow.join('\n');doc.getElementById('demo-flow-status').textContent='Standard flow restored in the editor. Save to apply it.';return;}
  const id=button.dataset.copyDemoPrep;if(!id)return;
  const card=button.closest('[data-demo-build]'),status=card.querySelector('.demo-build-status');button.disabled=true;
  try{
   const result=await request(null,id);
   try{await root.navigator.clipboard.writeText(result.prompt);status.textContent='Copied. Paste into Codex to prepare this demo.';}
   catch{let fallback=card.querySelector('.demo-copy-fallback');if(!fallback){fallback=doc.createElement('textarea');fallback.className='demo-copy-fallback';fallback.readOnly=true;fallback.setAttribute('aria-label','Demo prep prompt to copy');card.append(fallback);}fallback.value=result.prompt;fallback.focus();fallback.select();status.textContent='Clipboard unavailable. Copy the selected prompt below.';}
  }catch(error){status.textContent=error.message;}finally{button.disabled=false;}
 });
 doc.addEventListener('workbench-rendered',()=>renderCards());
 root.addEventListener?.('focus',load);doc.addEventListener('visibilitychange',()=>{if(!doc.hidden)void load();});
 // Same passive browser-refresh cadence as the work list; no model call or job.
 root.setInterval?.(()=>{if(!doc.hidden)void load();},60000);
 renderSettings();void load();return {load,renderCards,renderSettings};
}
const api={install,cardHTML,safeUrl};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.WorkbenchDemoPreparation=api;
if(root.document)root.document.addEventListener('DOMContentLoaded',()=>install(root.document));
})(typeof globalThis!=='undefined'?globalThis:this);
