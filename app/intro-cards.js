/* Render only verified, private choices supplied by this installation. */
globalThis.WorkbenchIntroCards=(()=>{
 const esc=text=>String(text??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const choices=new Map();
 const mounted=new WeakMap();
 let dialog;

 function calendarDialog(){
  if(dialog)return dialog;
  dialog=document.createElement('dialog');
  dialog.className='intro-calendar-dialog';dialog.setAttribute('aria-labelledby','intro-calendar-title');
  dialog.innerHTML='<header><h3 id="intro-calendar-title"></h3><div><button type="button" class="quiet-button" data-zoom>Zoom in</button> <button type="button" class="quiet-button" data-close autofocus>Close</button></div></header><div class="intro-image-viewer"><div class="intro-image-columns"><span>You</span><span data-colleague></span></div><div class="intro-calendar-shot"><img alt=""><span class="intro-calendar-highlight" hidden></span></div></div>';
  dialog.querySelector('[data-close]').onclick=()=>dialog.close();
  dialog.querySelector('[data-zoom]').onclick=event=>{
   const viewer=dialog.querySelector('.intro-image-viewer');
   const zoom=viewer.toggleAttribute('data-zoomed');
   event.target.textContent=zoom?'Fit to window':'Zoom in';
   if(!zoom)viewer.scrollLeft=0;
  };
  dialog.addEventListener('click',event=>{if(event.target===dialog)dialog.close();});
  document.body.append(dialog);
  return dialog;
 }
 function showCalendar(option,title,schema,api){
  const modal=calendarDialog(),viewer=modal.querySelector('.intro-image-viewer');
  const img=modal.querySelector('img'),highlight=modal.querySelector('.intro-calendar-highlight');
  const frame=option.calendar_crop_frame;
  modal.querySelector('h3').textContent=title;
  modal.querySelector('[data-colleague]').textContent=schema.attendee;
  modal.querySelector('[data-zoom]').textContent='Zoom in';
  viewer.removeAttribute('data-zoomed');viewer.scrollLeft=0;
  const valid=frame&&['width','height','start_x','start_y','slot_height','divider'].every(k=>Number.isInteger(frame[k])&&frame[k]>0)
    &&frame.start_y+frame.slot_height<=frame.height&&frame.start_x<frame.divider&&frame.divider<frame.width;
  highlight.hidden=!valid;
  if(valid){
   viewer.style.setProperty('--intro-calendar-top',100*frame.start_y/frame.height+'%');
   viewer.style.setProperty('--intro-calendar-left',100*frame.start_x/frame.width+'%');
   viewer.style.setProperty('--intro-calendar-height',100*frame.slot_height/frame.height+'%');
   viewer.style.setProperty('--intro-calendar-divider',100*frame.divider/frame.width+'%');
  }else viewer.style.removeProperty('--intro-calendar-divider');
  img.alt='Calendars for you and '+schema.attendee+' around '+title;
  img.src=api(option.calendar_crop);
  modal.showModal();
 }
 function draftBox(schema,field,id){
  const initial=field.value,scope='workbench-intro:'+id+':'+schema.email;
  const profile=schema.outreach?.email===schema.email?schema.outreach.slack_profile:null;
  const href=profile?WorkbenchReplies.slackHandoffTarget({channel:'Slack',recipient_name:schema.attendee,
   delivery:{verified:true,recipient_name:schema.attendee,slack_team_id:profile.team_id,slack_user_id:profile.member_id}}):null;
  return `<section class="intro-message reply-carousel reply-box reply-minimal" aria-label="Slack draft for ${esc(schema.attendee)}"><div role="tabpanel"><textarea id="${esc(id)}-slack" class="reply-editor" aria-label="Edit Slack draft" name="slack" data-slack-link-editor aria-keyshortcuts="Meta+K Control+K" data-reply-editor="${esc(scope)}" data-reply-initial="${esc(initial)}" maxlength="${esc(field.max_length)}" rows="3" required>${esc(WorkbenchReplies.draftText(scope,initial))}</textarea></div><div class="reply-footer"><button type="button" class="quiet-button reply-copy-icon" data-reply-copy title="Copy message" aria-label="Copy message">${WorkbenchReplies.copyIcon}<span class="reply-copy-label">Copy</span></button><button type="button" class="quiet-button reply-slack" data-reply-slack="${esc(href||'')}" ${href?'':'disabled'} title="${href?'Open Slack with this draft for review':'Slack destination needs verification'}"><img src="/branding/slack-icon.svg" width="15" height="15" alt="">Send via Slack</button></div></section>`;
 }
 function mount({data,load,api},target){
  const tasks=new Map(data.morning_plan.internal.filter(row=>row.delegation_form?.action==='calendar_invite').map(row=>[row.task_id||row.id,row]));
  for(const card of target?[target]:document.querySelectorAll('#internal-work [data-task-card]')){
   const task=tasks.get(card.dataset.taskCard),brief=card.querySelector('.intro-brief');
   if(!task||!brief||brief.childElementCount)continue;
   const schema=task.delegation_form,id=task.task_id||task.id;
   mounted.set(card,{data,load,api,task});
   const form=document.createElement('form');
   form.className='intro-picker';form.id='intro-form-'+id;
   const source=document.createElement('details');
   source.className='more-context';source.id='intro-source-'+id;
   const sourceLink=/^https:\/\//i.test(task.source_url||'')?`<a href="${esc(task.source_url)}" target="_blank" rel="noopener">Open source ↗</a>`:'';
   source.innerHTML=`<summary>More context</summary><p><strong>${esc(task.source_meeting_label||'Source conversation')}</strong></p>${task.source_excerpt?`<blockquote>${esc(task.source_excerpt)}</blockquote>`:''}${sourceLink}`;
   brief.append(form,source);
   if(task.delegation_issue?.reason){
    const notice=document.createElement('p');notice.className='delegation-return';notice.textContent='Back on your list · '+task.delegation_issue.reason;form.before(notice);
   }
   const slack=schema.fields.find(field=>field.key==='slack');
   if(schema.blocker){
    if(slack)form.insertAdjacentHTML('beforeend',draftBox(schema,slack,id));
    const blocker=document.createElement('p');blocker.textContent=schema.blocker;form.append(blocker);
    continue;
   }
   const slots=schema.fields.find(field=>field.key==='slot');
   form.innerHTML=`${slack?draftBox(schema,slack,id):''}<fieldset><legend>Choose a time you’re both available · ${esc(schema.timezone.replaceAll('_',' '))}</legend></fieldset><label class="intro-extra" hidden>Extra context<textarea name="context" rows="3" maxlength="1600"></textarea></label><p class="intro-error" role="alert" hidden></p>`;
   const scope=id+':'+schema.revision;
   const date=new Intl.DateTimeFormat('en-US',{timeZone:schema.timezone,weekday:'long',month:'long',day:'numeric'});
   const time=new Intl.DateTimeFormat('en-US',{timeZone:schema.timezone,hour:'numeric',minute:'2-digit'});
   for(const option of slots.options){
    const title=date.format(new Date(option.start))+' · '+time.format(new Date(option.start))+'–'+time.format(new Date(option.end));
    const row=document.createElement('div');row.className='intro-time-option';
    row.innerHTML=`<label><input type="radio" name="slot" value="${esc(option.value)}" required> <strong>${esc(title)}</strong></label>`;
    const input=row.querySelector('input');input.checked=choices.get(scope)===option.value;
    input.onchange=()=>choices.set(scope,option.value);
    if(/^\/intro-calendar-crop\/[a-z0-9-]+\.jpg$/.test(option.calendar_crop||'')){
     const preview=document.createElement('button');preview.type='button';preview.className='quiet-button intro-calendar-icon';
     preview.title='Calendar view';preview.setAttribute('aria-label','Preview calendar for '+title);preview.setAttribute('aria-haspopup','dialog');
     preview.innerHTML='<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" aria-hidden="true"><rect x="2" y="3.5" width="12" height="10.5" rx="2"/><path d="M5 2v3M11 2v3M2 7h12"/></svg>';
     preview.onclick=()=>showCalendar(option,title,schema,api);
     row.append(preview);
    }
    form.querySelector('fieldset').append(row);
   }
   const controls=document.createElement('span');controls.className='intro-delegate-controls';
   controls.innerHTML='<button type="submit" class="quiet-button">Do this for me</button><button type="button" class="quiet-button" title="Add context to Do this for me" aria-label="Add context to Do this for me" aria-expanded="false">⌄</button>';
   const [submit,extra]=controls.children;
   submit.setAttribute('form',form.id);
   submit.textContent=slack?'Send Slack and book':'Book meeting';
   submit.title=slack?'Send your Slack draft, then book the selected 30-minute time.':'Book the selected 30-minute time.';
   submit.disabled=task.delegation_issue?.return_pending===true||task.returned_snapshot===true;
   extra.onclick=()=>{
    const area=form.querySelector('.intro-extra');area.hidden=!area.hidden;extra.setAttribute('aria-expanded',String(!area.hidden));
    if(!area.hidden)area.querySelector('textarea').focus();
   };
   card.querySelector('.task-row-controls')?.prepend(controls);
   form.addEventListener('submit',async event=>{
    event.preventDefault();if(submit.disabled)return;
    submit.disabled=true;
    const error=form.querySelector('[role=alert]');error.hidden=true;
    try{
     const values=new FormData(form);
     const inputs=Object.fromEntries(schema.fields.map(field=>[field.key,field.key==='slack'?WorkbenchReplies.slackMarkup(values.get(field.key)||''):values.get(field.key)]));
     const response=await fetch(api('/api/do-for-me'),{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({action:'queue',task_id:id,input_revision:schema.revision,context:values.get('context')||'',inputs})});
     if(!response.ok)throw Error((await response.json()).error||'Could not queue this introduction.');
     document.dispatchEvent(new Event('workbench-dfy-activity'));
     await load();
    }catch(problem){error.textContent=problem.message;error.hidden=false;}
    finally{submit.disabled=false;}
   });
  }
 }
 document.addEventListener('workbench-introduction-refreshed',event=>{
  const card=event.target,context=mounted.get(card);
  if(!context)return;
  const task=context.task,old=task.delegation_form,next=JSON.parse(event.detail);
  const id=task.task_id||task.id,form=card.querySelector('.intro-picker');
  if(!form)return;
  const sourceId='intro-source-'+id;
  const existingSource=card.querySelector('#'+CSS.escape(sourceId));
  const sourceOutsideForm=existingSource&&!form.parentElement.contains(existingSource);
  const current=new FormData(form),selected=current.get('slot');
  choices.delete(id+':'+old.revision);
  if(selected&&next.fields.find(field=>field.key==='slot')?.options.some(option=>option.value===selected))choices.set(id+':'+next.revision,selected);
  const drafts=[...form.querySelectorAll('textarea')].filter(field=>field.value!==field.defaultValue);
  const contextOpen=!!form.querySelector('.intro-extra:not([hidden])');
  task.delegation_form=next;
  card.querySelector('.intro-delegate-controls')?.remove();
  card.querySelector('.intro-brief').replaceChildren();
  mount(context,card);
  const newSource=card.querySelector('.intro-brief > details');
  if(sourceOutsideForm)newSource?.remove();
  else if(existingSource)newSource?.replaceWith(existingSource);
  const updated=card.querySelector('.intro-picker');
  for(const draft of drafts){
   const field=updated?.elements.namedItem(draft.name);if(field)field.value=draft.value;
  }
  if(contextOpen&&updated?.querySelector('.intro-extra')){
   updated.querySelector('.intro-extra').hidden=false;
   card.querySelector('.intro-delegate-controls button[aria-expanded]')?.setAttribute('aria-expanded','true');
  }
 });
 return {mount};
})();
