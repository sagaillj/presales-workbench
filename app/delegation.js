/* Delegation controls for the personal workspace. */
globalThis.WorkbenchDelegation=(()=>{
 const active=row=>['queued','running'].includes(row.status)&&!row.return_pending;
 let current, refresh, notify, route, dialog, timer;
 const html=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
 const draftFor=card=>{
  const panel=card.querySelector('.first-touch-body > .reply-carousel [role="tabpanel"]:not([hidden])');
  return panel?.querySelector('[data-reply-editor]')||panel?.querySelector('[data-reply-plain]');
 };
 const draftText=card=>{const draft=draftFor(card);return draft?.value??draft?.textContent??'';};
 const directDraft=(task,card)=>task?.external_view==='first-touchpoints'&&card.querySelector('.first-touch-body > .reply-carousel [data-reply-slack]')&&!!draftText(card).trim();
 const actionDescription=(task,card)=>directDraft(task,card)
  ?'Send the Slack draft shown here to '+(task.recipient_name||task.intake?.rep||task.intake?.ae||'the assigned rep')+'.'
  :task.demo_build?'Build the demo using your edited agenda, then verify what is ready.'
  :'Try to complete at the next check: '+(task.short_action||task.label||task.title||'this task');

 async function change(body){
  const response=await fetch(route('/api/do-for-me'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const packet=await response.json();
  if(!response.ok)throw Error(packet.error||'Could not update the batch.');
  await refresh();
  notify(body.action==='cancel'?'Returned to work':'Queued for the next check');
 }
 function countdown(){
  const value=dialog.querySelector('time'),next=current?.delegation_queue?.schedule?.next_at;
  if(!next){value.textContent='Two-hour check not configured. Ask Codex to enable it for this installation.';return;}
  const seconds=Math.max(0,Math.ceil((Date.parse(next)-Date.now())/1000));
  const slot=new Intl.DateTimeFormat(undefined,{weekday:'short',hour:'numeric',minute:'2-digit',
   timeZone:current.delegation_queue.schedule.timezone,timeZoneName:'short'}).format(new Date(next));
  const remaining=seconds>=60?Math.floor(seconds/3600)+'h '+Math.floor(seconds%3600/60)+'m':seconds+'s';
  value.textContent='Next check '+slot+' · '+remaining;
 }
 function batchContents(){
  const items=(current?.delegation_queue?.items||[]).filter(active).slice().reverse();
  dialog.querySelector('ul').innerHTML=items.map(row=>'<li><strong>'+html(row.title)+'</strong><span>'+html(row.status==='running'?'In progress':'Queued')+'</span>'+
   (row.status==='queued'?'<button type="button" class="quiet-button" data-return="'+html(row.task_id)+'">Return to work</button>':'')+'</li>').join('');
  if(dialog.open&&!items.length)dialog.close();
  if(items.length)countdown();
  return items;
 }
 function createDialog(){
  dialog=document.createElement('dialog');dialog.className='delegate-batch';dialog.setAttribute('aria-labelledby','delegated-heading');
  dialog.innerHTML='<div><h2 id="delegated-heading">Do for me batch</h2><button type="button" class="quiet-button" data-close>Close</button></div><p>Checks every two hours on weekdays, 9:30 AM to 5:30 PM local time. Verified completions clear as they finish.</p><time></time><ul></ul>';
  document.body.append(dialog);
  dialog.addEventListener('click',async event=>{
   const button=event.target.closest('button');
   if(button?.hasAttribute('data-close')){dialog.close();return;}
   if(event.target===dialog){
    const box=dialog.getBoundingClientRect();
    if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)dialog.close();
   }
   if(!button?.dataset.return)return;
   button.disabled=true;
   try{await change({action:'cancel',task_id:button.dataset.return});}
   catch(error){notify(error.message);button.disabled=false;}
  });
  dialog.addEventListener('close',()=>clearInterval(timer));
 }
 function addControl(card,task){
  const existing=card.querySelector('[data-copy-demo-prep],[data-task-handoff]');
  const done=card.querySelector('[data-done]');
  if(!existing&&!done)return;
  const button=existing||document.createElement('button');
  if(!existing){button.type='button';button.className='quiet-button';done.before(button);}
  button.classList.add('delegate-card-button');
  button.textContent='Do this for me';button.title=actionDescription(task,card);
  button.dataset.delegateId=card.dataset.taskCard;
  const info=card.querySelector('.demo-build-tooltip');
  if(info)info.textContent=button.title;
  const context=document.createElement('button');
  context.className='quiet-button delegate-more';context.type='button';context.textContent='⌄';
  context.title='Add context to Do this for me';context.setAttribute('aria-label',context.title);
  context.dataset.delegateContext=button.dataset.delegateId;
  button.after(context);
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
   if(task&&!task.waiting&&!card.querySelector('[data-delegate-id]'))addControl(card,task);
  }
  for(const panel of document.querySelectorAll('#external-panel,#internal-panel')){
   let button=panel.querySelector('[data-open-delegation]');
   if(!button){
    button=document.createElement('button');button.type='button';button.className='archive-link delegate-batch-link';
    button.dataset.openDelegation='';panel.append(button);
    button.addEventListener('click',()=>{if(batchContents().length){dialog.showModal();timer=setInterval(countdown,1000);}});
   }
   button.hidden=!items.length;button.textContent='Do for me batch · '+items.length;
  }
 }
 function openContext(body,label){
  const editor=document.createElement('dialog');
  editor.className='delegate-batch delegate-context-dialog';
  editor.setAttribute('aria-label',label);
  editor.innerHTML='<form><label>Extra context <textarea rows="4" name="context" maxlength="1600"></textarea></label><p role="alert" hidden></p><button type="button" class="quiet-button" data-cancel>Cancel</button> <button type="submit" class="quiet-button">Do this for me</button></form>';
  document.body.append(editor);
  editor.addEventListener('close',()=>editor.remove());
  editor.querySelector('[data-cancel]').addEventListener('click',()=>editor.close());
  editor.querySelector('form').addEventListener('submit',async event=>{
   event.preventDefault();
   const save=editor.querySelector('[type="submit"]'),error=editor.querySelector('[role="alert"]');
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
  if(directDraft(task,card))body.slack_text=draftText(card);
  const agenda=card.querySelector('[data-demo-agenda]');
  if(agenda)body.flow=agenda.value.split('\n').map(line=>line.trim()).filter(Boolean);
  if(button.hasAttribute('data-delegate-context')){
   button.disabled=false;openContext(body,button.title);return;
  }
  try{await change(body);}
  catch(error){notify(error.message);button.disabled=false;}
 },true);
 return {mount};
})();
