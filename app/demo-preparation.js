/* Local demo-flow preferences and a fresh, copy-only Codex handoff. */
(function(root){'use strict';
const E=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let selectedDemo;
function safeUrl(value){try{const u=new URL(value);return u.protocol==='https:'&&!u.username&&!u.password?u.href:'';}catch{return '';}}
function portalLabel(status){if(['in_progress','running','generating','generation_in_progress'].includes(status))return 'Demo account generating';if(['queued','pending','accepted'].includes(status))return 'Demo account queued';if(['complete','completed','generation_complete'].includes(status))return 'Demo account generated · verify demo readiness';if(status==='failed')return 'Demo account generation needs attention';return 'Recheck the saved demo account';}
function agendaKey(card){return 'workbench-demo-agenda:'+card;}
function unsavedAgenda(card){
 const list=steps=>steps.map(step=>'<li>'+E(step)+'</li>').join('');
 const initial=card.flow.join('\n');
 try{const saved=JSON.parse(root.sessionStorage.getItem(agendaKey(card.id)));if(saved?.revision===card.agenda_revision&&typeof saved.text==='string')return saved.text;}catch{}
 return initial;
}
function storeDraft(editor){
 try{
  const key=agendaKey(editor.dataset.demoAgenda);
  if(editor.value===editor.dataset.agendaOriginal)root.sessionStorage.removeItem(key);
  else root.sessionStorage.setItem(key,JSON.stringify({revision:Number(editor.dataset.agendaRevision),text:editor.value}));
 }catch{}
}
function bodyHTML(card){
 const source=card.source||{},link=safeUrl(source.url),id=E(card.id);
 const help='Copies this agenda into a Codex prompt. Codex checks for an existing DDG account or job, uses Breeze and available native tools, and verifies and arranges the demo tabs. Paste the prompt into Codex to start.';
 const list=steps=>steps.map(step=>'<li>'+E(step)+'</li>').join('');
 const initial=card.flow.join('\n'),draft=unsavedAgenda(card),editorId='demo-agenda-'+id;
 return `<div class="demo-build-body">${card.summary?`<p>${E(card.summary)}</p>`:''}<div class="demo-agenda"><h3>Demo agenda</h3><ul data-demo-bullets>${list(draft.split('\n').filter(step=>step.trim()))}</ul><details class="demo-agenda-edit"><summary>Edit agenda</summary><textarea id="${editorId}" aria-label="Edit demo agenda" class="demo-agenda-editor" maxlength="3612" data-demo-agenda="${id}" data-agenda-revision="${E(card.agenda_revision)}" data-agenda-original="${E(initial)}" rows="6">${E(draft)}</textarea><p class="settings-hint"><span data-agenda-basis>${E(card.flow_basis)}</span> · One step per line</p></details></div><div class="demo-build-actions"><button type="button" class="quiet-button" data-copy-demo-prep="${id}">Copy Codex demo build prompt</button><span class="demo-build-help"><button type="button" class="demo-build-info" aria-label="How demo preparation works" aria-describedby="${id}-help">i</button><span class="demo-build-tooltip" role="tooltip" id="${id}-help">${E(help)}</span></span></div><p class="demo-build-status" role="status"></p><details><summary>More context</summary><blockquote>${E(source.excerpt)}</blockquote><p>${E(source.author)} · ${E(source.at)}${link?` · <a href="${E(link)}" target="_blank" rel="noopener">Original source ↗</a>`:''}</p>${card.portal?`<p>${E(portalLabel(card.portal.status))} · ${E(card.portal.observed_at||'Time unavailable')}</p>`:''}</details></div>`;
}
function install(doc){
 let state=null,message='',busy=false,requestId=0;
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
  host.innerHTML='<details class="demo-flow-settings"'+(open?' open':'')+'><summary>Demo preparation · your standard flow</summary><p>Demo prep cards appear in Customer work when a completed prep with the rep or an explicit agreement supports a demo you are preparing. A deal-specific agenda takes priority.</p><form id="demo-flow-form"><label for="demo-standard-flow">Standard demo flow</label><textarea id="demo-standard-flow" rows="9" maxlength="6000" '+(!prefs||busy?'disabled':'')+'>'+E((prefs?.flow||[]).join('\n'))+'</textarea><p class="settings-hint">One step per line, up to 12. Keep the flow focused on customer outcomes and omit irrelevant features.</p><label for="demo-preferences-notes">Additional demo preferences</label><textarea id="demo-preferences-notes" rows="3" maxlength="2000" '+(!prefs||busy?'disabled':'')+' placeholder="For example: keep the story brief; show reporting first.">'+E(prefs?.notes||'')+'</textarea><div class="demo-build-actions"><button type="submit" class="quiet-button" '+(!prefs||busy?'disabled':'')+'>Save demo flow</button><button type="button" class="text-button" id="demo-flow-default" '+(!prefs||busy?'disabled':'')+'>Use standard flow</button></div></form><p id="demo-flow-status" role="status">'+E(message)+'</p><p class="settings-hint">These preferences stay local. The card copies a prompt; it does not grant DDG, source, build or calendar permissions.</p></details>';
 }
 const dialog=doc.getElementById('settings-dialog'),panel=doc.getElementById('settings-panel-general');
 const visible=()=>!doc.hidden&&dialog?.open&&panel&&!panel.hidden;
 const canReload=()=>visible()&&!busy&&!dirty()&&!doc.getElementById('demo-flow-settings')?.contains(doc.activeElement);
 let loading=false,timer;
 async function load(){
  if(loading||!canReload())return;
  const id=++requestId;
  loading=true;
  try{
   const next=await request();
   // Keep the revision paired with the editor even if the user started typing during the read.
   if(id!==requestId||!canReload())return;
   if(state&&!message&&JSON.stringify(state.preferences)===JSON.stringify(next.preferences))return;
   state=next;message='';renderSettings();
  }catch(error){
   if(id!==requestId||!canReload())return;
   message=error.message;renderSettings();
  }finally{loading=false;}
 }
 doc.addEventListener('submit',async event=>{
  if(event.target.id!=='demo-flow-form')return;event.preventDefault();if(busy||!state)return;
  const flow=doc.getElementById('demo-standard-flow'),notes=doc.getElementById('demo-preferences-notes');
  const text=flow.value;
  const body={action:'preferences',revision:state.preferences.revision,flow:text.split('\n').map(s=>s.trim()).filter(Boolean),notes:notes.value};
  busy=true;++requestId;
  try{
   const prefs=await request(body);
   state={...state,preferences:prefs};
   // Newer keystrokes remain dirty if they landed while the save was in flight.
   flow.defaultValue=text;notes.defaultValue=body.notes;
   message='Demo flow saved on this computer.';
   doc.dispatchEvent(new CustomEvent('workbench-demo-preparation-saved',{detail:message}));
  }catch(error){message=error.message;}
  finally{busy=false;renderSettings();}

 });
 function stepsIn(editor){return editor.value.split('\n').map(step=>step.trim()).filter(Boolean);}
 const savingAgendas=new WeakSet();
 async function saveAgenda(editor){
  if(savingAgendas.has(editor)||editor.value===editor.dataset.agendaOriginal)return;
  const sent=editor.value;
  const card=editor.closest('[data-demo-build]'),status=card.querySelector('.demo-build-status');
  savingAgendas.add(editor);
  let saved;
  try{
   saved=await request({action:'agenda',id:editor.dataset.demoAgenda,flow:stepsIn(editor),revision:Number(editor.dataset.agendaRevision)});
   const text=saved.flow.join('\n'),changed=editor.value!==sent,current=editor.value;
   editor.defaultValue=text;editor.value=changed?current:text;
   editor.dataset.agendaRevision=saved.agenda_revision;editor.dataset.agendaOriginal=text;
   card.querySelector('[data-agenda-basis]').textContent=saved.flow_basis;
   storeDraft(editor);
   status.textContent='Agenda saved.';
  }catch(error){status.textContent=error.message;}
  finally{savingAgendas.delete(editor);}
  if(saved&&editor.value!==editor.dataset.agendaOriginal)void saveAgenda(editor);
 }
 doc.addEventListener('input',event=>{
  const editor=event.target.closest?.('[data-demo-agenda]');if(!editor)return;
  storeDraft(editor);
  const list=editor.closest('[data-demo-build]').querySelector('[data-demo-bullets]');
  list.replaceChildren(...stepsIn(editor).map(step=>{
   const item=doc.createElement('li');item.textContent=step;return item;
  }));
 });
 doc.addEventListener('change',event=>{
  const editor=event.target.closest?.('[data-demo-agenda]');
  if(editor)void saveAgenda(editor);
 });
 doc.addEventListener('click',async event=>{
  const summary=event.target.closest?.('[data-demo-summary]');
  if(summary)selectedDemo=summary.parentElement.open?null:summary.closest('[data-demo-build]').dataset.demoBuild;
  const button=event.target.closest?.('button');if(!button)return;
  if(button.id==='demo-flow-default'&&state&&!busy){doc.getElementById('demo-standard-flow').value=state.preferences.default_flow.join('\n');doc.getElementById('demo-flow-status').textContent='Standard flow restored in the editor. Save to apply it.';return;}
  if(!button.dataset.copyDemoPrep)return;
  const card=button.closest('[data-demo-build]'),editor=card.querySelector('[data-demo-agenda]'),status=card.querySelector('.demo-build-status');
  button.disabled=true;
  try{
   const result=await request({action:'handoff',id:editor.dataset.demoAgenda,flow:stepsIn(editor)});
   try{await root.navigator.clipboard.writeText(result.prompt);status.textContent='Prompt copied. Paste into Codex to prepare this demo.';}
   catch{
    let fallback=card.querySelector('.demo-copy-fallback');
    if(!fallback){fallback=doc.createElement('textarea');fallback.className='demo-copy-fallback';fallback.readOnly=true;fallback.setAttribute('aria-label','Demo prep prompt to copy');status.after(fallback);}
    fallback.value=result.prompt;fallback.defaultValue=result.prompt;fallback.focus();fallback.select();status.textContent='Clipboard unavailable. Copy the selected prompt below.';
   }
  }catch(error){status.textContent=error.message;}
  finally{button.disabled=false;}

 });
 function sync(){
  root.clearInterval(timer);
  if(!visible())return;
  void load();
  timer=root.setInterval(load,60000);
 }
 if(dialog&&panel){
  const observer=new root.MutationObserver(sync);
  observer.observe(dialog,{attributes:true,attributeFilter:['open']});
  observer.observe(panel,{attributes:true,attributeFilter:['hidden']});
  root.addEventListener('focus',load);
  doc.addEventListener('visibilitychange',sync);
  sync();
 }
 return {load,renderSettings};
}
const isOpen=(id,rank)=>selectedDemo===undefined?rank===1:selectedDemo===id;
const api={install,bodyHTML,isOpen,safeUrl};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.WorkbenchDemoPreparation=api;
if(root.document)root.document.addEventListener('DOMContentLoaded',()=>install(root.document));
})(typeof globalThis!=='undefined'?globalThis:this);
