(function(root){
'use strict';
const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const safeUrl=value=>{try{const u=new URL(value);return u.protocol==='https:'&&!u.username?u.href:'';}catch(_){return '';}};
function sourceHTML(source){const url=safeUrl(source?.url);return '<blockquote>'+E(source?.excerpt)+'</blockquote><p>'+E(source?.author)+' · '+E(source?.at)+(url?' · <a href="'+E(url)+'" target="_blank" rel="noopener">Original source ↗</a>':'')+'</p>';}
function roleHTML(role){
 const url=safeUrl(role.url),evidence=[role.source,...(role.fit_evidence||[])].filter((s,i,a)=>s&&a.findIndex(other=>other?.url===s.url&&other?.excerpt===s.excerpt)===i);
 return '<article class="career-suggestion" data-career-card="'+E(role.id)+'"><p class="ops-eyebrow">Optional · '+E(role.employer)+(role.decision==='saved'?' · Saved':role.decision==='interested'?' · Interested':'')+'</p><h3>'+E(role.title)+'</h3><p>This role may be worth a look. Does it interest you?</p><ul>'+(role.fit_reasons||[]).map(reason=>'<li>'+E(reason)+'</li>').join('')+'</ul><p>'+E((role.locations||[]).join(' · '))+' · '+E(role.posting_state==='open_recently_verified'?'Posting recently checked open':'Recheck that the role is still open')+'</p>'+(url?'<a href="'+E(url)+'" target="_blank" rel="noopener">Review job description ↗</a>':'')+'<details><summary>Why this appeared and what to check</summary>'+evidence.map(sourceHTML).join('')+'<p>'+E(role.eligibility_note)+'</p><ul>'+(role.requirements_to_check||[]).map(reason=>'<li>'+E(reason)+'</li>').join('')+'</ul><p>These private choices do not send a message, apply or notify anyone.</p></details><div class="career-decisions">'+[['interested','Interested'],['saved','Save for later'],['dismissed','Not for me']].map(([value,label])=>'<button type="button" class="quiet-button" data-career-decision="'+value+'" data-career-role="'+E(role.id)+'" aria-pressed="'+(role.decision===value)+'">'+label+'</button>').join('')+'</div></article>';
}
function install(doc){
 let state=null,message='',busy=false,requestId=0;
 const query=root.location?.search||'';
 async function request(body){const response=await root.fetch('/api/career-opportunities'+query,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});const data=await response.json();if(!response.ok)throw Error(data.error||'Career suggestions are unavailable.');return data;}
 function settingsHost(){let host=doc.getElementById('career-settings');if(!host){const section=doc.getElementById('settings-panel-general');if(!section)return null;host=doc.createElement('div');host.id='career-settings';section.append(host);}return host;}
 function renderSettings(force=false){
  const host=settingsHost();if(!host)return;
  const roles=doc.getElementById('career-desired-roles'),enabled=doc.getElementById('career-enabled');
  if(!force&&roles&&(roles.value!==roles.defaultValue||enabled.checked!==enabled.defaultChecked)){const status=doc.getElementById('career-settings-status');if(status)status.textContent=message;return;}
  const open=host.querySelector('details')?.open,active=host.contains(doc.activeElement)?doc.activeElement:null,focusId=active?.id,focusSubmit=active?.type==='submit';
  host.innerHTML='<details class="career-settings"'+(open?' open':'')+'><summary>Private career interests · optional</summary><p>Show source-backed suggestions in Internal work. Your choices stay local and do not count as tasks or time saved.</p><form id="career-preferences-form"><label><input type="checkbox" id="career-enabled" '+(state?.enabled?'checked ':'')+(!state||busy?'disabled ':'')+'> Surface optional career suggestions</label><label for="career-desired-roles">Desired HubSpot roles</label><textarea id="career-desired-roles" rows="3" maxlength="2000" placeholder="One role or direction per line" '+(!state||busy?'disabled':'')+'>'+E((state?.desired_hubspot_roles||[]).join('\n'))+'</textarea><p>Examples: Solutions Architect, Solutions Engineering leadership. This states your interests; it does not establish eligibility or open new source access.</p><button type="submit" class="quiet-button" '+(!state||busy?'disabled':'')+'>Save career settings</button></form><p class="career-status" id="career-settings-status" role="status">'+E(message)+'</p><p>Saved source coverage: '+E(state?.coverage?.state||'not reviewed')+' · '+E((state?.coverage?.scopes||[]).join('; ')||'No approved job-channel review recorded')+'.</p><p>'+E(state?.dismissed_count||0)+' dismissed suggestion(s) preserved. Saved and interested choices are retained when suggestions are disabled.</p><p>No applications, messages, manager notifications or new source permissions.</p></details>';
  if(focusId)doc.getElementById(focusId)?.focus();else if(focusSubmit)host.querySelector('[type="submit"]')?.focus();
 }
 function render(){
  const host=doc.getElementById('career-panel');if(host){const active=doc.activeElement,decision=active?.dataset?.careerDecision,role=active?.dataset?.careerRole,expanded=new Set([...host.querySelectorAll('[data-career-card] details[open]')].map(detail=>detail.closest('[data-career-card]').dataset.careerCard)),roles=state?.enabled?(state.roles||[]):[];
   host.innerHTML=roles.length?'<section class="career-easter-eggs"><header><div><h2 id="career-suggestions-title" tabindex="-1">An optional next step</h2><p class="source-note">Private career ideas, outside your work list.</p></div><button type="button" id="career-refresh" class="text-button">Refresh saved suggestions</button></header><p class="career-status" role="status">'+E(message)+'</p>'+roles.map(roleHTML).join('')+'</section>':'';
   for(const card of host.querySelectorAll('[data-career-card]'))if(expanded.has(card.dataset.careerCard))card.querySelector('details').open=true;
   if(role){const replacement=[...host.querySelectorAll('[data-career-decision]')].find(button=>button.dataset.careerRole===role&&button.dataset.careerDecision===decision);(replacement||host.querySelector('[data-career-decision]')||doc.getElementById('tab-internal'))?.focus();}
  }renderSettings();
 }
 async function load(){const id=++requestId;try{const next=await request();if(id!==requestId)return;state=next;message='';}catch(error){if(id!==requestId)return;message=error.message;}render();}
 doc.addEventListener('click',async event=>{
  const button=event.target.closest?.('button');if(button?.id==='career-refresh'){if(!busy)void load();return;}
  if(!button?.dataset.careerDecision||!state||busy)return;
  busy=true;++requestId;try{state=await request({action:'decision',revision:state.revision,role_id:button.dataset.careerRole,decision:button.dataset.careerDecision});message='Saved privately.';}catch(error){message=error.message;}finally{busy=false;render();}
 });
 doc.addEventListener('submit',async event=>{
  if(event.target.id!=='career-preferences-form')return;event.preventDefault();if(!state||busy)return;
  const desired=doc.getElementById('career-desired-roles').value.split('\n').map(value=>value.trim()).filter(Boolean),enabled=doc.getElementById('career-enabled').checked;
  busy=true;++requestId;let saved=false;try{state=await request({action:'preferences',revision:state.revision,enabled,desired_hubspot_roles:desired});message='Career settings saved privately. Existing source permissions still apply.';saved=true;}catch(error){message=error.message;}finally{busy=false;if(saved)renderSettings(true);render();}
 });
 render();void load();return {load,render};
}
root.WorkbenchCareer={install,roleHTML,safeUrl};if(typeof module!=='undefined')module.exports=root.WorkbenchCareer;
if(root.document)root.document.addEventListener('DOMContentLoaded',()=>install(root.document));
})(typeof globalThis!=='undefined'?globalThis:this);
