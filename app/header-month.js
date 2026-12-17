/* Month selection is a local view. Source months and clocks are never rewritten. */
(function(root){
'use strict';
const valid=month=>/^\d{4}-(0[1-9]|1[0-2])$/.test(month||'');
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const zoneFor=data=>data?.profile?.organization?.timezone||'America/New_York';
function currentMonth(now=new Date(),zone='America/New_York'){
 const parts=Object.fromEntries(new Intl.DateTimeFormat('en-US',{timeZone:zone,year:'numeric',month:'2-digit'}).formatToParts(now).filter(p=>p.type!=='literal').map(p=>[p.type,p.value]));
 return parts.year+'-'+parts.month;
}
function shift(month,amount){if(!valid(month)||!Number.isInteger(amount))return null;const d=new Date(month+'-15T12:00:00Z');d.setUTCMonth(d.getUTCMonth()+amount);return d.toISOString().slice(0,7)}
function label(month,long=false){return valid(month)?new Intl.DateTimeFormat('en-US',{timeZone:'UTC',month:long?'long':'short',year:'numeric'}).format(new Date(month+'-15T12:00:00Z')):'Month unavailable'}
function monthName(month){return valid(month)?new Intl.DateTimeFormat('en-US',{timeZone:'UTC',month:'long'}).format(new Date(month+'-15T12:00:00Z')):'Unavailable'}
function localDay(now,zone){return new Intl.DateTimeFormat('en-US',{timeZone:zone,day:'numeric'}).format(now)}
function clock(value){return typeof value==='string'&&/(Z|[+-]\d{2}:\d{2})$/.test(value)&&Number.isFinite(Date.parse(value))?Date.parse(value):null}
function latest(candidates){return candidates.filter(Boolean).sort((a,b)=>(clock(b.as_of)??-Infinity)-(clock(a.as_of)??-Infinity))[0]}
function noCalls(month){return {month,external:null,internal:null,build:null,unclassified:null,ids_by_group:{external:[],internal:[],build:[],unclassified:[]},state:'unavailable',basis:'No month-specific saved CALL inventory is available. Missing coverage does not establish zero calls.'}}
function noRevenue(month){return {month,actual:null,goal:null,full_month_goal:null,led_wins:null,assisted_wins:null,supported_wins:null,credited_deal_count:null,state:'unavailable',basis:'No official saved scorecard is available for '+label(month)+'. Revenue, goal and credited wins are unavailable.'}}
function callGroup(type){return ['Internal - Call Prep','Internal - Deal Team Sync'].includes(type)?'internal':String(type||'').startsWith('Internal - Custom Demo Build')?'build':/^(Discovery -|Solution Considerations -|Business Considerations -)/.test(type||'')?'external':'unclassified'}
function verifiedRows(rows,month,zone,now,owner){
 const seen=new Set();return (rows||[]).filter(row=>{const p=row.properties||{},at=clock(p.hs_timestamp),id=String(row.id||'');if(!id||seen.has(id)||String(p.hubspot_owner_id)!==String(owner)||p.hs_call_status!=='COMPLETED'||at===null||at>+now||currentMonth(new Date(at),zone)!==month)return false;seen.add(id);return true});
}
function callsFor(data,month,now,zone){
 const s=data.snapshot||{},saved=s.metrics?.calls,activity=data.metric_insights?.monthly_activity?.[month];
 const monthly=s.monthly_metrics?.months?.[month]?.calls||s.monthly_metrics?.[month]?.calls;
 const candidates=[];
 if(saved&&(saved.month||s.month)===month)candidates.push({...saved,month});
 if(activity?.calls&&(!activity.calls.month||activity.calls.month===month))candidates.push({...activity.calls,month,as_of:activity.calls.as_of||activity.as_of,source:activity.calls.source||activity.source_url,basis:activity.calls.basis||activity.basis});
 if(monthly&&(!monthly.month||monthly.month===month))candidates.push({...monthly,month});
 const candidate=latest(candidates);
 if(candidate)return candidate;
 // A saved native inventory may contain verified rows for another month, but
 // its coverage cannot establish zero or a complete total in that month.
 const owner=data.profile?.hubspot_owner_id||data.profile?.hubspot?.owner_id;
 if(!saved?.source||!owner)return noCalls(month);
 const rows=verifiedRows(s.calls_records,month,zone,now,owner);
 if(!rows.length)return noCalls(month);
 const groups={external:[],internal:[],build:[],unclassified:[]};
 for(const row of rows)groups[callGroup(row.properties.hs_activity_type)].push(String(row.id));
 return {...noCalls(month),state:'partial',as_of:saved.as_of,source:saved.source,ids_by_group:groups,...Object.fromEntries(Object.entries(groups).map(([key,ids])=>[key,ids.length||null])),basis:'Known month-specific native CALL records only. This is a lower bound; a complete inventory for this month is unavailable.'};
}
function revenueFor(data,month){
 const s=data.snapshot||{},current=s.metrics?.revenue,history=s.scorecard_history?.months?.[month],monthly=s.monthly_metrics?.months?.[month]?.revenue||s.monthly_metrics?.[month]?.revenue;
 const candidates=[current,history,monthly].filter(r=>r?.month===month);
 const official=latest(candidates)||noRevenue(month),won=s.hubspot_won?.[month];
 if(!won&&s.hubspot_won_state&&month===s.hubspot_won_current_month)
  return {...official,...noRevenue(month),source_basis:'hubspot_won',deals:null};

 if(!won)return official;
 const officialTiers=new Map((official.deals||[]).map(row=>[String(row.id),row.tier]));
 const deals=won.deals.map(row=>({...row,tier:officialTiers.get(String(row.id))||'Unclassified'}));
 const count=tier=>deals.filter(row=>row.tier===tier).length;
 const target=String(official.full_month_goal_display||'').replaceAll(',','').match(/^\$([\d.]+)([KMB])?$/i);
 const goal=official.full_month_goal??(target?Number(target[1])*({K:1e3,M:1e6,B:1e9}[target[2]?.toUpperCase()]||1):null);
 return {...official,...won,deals,source_basis:'hubspot_won',hex_as_of:official.as_of,
  basis:'HubSpot Closed Won deals with logged PreSales work and verified net MRR.',
  attainment:official.goal>0?won.actual/official.goal:null,
  full_month_attainment_display:goal>0?(official.full_month_goal==null&&target?.[2]?'≈':'')+Math.round(won.actual/goal*100)+'%':null,
  credited_deal_count:deals.length,led_wins:count('Led'),assisted_wins:count('Assisted'),
  supported_wins:count('Supported'),unclassified_wins:count('Unclassified'),added_24h:null};
}
function roadblocksFor(data,month,now,zone){
 const ledger=data.product_roadblocks,rows=ledger?.roadblocks;
 if(!Array.isArray(rows)||data.source_errors?.some(e=>e.source==='product-roadblocks.json'))return {count:null,rows:[],state:'unavailable'};
 const statuses=['submitted','submitted_verified','submission_verified','verified_submitted','native_verified'];
 const excluded=new Set(rows.filter(r=>r.eligibility?.eligible===false).map(r=>r.id)),seen=new Set(),selected=[];let missing=false;
 for(const row of rows){if(!row.id||excluded.has(row.id)||!statuses.includes(row.status))continue;const at=clock(row.submitted_at||row.submission_at||row.intent_at);if(at===null){missing=true;continue}if(at>+now||currentMonth(new Date(at),zone)!==month||seen.has(row.id))continue;seen.add(row.id);selected.push(row)}
 return {count:missing?null:selected.length,known_count:selected.length,rows:selected,state:missing?'incomplete':'saved'};
}
function project(data,selection,now=new Date()){
 const zone=zoneFor(data),current=currentMonth(now,zone),month=valid(selection)&&selection<=current?selection:current,s=data.snapshot||{},calls=callsFor(data,month,now,zone),revenue=revenueFor(data,month),roadblocks=roadblocksFor(data,month,now,zone);
 const owner=data.profile?.hubspot_owner_id||data.profile?.hubspot?.owner_id;
 const ids=new Set(Object.values(calls.ids_by_group||{}).flat().map(String));
 const seenRows=new Set(),rows=(s.calls_records||[]).filter(r=>{const id=String(r.id);if(!ids.has(id)||seenRows.has(id)||clock(r.properties?.hs_timestamp)===null||currentMonth(new Date(r.properties.hs_timestamp),zone)!==month)return false;seenRows.add(id);return true});
 // Mid-month is an explicit reference for month-only legacy drilldowns. The
 // separate observed/source clocks above always remain their actual values.
 const referenceDate=month===current?now:new Date(month+'-15T12:00:00Z');
 const sourceMonths=new Set([...Object.keys(s.scorecard_history?.months||{}),...Object.keys(s.monthly_metrics?.months||{}),...Object.keys(s.hubspot_won||{}),s.month,month].filter(valid)),history={...(s.scorecard_history?.months||{})},activity={...(data.metric_insights?.monthly_activity||{})};
 for(const key of sourceMonths){history[key]=revenueFor(data,key);activity[key]={...activity[key],calls:callsFor(data,key,now,zone)};}
 const scopedCosts={...data.automation_costs,months:Object.fromEntries(Object.entries(data.automation_costs?.months||{}).filter(([,row])=>row.reporting_scope==='daily_review_verified_windows'))};
 const projected={...data,automation_costs:scopedCosts,header_month:month,header_current_month:current,metric_insights:{...data.metric_insights,monthly_activity:activity},snapshot:{...s,month,scorecard_history:{...s.scorecard_history,months:history},metrics:{...s.metrics,calls,revenue},calls_records:rows,scorecard_reconciliation:revenue.reconciliation||{}}};
 return {month,current,zone,calls,revenue,roadblocks,data:projected,referenceDate,owner};
}
function selectorHTML(month,{now=new Date(),zone='America/New_York',minMonth}={}){
 const current=currentMonth(now,zone),selected=valid(month)&&month<=current?month:current,prev=shift(selected,-1),next=shift(selected,1);
 const day=localDay(now,zone),date=current+'-'+day.padStart(2,'0');
 const today=selected===current?'<time class="header-month-day" datetime="'+date+'" aria-label="Today, '+esc(monthName(current)+' '+day)+'">'+day+'</time>':'';
 return '<nav class="header-month-selector" aria-label="Header metrics month"><button type="button" class="header-month-step" data-header-month="'+prev+'" aria-label="Previous month: '+esc(label(prev,true))+'" '+(valid(minMonth)&&prev<minMonth?'disabled':'')+'><span aria-hidden="true">‹</span></button><span class="header-month-label" aria-live="polite" aria-atomic="true" aria-label="'+esc(label(selected,true))+'" title="'+esc(label(selected,true))+'">'+esc(monthName(selected))+today+'</span><button type="button" class="header-month-step" data-header-month="'+next+'" aria-label="Next month: '+esc(label(next,true))+'" '+(next>current?'disabled':'')+'><span aria-hidden="true">›</span></button></nav>';
}
function mount(host,options={}){
 if(!host)return;host.classList.add('header-month-host');host.querySelector(':scope > .header-month-selector')?.remove();host.insertAdjacentHTML('afterbegin',selectorHTML(options.month,options));
 const nav=host.querySelector(':scope > .header-month-selector');nav.addEventListener('click',event=>{const b=event.target.closest('[data-header-month]');if(!b||b.disabled)return;const backwards=b.getAttribute('aria-label').startsWith('Previous');options.onChange?.(b.dataset.headerMonth,b);const replacement=host.querySelectorAll('[data-header-month]')[backwards?0:1];if(replacement&&!replacement.disabled)replacement.focus({preventScroll:true});else{const label=host.querySelector('.header-month-label');label?.setAttribute('tabindex','-1');label?.focus({preventScroll:true});}});
 return nav;
}
const api={valid,currentMonth,localDay,shift,label,zoneFor,clock,callsFor,revenueFor,roadblocksFor,project,selectorHTML,mount};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.WorkbenchHeaderMonth=api;
})(typeof globalThis!=='undefined'?globalThis:this);
