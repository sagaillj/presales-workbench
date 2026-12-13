/* Read only when opened. Manual comparison files never leave this browser. */
(function(root){
'use strict';
const doc=root.document;
const states=['completed','quiet','partial','failed','blocked','cancelled','expired','interrupted','unverified','active','skipped'];
const keys=['counts','ended','verified','timed','retries','completion_pct','mean_s','min_s','max_s',
 'p50_s','p95_s','verified_mean_s','observed_usd','unknown_costs','observed_usd_per_finish'];
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const time=value=>{
 if(value==null)return '—';
 const s=Math.round(value);
 if(s===0 && value>0)return '<1s';
 if(s>=3600)return Math.floor(s/3600)+'h '+Math.floor(s%3600/60)+'m '+s%60+'s';
 return s>=60?Math.floor(s/60)+'m '+s%60+'s':s+'s';
};
const money=v=>v==null?'—':(v>0&&v<.001?'<$0.001':'$'+v.toFixed(3));
const percent=v=>v==null?'—':v.toFixed(1)+'%';
const ratio=s=>percent(s.completion_pct)+' ('+s.verified+'/'+s.ended+')';
const exact=(o,fields)=>o&&typeof o==='object'&&!Array.isArray(o)&&Object.keys(o).length===fields.length&&fields.every(k=>Object.hasOwn(o,k));
const count=x=>Number.isSafeInteger(x)&&x>=0&&x<=1e6;
const numeric=x=>x===null||(Number.isFinite(x)&&x>=0&&x<1e10);
const day=value=>typeof value==='string'&&/^\d{4}-\d\d-\d\d$/.test(value)&&Number.isFinite(Date.parse(value))&&new Date(value).toISOString().slice(0,10)===value;
function validStats(s,weekly=false){
 if(!exact(s,weekly?[...keys,'week']:keys)||!exact(s.counts,states)||!Object.values(s.counts).every(count))return false;
 if(!keys.slice(1).every(k=>numeric(s[k]))||![s.ended,s.verified,s.timed,s.retries,s.unknown_costs].every(count))return false;
 const n=Object.values(s.counts).reduce((a,v)=>a+v,0);
 const measured=s.timed>0;
 return s.ended===n-s.counts.active-s.counts.skipped&&s.verified===s.counts.completed+s.counts.quiet
   &&s.timed<=s.ended&&s.retries<=n&&s.unknown_costs<=s.ended
   &&(s.ended?(s.completion_pct!=null&&Math.abs(100*s.verified/s.ended-s.completion_pct)<.006):s.completion_pct===null)
   &&['mean_s','min_s','max_s','p50_s','p95_s'].every(k=>measured?(s[k]!=null&&s[k]>=s.min_s&&s[k]<=s.max_s):s[k]===null)
   &&(s.verified_mean_s===null||s.verified>0)
   &&(s.observed_usd===null)===(s.unknown_costs===s.ended)
   &&(s.verified&&s.observed_usd!==null?s.observed_usd_per_finish!=null&&Math.abs(s.observed_usd/s.verified-s.observed_usd_per_finish)<1e-6:s.observed_usd_per_finish===null);
}
function validate(file){
 if(!exact(file,['format','through','daily','hourly'])||file.format!=='workbench-timing-1'||!day(file.through))return false;
 const last=new Date(file.through), monday=last.getTime()-(last.getUTCDay()+6)%7*86400000;
 return ['daily','hourly'].every(k=>{
  const bundle=file[k];
  if(!exact(bundle,['summary','weekly'])||!validStats(bundle.summary)||!Array.isArray(bundle.weekly)||bundle.weekly.length!==6)return false;
  const rows=bundle.weekly;
  return rows.every((s,i)=>validStats(s,true)&&day(s.week)&&Date.parse(s.week)===monday-(5-i)*604800000)
    &&states.every(state=>rows.reduce((v,r)=>v+r.counts[state],0)===bundle.summary.counts[state])
    &&['timed','retries','unknown_costs'].every(field=>rows.reduce((v,r)=>v+r[field],0)===bundle.summary[field]);
 });
}
function snapshot(data){
 if(data.warnings.length)throw Error('Resolve measurement warnings first.');
 const file={format:'workbench-timing-1',through:data.through};
 for(const lane of ['daily','hourly']){
  const {summary,weekly}=data.lanes[lane];
  file[lane]={summary,weekly};
 }
 if(!validate(file))throw Error('Check timing coverage before sharing.');
 return file;
}
function table(columns, rows){
 return '<div class="rt-scroll" tabindex="0" role="region" aria-label="'+esc(columns[0])+'"><table><thead><tr>'+
 columns.map(c=>'<th scope="col">'+esc(c)+'</th>').join('')+'</tr></thead><tbody>'+
 rows.map(row=>'<tr>'+row.map((v,i)=>i?'<td>'+esc(v)+'</td>':'<th scope="row">'+esc(v)+'</th>').join('')+'</tr>').join('')+'</tbody></table></div>';
}
function cards(s,label){
 const items=[[label,s.ended?percent(s.completion_pct):'—'],['Average',time(s.mean_s)],
 ['Shortest',time(s.min_s)],['Longest',time(s.max_s)],['Median',time(s.p50_s)],['95th percentile',time(s.p95_s)]];
 return '<div class="rt-grid">'+items.map(([label,v])=>'<div><span>'+label+'</span><strong>'+esc(v)+'</strong></div>').join('')+'</div>';
}
function summary(bundle){
 const s=bundle.summary;
 const status=states.filter(k=>s.counts[k]>0).map(k=>s.counts[k]+' '+k).join(' · ');
 const cost=s.observed_usd==null?'Provider usage unavailable.':
  money(s.observed_usd)+' observed across ended attempts. '+(s.verified?money(s.observed_usd_per_finish)+' per verified finish. ':'');
 return cards(s,'Verified')+
  '<p>'+s.verified+' of '+s.ended+' ended attempts verified · '+s.timed+' timed · '+s.retries+' retries · verified mean '+esc(time(s.verified_mean_s))+'</p>'+
  '<p>'+esc(status||'No observations in this period.')+'</p>'+
  '<p>'+esc(cost)+' '+s.unknown_costs+' attempts lack cost data.</p>';
}
function trends(rows,label,details){
 const peak=Math.max(1,...rows.map(row=>row.mean_s||0));
 const bar=(value,max,description)=>'<div>'+esc(description)+(value==null?'':'<progress aria-hidden="true" max="'+max+'" value="'+value+'"></progress>')+'</div>';
 const date=week=>new Date(week+'T00:00:00Z').toLocaleDateString('en-US',{month:'short',day:'numeric',timeZone:'UTC'});
 return '<div class="rt-trends"><div><b>Week of</b><b>'+label+'</b><b>Average</b></div>'+
  rows.map(row=>'<div><time datetime="'+esc(row.week)+'">'+esc(date(row.week))+'</time>'+
   bar(row.completion_pct,100,percent(row.completion_pct))+bar(row.mean_s,peak,time(row.mean_s))+'</div>').join('')+
  '</div><details><summary>Weekly details</summary>'+details+'</details>';
}
function weekly(bundle){
 return trends(bundle.weekly,'Verified',table(['Week of','Verified','Mean','Verified mean','Min','Max','Median','P95','Unknown cost'],bundle.weekly.map(s=>
    [s.week,ratio(s),time(s.mean_s),time(s.verified_mean_s),time(s.min_s),time(s.max_s),time(s.p50_s),time(s.p95_s),s.unknown_costs])));
}
function comparison(files,lane){
 if(!files.length)return '';
 return '<h3>Shared weekly summaries</h3><p>Each file stands alone. Names come from the selected files. Check the reporting period and sender before comparing.</p>'+
  table(['File','Through','Verified','Mean','Min','Max','P95','USD / finish','Unknown cost'],files.map(f=>{
   const s=f.data[lane].summary;
   return [f.name,f.data.through,ratio(s),time(s.mean_s),time(s.min_s),time(s.max_s),time(s.p95_s),money(s.observed_usd_per_finish),s.unknown_costs];
  }))+files.map(f=>'<details><summary>'+esc(f.name)+' · Weekly trend</summary>'+summary(f.data[lane])+weekly(f.data[lane])+'</details>').join('');
}
// The private view owns identity selection and report validation. Never
// look up a teammate from visible text or fall back to this device's measurements.
function reported(selectedUser){
 const {work_email,reports}=selectedUser||{};
 if(typeof work_email!=='string'||!work_email||!Array.isArray(reports)||!reports.length)return null;
 const latest=new Map(),valid=['completed','partial','failed','blocked','cancelled','expired','active'];
 for(const r of reports){
  if(r?.work_email!==work_email||r.kind!=='workbench_named_adoption'||r.identity_basis!=='user_confirmed_work_email'
     ||![1,2].includes(r.schema_version)||!r.installation||r.installation!==r.usage?.installation
     ||!day(r.usage.week)||!Number.isFinite(Date.parse(r.observed_at))||r.observed_at!==r.usage.observed_at
     ||!exact(r.runs,valid)||!Object.values(r.runs).every(count))return null;
  const key=r.usage.week+'|'+r.installation, prior=latest.get(key);
  if(prior&&prior.observed_at===r.observed_at&&prior.report_id!==r.report_id)return null;
  if(!prior||Date.parse(r.observed_at)>Date.parse(prior.observed_at))latest.set(key,r);
 }
 const selected=Array.from(latest.values());
 const weeks=[...new Set(selected.map(r=>r.usage.week))].sort().slice(-6);
 const rows=selected.filter(r=>weeks.includes(r.usage.week));
 const stats=items=>{
  const times=[];
  let completed=0,ended=0,active=0;
  for(const r of items){
   completed+=r.runs.completed;active+=r.runs.active;
   ended+=Object.values(r.runs).reduce((a,b)=>a+b,0)-r.runs.active;
   if(r.schema_version!==2)continue;
   const runs=r.detail?.runs,remaining={...r.runs};
   if(!Array.isArray(runs)||runs.length>28)return null;
   for(const row of runs){
    if(!exact(row,['start_at','finished_at','state'])||!valid.includes(row.state)||--remaining[row.state]<0)return null;
    const start=Date.parse(row.start_at),end=Date.parse(row.finished_at),at=Date.parse(r.observed_at);
    if(!Number.isFinite(start)||start>at)return null;
    if(row.finished_at===null)continue;
    if(!Number.isFinite(end)||end<start||end>at||row.state==='active')return null;
    if(row.state!=='expired')times.push((end-start)/1000);
   }
  }
  times.sort((a,b)=>a-b);
  const n=times.length;
  return {ended,completed,active,completion_pct:ended?100*completed/ended:null,timed:n,
   mean_s:n?times.reduce((a,b)=>a+b,0)/n:null,min_s:times[0]??null,max_s:times[n-1]??null,
   p50_s:n?(times[Math.floor((n-1)/2)]+times[Math.floor(n/2)])/2:null,p95_s:n?times[Math.ceil(.95*n)-1]:null};
 };
 const summary=stats(rows);
 return summary&&{summary,weekly:weeks.map(week=>({week,...stats(rows.filter(r=>r.usage.week===week))}))};
}
function reportedHTML(data){
 const result=reported(data);
 if(!result)return '<p>Review measurements unavailable for this user.</p>';
 const s=result.summary;
 const outcome=row=>percent(row.completion_pct)+' ('+row.completed+'/'+row.ended+')';
 return '<h3>Daily review timing</h3>'+cards(s,'Completed')+
  '<p>'+s.completed+' of '+s.ended+' ended attempts reported complete · '+s.active+' active · '+s.timed+' timed.</p>'+
  trends(result.weekly,'Completed',table(['Week of','Completed','Timed','Mean','Min','Max','Median','P95'],result.weekly.map(row=>[
   row.week,outcome(row),row.timed,time(row.mean_s),time(row.min_s),time(row.max_s),time(row.p50_s),time(row.p95_s)])))+
  '<p>Up to six reported weeks. Completion uses reported outcomes. '+(s.timed?'':'No durations were reported. ')+'Timing needs an actual start and finish.</p>'+
  '<details><summary>What counts</summary><p>Detailed reporting covers up to 28 daily attempts per installation per week after opt-in. The 95th percentile shows how long 95% of timed attempts took or less. Average time bars scale to the longest weekly average shown.</p></details>';
}
function mountUser(host,selected){
 let panel=host.querySelector(':scope > [data-rt-selected]');
 if(!panel){panel=host.ownerDocument.createElement('section');panel.className='rt-panel';panel.setAttribute('data-rt-selected','');host.append(panel);}
 panel.innerHTML=reportedHTML(selected);
}
const api={time,validate,snapshot,weekly,summary,comparison,mountLocal,mountUser,reported,reportedHTML};
if(typeof module!=='undefined'&&module.exports)module.exports=api;
if(!doc)return;
root.WorkbenchRunMetrics=api;
function mountLocal(parent){
 if(!parent||doc.body.hasAttribute('data-manager-preview')||parent.querySelector('[data-rt-local]'))return;
 const panel=doc.createElement('section');
 panel.className='rt-panel';panel.setAttribute('data-rt-local','');
 panel.innerHTML='<h3>Review timing &amp; completion</h3>'+
  '<div class="rt-body"><div class="rt-row"><label>Review type <select id="rt-lane"><option value="daily">Daily</option><option value="hourly">Hourly</option></select></label>'+
  '<button type="button" id="rt-refresh">Refresh</button></div>'+
  '<div id="rt-status" role="status"></div><div id="rt-timer" role="timer"></div><div id="rt-observed"></div>'+
  '<details id="rt-shared"><summary>Compare shared summaries</summary><p>Open weekly summaries from teammates who chose to share them. Files stay in this window. Collapse this section to clear the comparison.</p>'+
  '<label>Choose files <input id="rt-files" type="file" accept="application/json,.json" multiple></label><p id="rt-file-state" role="status"></p><div id="rt-compare"></div></details>'+
  '<details><summary>Download my weekly summary</summary><p>Includes six weeks of counts, durations, completion rates and observed provider totals. Excludes names, IDs, exact start times, messages and work content. Small samples may still identify individuals. Share the file only if you choose to.</p>'+
  '<button type="button" id="rt-save" disabled>Download summary</button></details>'+
  '<details><summary>How to read these numbers</summary><p>Verified daily finishes require a sealed daily receipt, verified stages and no contradictory state. Hourly includes verified communication reviews and checked quiet slots. Short Slack polls, independent CRM inventory and assignment prep stay separate.</p>'+
  '<p>Each retry counts once. Mean, range and percentiles use ended attempts with actual start and finish times, including partial work. Active and skipped windows stay out of the denominator. The 95th percentile is the time within which 95% finished. With fewer than 20 observations it often equals the longest run.</p>'+
  '<p>Provider USD reflects observed intervals, including failed attempts. Missing observations can understate costs. No billing inference. Schedule gaps compare against current verified settings and do not establish a failure.</p></details></div>';
 parent.append(panel);
 const get=id=>panel.querySelector('#rt-'+id);
 const lane=()=>get('lane').value;
 let data=null,files=[],revision=0,fileRevision=0,tick,anchor;
 function render(){
  root.clearInterval(tick);get('timer').replaceChildren();
  get('compare').innerHTML=comparison(files,lane());
  const bundle=data?.lanes?.[lane()];
  if(!bundle){get('observed').replaceChildren();return;}
  const current=bundle.runs.find(r=>r.state==='active');
  if(current){
   function advance(){
    if(!panel.isConnected||panel.closest('[hidden]')){root.clearInterval(tick);return;}
    const elapsed=current.seconds+(Date.now()-anchor)/1000;
    get('timer').textContent='Active at last refresh · '+time(elapsed)+' since start. Refresh to verify the current outcome.';
    if(elapsed>=3600){
     root.clearInterval(tick);
     get('timer').textContent='The one-hour limit has passed. Refresh to verify the outcome.';
    }
   }
   tick=root.setInterval(advance,1000);advance();
  }
  const sched=bundle.schedule;
  get('observed').innerHTML='<p>Six weeks including this week through '+esc(data.through)+' · '+esc(data.zone)+'</p>'+
   summary(bundle)+(sched?'<p>'+sched.without_start+' of '+sched.scheduled+' eligible windows have no observed start.</p>':'<p>Schedule comparison unavailable.</p>')+
   '<h3>Weekly trend</h3>'+weekly(bundle)+
   '<details><summary>Individual attempts ('+bundle.runs.length+')</summary>'+
   table(['Local start','Status','Elapsed','Provider USD'],bundle.runs.map(r=>[
     r.start.slice(0,19).replace('T',' '),r.state+(r.retry?' · retry':r.manual?' · manual':''),time(r.seconds),money(r.usd)]))+'</details>';
 }
 async function refresh(){
  get('status').textContent='Reading local receipts…';get('save').disabled=true;
  const token=++revision;
  try{
   const query=new URLSearchParams(root.location.search),mode=query.get('mode');
   const response=await root.fetch('/api/run-metrics'+(mode?'?mode='+encodeURIComponent(mode):''),{cache:'no-store'});
   if(!response.ok)throw Error();
   const result=await response.json();
   if(token!==revision)return;
   data=result.lanes?result:null;anchor=Date.now();
   get('status').textContent=data?data.warnings.join(' '):'Personal review history is unavailable in this view.';
   get('save').disabled=!data||!!data.warnings.length;
   render();
  }catch(_){
   if(token!==revision)return;
   data=null;render();get('status').textContent='Unable to read local timing. Try Refresh.';
  }
 }
 get('refresh').addEventListener('click',refresh);
 get('lane').addEventListener('change',render);
 get('shared').addEventListener('toggle',()=>{
  if(get('shared').open)return;
  fileRevision++;files=[];get('files').value='';get('file-state').textContent='';get('compare').replaceChildren();
 });
 get('files').addEventListener('change',async()=>{
  const token=++fileRevision;
  files=[];get('compare').replaceChildren();
  try{
   const selection=Array.from(get('files').files);
   if(selection.length>50)throw Error();
   const imported=[];
   for(const file of selection){
    if(file.size>65536)throw Error();
    const value=JSON.parse(await file.text());
    if(!validate(value))throw Error();
    const name=selection.filter(f=>f.name===file.name).length>1?file.name+' · file '+(imported.length+1):file.name;
    imported.push({name,data:value});
   }
   if(token!==fileRevision)return;
   files=imported;get('file-state').textContent=files.length+' local files loaded.';
   get('compare').innerHTML=comparison(files,lane());
  }catch(_){if(token===fileRevision)get('file-state').textContent='Open up to 50 valid timing summaries. No comparison loaded.';}
 });
 get('save').addEventListener('click',()=>{
  try{
   const file=snapshot(data),url=URL.createObjectURL(new Blob([JSON.stringify(file,null,2)],{type:'application/json'}));
   const a=doc.createElement('a');a.href=url;a.download='review-timing-'+file.through+'.json';a.click();
   root.setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch(_){get('status').textContent='Verify the receipt data and refresh before downloading.';}
 });
 refresh();
}
})(typeof globalThis!=='undefined'?globalThis:this);
