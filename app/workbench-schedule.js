(function(root){
'use strict';
const zoom='<svg viewBox="0 0 20 20" width="17" height="17" aria-hidden="true"><rect width="20" height="20" rx="5" fill="#0b5cff"/><path fill="#fff" d="M4 6h7a2 2 0 0 1 2 2v6H6a2 2 0 0 1-2-2zm10 2 3-2v8l-3-2z"/></svg>';

function safeLink(value,type){
 if(typeof value!=='string'||!value)return null;
 try{
  const url=new URL(value,root.location.origin);
  if(type==='profile')return value.startsWith('/')&&url.origin===root.location.origin&&
    ((url.pathname==='/'&&url.hash==='#profile')||(url.pathname==='/manager'&&url.searchParams.get('person')&&url.searchParams.get('section')==='shared'))?value:null;
  if(url.protocol!=='https:'||url.username||url.password)return null;
  if(type==='zoom'&&(/(^|\.)zoom\.us$/.test(url.hostname))&&/^\/(?:j\/\d+|my\/[\w.%-]+|wc\/join\/\d+)(?:\/|$)/.test(url.pathname))return url.href;
  if(type==='deal'&&url.hostname==='app.hubspot.com'&&/^\/contacts\/\d+\/record\/0-3\/\d+\/?$/.test(url.pathname))return url.href;
 }catch{}
 return null;
}
function actions(event){
 const list=root.document.createElement('div');list.className='schedule-actions';
 for(const [type,value,label] of [['zoom',event.conference_url,'Join Zoom meeting'],['deal',event.deal_url,'Open deal'],['profile',event.profile_url,'Open 1:1 notes']]){
  const href=safeLink(value,type);if(!href)continue;
  const link=root.document.createElement('a');link.href=href;link.title=label;link.setAttribute('aria-label',label);
  if(type!=='profile'){link.target='_blank';link.rel='noopener noreferrer';}
  if(type==='zoom'){link.innerHTML=zoom;link.className='schedule-zoom';}
  else link.textContent=type==='deal'?'Deal ↗':'1:1 notes ↗';
  list.append(link);
 }
 return list.childElementCount?list.outerHTML:'';
}
function displayDate(now,timezone){
 const parts=new Intl.DateTimeFormat('en-US',{month:'long',day:'numeric',timeZone:timezone}).formatToParts(now);
 const day=Number(parts.find(part=>part.type==='day').value);
 const ending=day%100>=11&&day%100<=13?'th':({1:'st',2:'nd',3:'rd'}[day%10]||'th');
 return parts.map(part=>part.type==='day'?part.value+ending:part.value).join('');
}
function batchBusy(queue){
 return Boolean(queue?.dispatch?.running||queue?.dispatch?.review_required||
                queue?.items?.some(row=>row.status==='running'));
}
function jobLabel(queue,row){
 if(row.review_required)return 'Check previous outcome';
 if(row.status!=='queued')return {running:'In progress',complete:'Completed',blocked:'Back on your list'}[row.status];
 const dispatch=queue?.dispatch;
 if(dispatch?.review_required)return 'Waiting for a previous outcome check';
 if(dispatch?.starting_ids?.includes(row.task_id))return 'Starting Codex';
 if(dispatch?.failed_ids?.includes(row.task_id))return 'Launch needs attention';
 if(batchBusy(queue))return 'Waiting for another task';
 if(!dispatch?.ready)return 'Queued · automatic launch unavailable';
 if(dispatch.failed&&!dispatch.failed_ids?.length)return 'Launch needs attention';
 return 'Queued';
}
function requestMessage(queue,id,name='Task'){
 const row=queue?.items?.find(entry=>entry.task_id===id)||queue?.activity?.find(entry=>entry.task_id===id);
 if(row?.return_pending||row?.status==='blocked')return row.reason||name+' needs attention.';
 const action=queue?.activity?.find(entry=>entry.task_id===id)?.action_label||name;
 return action+' · '+(jobLabel(queue,row||{task_id:id,status:'queued'})||'Saved');
}
function jobRows(queue){
 const doc=root.document;
 const list=doc.createElement('section');list.className='workbench-job-activity';list.setAttribute('aria-label','Done for you activity');
 for(const row of queue?.activity||[]){
  const label=jobLabel(queue,row);if(!label)continue;
  const item=doc.createElement('div');item.className='feed-item workbench-job';item.dataset.jobStatus=row.status;
  const icon=doc.createElement('span');icon.className='feed-icon';icon.setAttribute('aria-hidden','true');
  icon.textContent=row.status==='complete'?'✓':row.status==='blocked'?'!':'◷';
  const content=doc.createElement('div');content.className='feed-copy';
  const title=doc.createElement('strong');title.textContent=row.title;
  const detail=doc.createElement('small');detail.textContent=(row.action_label||'Do for me')+' · '+label+(row.reason?' · '+row.reason:'');
  content.append(title,detail);item.append(icon,content);list.append(item);
 }
 return list.childElementCount?list.outerHTML:'';
}
function trackJobs({getQueue,setQueue,redraw,refresh}){
 const query=new URLSearchParams(root.location.search);
 const endpoint='/api/do-for-me'+(query.get('mode')==='personal'?'?mode=personal':'');
 let busy=false,timer;
 const doc=root.document;
 // The batch dialog has its own reader. A timeline repaint would also discard keyboard focus.
 const paused=()=>doc.hidden||doc.querySelector('dialog[open]:not(.wb-ask-sheet),#schedule-content:focus-within,#recent-feed:focus-within,#earlier-feed:focus-within');
 async function poll(){
  const prior=getQueue();
  if(busy||!prior?.activity?.some(job=>['queued','running'].includes(job.status))||paused())return;
  busy=true;
  try{
   const response=await root.fetch(endpoint,{cache:'no-store'});if(!response.ok)return;
   const next=await response.json();
   if(paused()||getQueue()!==prior||(JSON.stringify(prior.activity)===JSON.stringify(next.activity)&&
      JSON.stringify(prior.dispatch)===JSON.stringify(next.dispatch)))return;
   setQueue(next);redraw();
   if(next.activity.some(row=>['complete','blocked'].includes(row.status)&&prior.activity.some(old=>old.task_id===row.task_id&&old.status!==row.status)))refresh();
  }catch{}finally{busy=false;}
 }
 function resume(){
  root.clearInterval(timer);
  if(doc.hidden)return;
  void poll();
  timer=root.setInterval(poll,3500);
 }
 doc.addEventListener('visibilitychange',resume);
 doc.addEventListener('close',resume,true);
 root.addEventListener('focus',resume);
 resume();
}
root.WorkbenchSchedule={actions,displayDate,safeLink,jobRows,trackJobs,batchBusy,jobLabel,requestMessage};
})(globalThis);
