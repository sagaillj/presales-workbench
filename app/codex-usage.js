/* Provider observations are read locally; this panel never starts model work. */
(function(root){'use strict';
const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const n=v=>Number.isFinite(v)?new Intl.NumberFormat('en-US',{maximumFractionDigits:2}).format(v):'Unavailable';
const usd=v=>Number.isFinite(v)?new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'}).format(v/1e6):'Collecting baseline';
function render(s){
 if(!s)return '<p>Daily review usage is loading.</p>';
 if(s.scope!=='daily_review_runs'||!s.daily_runs)return '<details class="codex-provider-details"><summary><strong>Daily review usage</strong><span>Not measured yet</span></summary><p>Only measured Workbench daily-review runs are included. Setup conversations, onboarding, manual chats and account-wide totals are excluded. The next daily run will record its own token and provider-usage observations automatically.</p></details>';
 const t=s.tokens||{},d=s.observed_window_deltas||{},gaps=[...new Set((s.gaps||[]).map(x=>x.code))],card=(label,value,note)=>'<article class="ops-card"><h3>'+E(label)+'</h3><strong>'+E(value)+'</strong><p>'+E(note)+'</p></article>';
 return '<details class="codex-provider-details"><summary><strong>Daily review usage</strong><span>'+E(s.token_events?n(t.total_tokens)+' measured daily-review tokens this week':'Waiting for daily-run observations')+'</span></summary><p>Local observations from '+E(s.daily_runs)+' recorded daily-review run(s). Week of '+E(s.week)+'. This preview is separate from fleet reports.</p><div class="ops-grid">'+
 card('Input tokens',s.token_events?n(t.input_tokens):'Unavailable','Includes cached input. Only token intervals wholly inside a recorded daily run are included.')+
 card('Net-new input',s.token_events?n(t.input_tokens-t.cached_input_tokens):'Unavailable','Input minus cached input. No price or credit conversion is inferred.')+
 card('Cached input',s.token_events?n(t.cached_input_tokens):'Unavailable',Number.isFinite(t.input_tokens)&&t.input_tokens>0?n(100*t.cached_input_tokens/t.input_tokens)+'% of input; a subset, not additional tokens.':'A subset of input, not additional tokens.')+
 card('Output tokens',s.token_events?n(t.output_tokens):'Unavailable','Reasoning tokens are included; '+(s.token_events?n(t.reasoning_output_tokens):'unavailable')+' reasoning tokens observed.')+
 card('Provider dollar usage · observed',usd(d.native_usd_micros),'Change between provider readings wholly inside the same daily run and this week. Not an invoice or a charge inferred from tokens.')+
 card('Credits · provider estimate',d.estimated_credits_micros==null?'Collecting baseline':n(d.estimated_credits_micros/1e6),'An estimate reported by Codex, not verified credit debits. Zero does not imply zero dollar usage.')+
 '</div><p>Recording and refresh use ordinary code, with no assistant calls. Tokens refresh at most once a minute; provider totals at most every five minutes while Workbench runs.</p><details><summary>Scope, freshness and missing observations</summary><p>'+E(s.basis)+'</p><p>Recorded daily-run token events: '+E(s.token_events)+'. Observed: '+E(s.last_token_event_at||'Not recorded')+'. Source checked '+E(s.last_source_checked_at||'Not recorded')+'. Remaining source bytes: '+E(n(s.source_pending_bytes||0))+'.</p><p>Coverage notes: '+E(gaps.length?gaps.join(', '):'No saved gaps')+'.</p><p>Setup/manual chats, onboarding, lifetime totals and account-wide consumption are excluded. Interrupted runs stop accumulating after their saved finish or heartbeat expiry. Source messages, credentials and chat text are not recorded or uploaded by this collector. The current shared reporting schema stays unchanged until the team update is reviewed.</p></details></details>';
}
if(typeof module!=='undefined')module.exports={render,usd};
if(!root.document)return;let state=null,loading=false,last=0,lastKey='';
function mount(){for(const host of root.document.querySelectorAll('.codex-local-panel')){const markup=render(state);if(host.dataset.codexMarkup!==markup){const open=host.querySelector('details')?.open??host.dataset.codexOpen==='true';host.innerHTML=markup;if(open&&host.querySelector('details'))host.querySelector('details').open=true;host.dataset.codexMarkup=markup;}}}
async function load(){const query=new URLSearchParams(root.location.search||''),week=root.document.getElementById('ops-week')?.value;if(week)query.set('week',week);const key=query.toString();if(loading||(key===lastKey&&Date.now()-last<60000))return;loading=true;try{const r=await root.fetch('/api/codex-usage'+(key?'?'+key:''));if(!r.ok)throw Error();state=await r.json();last=Date.now();lastKey=key;}catch(_){state=null;}finally{loading=false;mount();}}
root.document.addEventListener('DOMContentLoaded',()=>{mount();new MutationObserver(mount).observe(root.document.body,{childList:true,subtree:true});});
function diagnosticsVisible(){
 return root.document.getElementById('settings-dialog')?.open && !root.document.getElementById('settings-panel-diagnostics')?.hidden;
}
root.document.addEventListener('click',e=>{const id=e.target.closest('button')?.id;if(['settings-tab-diagnostics','ops-refresh'].includes(id)||id==='settings-toggle'&&diagnosticsVisible())load();});
root.document.addEventListener('change',e=>{if(e.target.id==='ops-week')load();});
root.setInterval(()=>{if(diagnosticsVisible())load();},60000);
})(typeof globalThis!=='undefined'?globalThis:this);
