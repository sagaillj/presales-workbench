/* Delegation controls for the personal workspace. */
globalThis.WorkbenchDelegation=(()=>{
 const active=row=>['queued','running'].includes(row.status)&&!row.return_pending;
 let current, refresh, notify, route, dialog, timer, batchPoll, polling=false;
 const html=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
 const draftFor=card=>{
  const panel=card.querySelector('.first-touch-body > .reply-carousel [role="tabpanel"]:not([hidden])');
  return panel?.querySelector('[data-reply-editor]')||panel?.querySelector('[data-reply-plain]');
 };
 const draftText=card=>{const draft=draftFor(card);return draft?.value??draft?.textContent??'';};
 const directDraft=(task,card)=>task?.external_view==='first-touchpoints'&&card.querySelector('.first-touch-body > .reply-carousel [data-reply-slack]')&&!!draftText(card).trim();
 const actionDescription=(task,card)=>directDraft(task,card)
  ?'Send the Slack draft shown here to '+(task.recipient_name||task.intake?.rep||task.intake?.ae||'the assigned rep')+'.'
  :task.demo_build?'Build and verify the demo with your agenda and approved DDG access.'
  :'Start this action as soon as Codex is free. Draft-only requests stay drafts. '+(task.short_action||task.label||task.title||'');

 async function change(body){
  const response=await fetch(route('/api/do-for-me'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const packet=await response.json();
  if(!response.ok)throw Error(packet.error||'Could not update the batch.');
  if(body.action==='queue')document.dispatchEvent(new Event('workbench-dfy-activity'));
  try{await refresh();}
  catch{notify('Request saved. Refresh Workbench to see its status.');return;}
  if(body.action==='cancel'){notify('Returned to work');return;}
  notify(WorkbenchSchedule.requestMessage(current?.delegation_queue,body.task_id,body.build_revision?'Demo build':'Task'));
 }
 function countdown(){
  const value=dialog.querySelector('time'),queue=current?.delegation_queue,dispatch=queue?.dispatch;
  const run=dialog.querySelector('[data-run-now]');
  run.hidden=!queue?.items?.some(row=>row.status==='queued');
  const busy=WorkbenchSchedule.batchBusy(queue);
  run.disabled=!dispatch?.ready||busy||run.dataset.pending==='true';
  run.title=dispatch?.ready?'Start the queued DFY batch now':'Connect the verified local runner to start now.';
  dialog.querySelector('[data-batch-status]').textContent=dispatch?.ready?'New requests run as soon as the runner is free. Run now includes earlier pending tasks.':'Automatic launch is unavailable. Only a configured scheduled check can pick up these tasks.';
  if(dispatch?.review_required){value.textContent='Check the previous outcome in Activity before retrying.';return;}
  if(busy){value.textContent=dispatch?.starting_ids?.length?'Starting Codex':'Task in progress';return;}
  if(!dispatch?.ready){value.textContent='';return;}
  if(dispatch?.failed){value.textContent='DFY launch needs attention.';return;}
  if(!dispatch?.next_at){value.textContent='';return;}
  const seconds=Math.max(0,Math.ceil((Date.parse(dispatch.next_at)-Date.now())/1000));
  value.textContent=seconds?'Batch window ends in '+Math.floor(seconds/60)+'m '+(seconds%60)+'s':'Ready to start';
 }
 function batchContents(){
  const items=(current?.delegation_queue?.items||[]).filter(active).slice().reverse();
  dialog.querySelector('ul').innerHTML=items.map(row=>'<li><strong>'+html(row.title)+'</strong><span>'+html(WorkbenchSchedule.jobLabel(current.delegation_queue,row))+'</span>'+
   (row.status==='queued'?'<button type="button" class="quiet-button" data-return="'+html(row.task_id)+'">Return to work</button>':'')+'</li>').join('');
  if(dialog.open&&!items.length)dialog.close();
  if(items.length)countdown();
  return items;
 }
 async function refreshOpenBatch(){
  if(polling||!dialog.open||!current)return;
  polling=true;
  const snapshot=current;
  try{
   const response=await fetch(route('/api/do-for-me'),{cache:'no-store'});
   if(response.ok){
    const next=await response.json();
    if(snapshot===current&&dialog.open){current.delegation_queue=next;batchContents();}
   }
  }catch(_){}
  finally{polling=false;}
 }
 function createDialog(){
  dialog=document.createElement('dialog');dialog.className='delegate-batch';dialog.setAttribute('aria-labelledby','delegated-heading');
  dialog.innerHTML='<div><h2 id="delegated-heading">Do for me batch</h2><button type="button" class="quiet-button" data-run-now>Run now</button> <button type="button" class="quiet-button" data-close>Close</button></div><p data-batch-status></p><time></time><ul></ul>';
  document.body.append(dialog);
  dialog.addEventListener('click',async event=>{
   const button=event.target.closest('button');
   if(button?.hasAttribute('data-close')){dialog.close();return;}
   if(button?.hasAttribute('data-run-now')){
    if(button.disabled||WorkbenchSchedule.batchBusy(current?.delegation_queue))return;
    button.dataset.pending='true';button.disabled=true;
    try{
     if(!current?.delegation_queue?.dispatch?.ready)throw Error('Connect the verified local runner to start now.');
     const response=await fetch(route('/api/do-for-me'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'run_now'})});
     const packet=await response.json();
     if(packet.status==='busy'){await refreshOpenBatch();notify('Another task is still running.');return;}
     if(!response.ok||packet.status!=='requested')throw Error(packet.error||'No queued batch could start.');
     notify('DFY start requested');
     await refresh();
    }catch(error){notify(error.message||'Could not start the DFY batch.');}
    finally{delete button.dataset.pending;countdown();}
    return;
   }

   if(event.target===dialog){
    const box=dialog.getBoundingClientRect();
    if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)dialog.close();
   }
   if(!button?.dataset.return)return;
   button.disabled=true;
   try{await change({action:'cancel',task_id:button.dataset.return});}
   catch(error){notify(error.message);button.disabled=false;}
  });
  dialog.addEventListener('close',()=>{clearInterval(timer);clearInterval(batchPoll);});
 }
 function addControl(card,task){
  const existing=card.querySelector(task.demo_build?'[data-build-demo]':'[data-task-handoff]');
  if(task.demo_build&&!existing)return;
  const done=card.querySelector('[data-done]');
  if(!existing&&!done)return;
  const button=existing||document.createElement('button');
  if(!existing){button.type='button';button.className='quiet-button';done.before(button);}
  button.classList.add('delegate-card-button');
  button.textContent=task.demo_build?'Build this for me':directDraft(task,card)?'Send Slack draft':'Do this for me';
  button.disabled=!!task.demo_build&&!current.delegation_queue.dispatch?.ready;
  button.title=button.disabled?'Connect the verified local runner to build this demo.':actionDescription(task,card);
  button.setAttribute('aria-description',button.title);
  button.dataset.delegateId=card.dataset.taskCard;
  const info=card.querySelector('.demo-build-tooltip');
  if(info&&button.disabled)info.textContent=button.title;
  const context=document.createElement('button');
  context.className='quiet-button delegate-more';context.type='button';
  context.innerHTML='<svg viewBox="0 0 12 12" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="m2.5 4.25 3.5 3.5 3.5-3.5"/></svg>';
  context.title='Add context to '+button.textContent;context.setAttribute('aria-label',context.title);
  context.setAttribute('aria-haspopup','dialog');
  context.dataset.delegateContext=button.dataset.delegateId;context.disabled=button.disabled;
  const group=document.createElement('span');
  group.className='card-delegate-group';
  button.before(group);group.append(button,context);
  const issue=task.delegation_issue;
  if(issue){
   const alert=document.createElement('aside');alert.className='delegation-return';
   alert.textContent='Back on your list · '+issue.reason;card.append(alert);
   if(issue.return_pending||task.returned_snapshot){
    button.disabled=true;context.disabled=true;button.title=issue.reason;
   }
  }
 }
 function mount({data,load,toast,api}){
  if(!data?.delegation_queue)return;
  current=data;refresh=load;notify=toast;route=api;
  if(!dialog)createDialog();
  const items=batchContents();
  const cards=[...data.morning_plan.priorities,...data.morning_plan.internal];
  const tasks=new Map(cards.map(row=>[row.task_id||row.id,row]));
  for(const card of document.querySelectorAll('[data-task-card]')){
   const task=tasks.get(card.dataset.taskCard);
   if(task&&!task.waiting&&task.delegation_form?.action!=='calendar_invite'&&!card.querySelector('[data-delegate-id]'))addControl(card,task);
  }
  for(const panel of document.querySelectorAll('#external-panel,#internal-panel')){
   let button=panel.querySelector('[data-open-delegation]');
   if(!button){
    button=document.createElement('button');button.type='button';button.className='archive-link delegate-batch-link';
    button.dataset.openDelegation='';panel.append(button);
    button.addEventListener('click',()=>{if(batchContents().length){dialog.showModal();timer=setInterval(countdown,1000);batchPoll=setInterval(refreshOpenBatch,3000);}});
   }
   button.hidden=!items.length;button.textContent='Do for me batch · '+items.length;
  }
 }
 function openContext(body,label){
  const editor=document.createElement('dialog');
  editor.className='delegate-batch delegate-context-dialog';
  editor.setAttribute('aria-label',label);
  editor.innerHTML='<form><p>'+html(label)+'</p><label>Extra context <textarea rows="4" name="context" maxlength="1600"></textarea></label><p role="alert" hidden></p><button type="button" class="quiet-button" data-cancel>Cancel</button> <button type="submit" class="quiet-button">'+(body.build_revision?'Build this for me':body.slack_text?'Send Slack draft':'Do this for me')+'</button></form>';
  document.body.append(editor);
  editor.addEventListener('close',()=>editor.remove());
  editor.querySelector('[data-cancel]').addEventListener('click',()=>editor.close());
  editor.querySelector('form').addEventListener('submit',async event=>{
   event.preventDefault();
   const save=editor.querySelector('[type="submit"]'),error=editor.querySelector('[role="alert"]');
   if(save.disabled)return;
   save.disabled=true;error.hidden=true;
   try{await change({...body,context:editor.querySelector('textarea').value});editor.close();}
   catch(problem){error.textContent=problem.message;error.hidden=false;save.disabled=false;}
  });
  editor.showModal();
 }
 document.addEventListener('click',async event=>{
  const button=event.target.closest('[data-delegate-id],[data-delegate-context]');
  if(!button||button.disabled)return;
  event.preventDefault();event.stopImmediatePropagation();button.disabled=true;
  const card=button.closest('[data-task-card]'),id=button.dataset.delegateId||button.dataset.delegateContext;
  const task=[...current.morning_plan.priorities,...current.morning_plan.internal].find(r=>(r.task_id||r.id)===id);
  const body={action:'queue',task_id:id};
  if(!task){button.disabled=false;return;}
  if(directDraft(task,card))body.slack_text=WorkbenchReplies.slackMarkup(draftText(card));
  const agenda=card.querySelector('[data-demo-agenda]');
  if(task.demo_build){
   if(agenda?.dataset.demoAgenda!==id||!agenda.dataset.buildRevision){
    notify('Refresh the demo before building.');button.disabled=false;return;
   }
   body.build_revision=agenda.dataset.buildRevision;
   body.build_attempt=task.demo_build.build_attempt||'';
   body.agenda_revision=Number(agenda.dataset.agendaRevision);
   body.flow=agenda.value.split('\n').map(line=>line.trim()).filter(Boolean);
  }
  if(button.hasAttribute('data-delegate-context')){
   button.disabled=false;openContext(body,button.title);return;
  }
  try{await change(body);}
  catch(error){notify(error.message);button.disabled=false;}
 },true);
 return {mount};
})();
