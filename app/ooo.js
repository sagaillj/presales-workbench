(function(root){
'use strict';

const API='/api/out-of-office';
const HUB='Going out of office';
const PALM=`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" aria-hidden="true"><path d="M4 21c3-1 6-1 9 0m-3-1c-.1-4 1.1-8 3.2-11.2m0 0c-2.5-3.6-6.6-4.2-9.1-2C7.3 7 9.4 8.3 10 10m3.2-1.2C12.6 5.3 14.6 3 17 3c-1.4 1.9-1.8 3.7-1.3 5.3m-2.5.5c2.7-1.8 6.1-1.2 7.9 1.6-2.7-1-4.9-.7-6.4.8M13.2 8.8c.8 1.8 1.1 3.8.4 5.6-.8-1.5-1.7-2.5-2.8-3.1"/></svg>`;
const ICONS={
 calendar:`<svg class="ooo-brand" viewBox="0 0 24 24" aria-hidden="true"><path fill="#4285f4" d="M4 2h16a2 2 0 0 1 2 2v14l-4 4H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z"/><path fill="#fff" d="M6 6h12v12H6z"/><path fill="#34a853" d="M18 6h4v12h-4z"/><path fill="#fbbc04" d="M6 18h12v4H6z"/><path fill="#ea4335" d="m18 22 4-4h-4z"/><text x="12" y="14.7" font-family="Arial,sans-serif" font-size="8" font-weight="700" text-anchor="middle" fill="#4285f4">31</text></svg>`,
 slack:'<img class="ooo-brand" src="/branding/slack-icon.svg" alt="">',
 gmail:'<img class="ooo-brand" src="/branding/gmail-icon.svg" alt="">'
};
const LABELS={primary:'Primary work calendar',shared:'Shared vacation calendar',slack:'Slack status',gmail:'Gmail vacation responder'};
const STATES={pending:'Pending',browser_queued:'Queued',browser_running:'Applying',scheduled:'Scheduled',saved:'Saved',active:'Active',ended:'Ended',skipped:'Not set',blocked:'Unavailable',failed:'Needs attention',needs_attention:'Needs attention',imported:'Verified',deleting:'Removing',removed:'Removed'};
const E=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const D=/^\d{4}-\d{2}-\d{2}$/;
const dateLabel=new Intl.DateTimeFormat('en-US',{dateStyle:'medium',timeZone:'UTC'});
const dateLong=new Intl.DateTimeFormat('en-US',{dateStyle:'long',timeZone:'UTC'});
const monthLabel=new Intl.DateTimeFormat('en-US',{month:'long',year:'numeric',timeZone:'UTC'});
const monthName=new Intl.DateTimeFormat('en-US',{month:'long',timeZone:'UTC'});
const shortDay=new Intl.DateTimeFormat('en-US',{month:'short',day:'numeric',timeZone:'UTC'});
const weekday=['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'];
const destinations=[['calendar','Calendar'],['slack','Slack'],['gmail','Gmail']];
const timeLabel=new Intl.DateTimeFormat('en-US',{hour:'numeric',minute:'2-digit',timeZone:'UTC'});
function label(value,format=dateLabel){
 const date=new Date((value||'')+'T12:00:00Z');
 return D.test(value||'')&&Number.isFinite(date.getTime())?format.format(date):'';
}
const displayName=(value,fallback='')=>(typeof value==='string'?value:value?.name)||fallback;
const clockLabel=value=>/^\d{2}:\d{2}$/.test(value||'')?timeLabel.format(new Date('2000-01-01T'+value+':00Z')):'';
const dateKey=date=>date.toISOString().slice(0,10);
const dateOf=value=>new Date(value+'T12:00:00Z');

function shiftDay(value,delta){
 const date=dateOf(value);
 date.setUTCDate(date.getUTCDate()+delta);
 return dateKey(date);
}
function shiftMonth(value,delta){
 const date=dateOf(value+'-01');
 date.setUTCMonth(date.getUTCMonth()+delta);
 return dateKey(date).slice(0,7);
}
function rangePart(day,first,last){
 if(day===first)return first===last?'only':'first';
 if(day===last)return 'last';
 return day>first&&day<last?'between':'';
}
function slackDraft(title,last,contact){
 const window=last?' through '+label(last,shortDay):'';
 const full=contact?' For urgent help, reach out to '+contact+'.':'';
 const short=contact?' Urgent help: '+contact+'.':'';
 if((title+window+'.'+full).length<=100)return title+window+'.'+full;
 if((title+window+'.'+short).length<=100)return title+window+'.'+short;
 const backup=short.length<=50?short:'';
 const limit=99-window.length-backup.length;
 const heading=title.length>limit?title.slice(0,limit-1).trimEnd()+'…':title;
 return heading+window+'.'+backup;
}

function gmailDates(start,end,allDay,endTime){
 if(!D.test(start||'')||!D.test(end||'')||end<start)return null;
 let last=end;
 if(!allDay&&endTime==='00:00'){
   const previous=new Date(end+'T12:00:00Z');
   previous.setUTCDate(previous.getUTCDate()-1);
   last=previous.toISOString().slice(0,10);
 }
 return last<start?null:{first_day:start,last_day:last};
}

function safeLink(value){
 try{
  const target=new URL(value);
  const host=target.hostname;
  return target.protocol==='https:'&&!target.username&&!target.password&&
    (['calendar.google.com','mail.google.com','www.google.com','app.slack.com'].includes(host)||host.endsWith('.slack.com'))?target.href:'';
 }catch(_){return '';}
}

async function request(body){
 const response=await root.fetch(API,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{cache:'no-store'});
 const state=await response.json();
 if(!response.ok)throw Error(state.error||state.message||'Out-of-office details are unavailable.');
 return state;
}

function formMarkup(){
 return `<header class="ooo-header"><div><h2 id="ooo-title" tabindex="-1" autofocus>${HUB}</h2><p id="ooo-timezone" class="ooo-note"></p></div><button type="button" class="ooo-close" data-ooo-close aria-label="Close out of office"><svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg></button></header>
 <div class="ooo-body">
 <form id="ooo-form" novalidate>
  <div class="ooo-edit-banner" data-ooo-edit-banner hidden><strong>Editing out of office</strong><button type="button" class="ooo-clear" data-ooo-cancel-edit>Cancel edit</button></div>
  <label>Title<input type="text" name="title" value="Out of office" maxlength="120" required></label>
  <section class="ooo-range-picker" aria-label="Out-of-office date range">
   <input type="hidden" name="start_date"><input type="hidden" name="end_date">
   <div class="ooo-month">
    <div class="ooo-month-header"><button type="button" data-ooo-month="-1" aria-label="Previous month" disabled></button><h3 data-ooo-month-label aria-live="polite"></h3><button type="button" data-ooo-month="1" aria-label="Next month" disabled></button></div>
    <div class="ooo-days" data-ooo-days></div>
   </div>
   <p class="ooo-holiday-key" data-ooo-holiday-key hidden><span></span> Holiday</p>
   <div class="ooo-form-line">
    <p class="ooo-selection" data-ooo-selection aria-live="polite">Choose your first day</p>
    <button class="ooo-clear" type="button" data-ooo-clear hidden>Clear</button>
    <label class="ooo-check"><input type="checkbox" name="all_day" checked> All day</label>
   </div>
  </section>
  <div class="ooo-dates" data-ooo-times hidden><label>Start time<input name="start_time" type="time" value="09:00"></label><label>End time<input name="end_time" type="time" value="17:00"></label></div>
  <div class="ooo-destinations">
   <div class="ooo-destination-tabs" role="tablist" aria-label="Destination settings">${destinations.map(([key,name],i)=>`<button type="button" role="tab" id="ooo-tab-${key}" aria-controls="ooo-panel-${key}" aria-selected="${i===0}" tabindex="${i===0?0:-1}">${ICONS[key]}${name}</button>`).join('')}</div>
   <div class="ooo-destination-toggles" role="group" aria-label="Update destinations">${destinations.map(([key,name])=>`<label><input type="checkbox" name="${key}_enabled" aria-label="Include ${name}" checked></label>`).join('')}</div>
  </div>
  <section class="ooo-destination" role="tabpanel" id="ooo-panel-calendar" aria-labelledby="ooo-tab-calendar">
   <div class="ooo-calendar-list">
    <label class="ooo-calendar-item"><input type="checkbox" name="calendar_shared" checked><span><strong data-ooo-shared-name>${LABELS.shared}</strong><span class="ooo-note" data-ooo-shared-title></span><span class="ooo-gap" data-ooo-capability="shared" hidden></span></span><span class="ooo-tag">Visible to the team</span></label>
    <label class="ooo-calendar-item"><input type="checkbox" name="calendar_primary" checked><span><strong>${LABELS.primary}</strong><span class="ooo-note">Declines new and existing invitations</span><span class="ooo-gap" data-ooo-capability="primary" hidden></span></span><span class="ooo-tag">Private</span></label>
   </div>
  </section>
   <section class="ooo-destination" role="tabpanel" id="ooo-panel-slack" aria-labelledby="ooo-tab-slack" hidden>
    <label>Urgent contact<input type="text" name="contact" maxlength="120" autocomplete="off"></label>
    <a class="ooo-contact-link" data-ooo-contact-link target="_blank" rel="noopener noreferrer" hidden></a>
    <label>Status<textarea name="slack_text" rows="2" maxlength="100"></textarea></label>
    <p class="ooo-note">Starts with your out-of-office window and expires at the end.</p><p class="ooo-gap" data-ooo-capability="slack" hidden></p>
   </section>
   <section class="ooo-destination" role="tabpanel" id="ooo-panel-gmail" aria-labelledby="ooo-tab-gmail" hidden>
     <label>Subject<input type="text" name="gmail_subject" maxlength="160" value="Out of office"></label>
     <label>Message<textarea name="gmail_message" rows="3" maxlength="3000"></textarea></label>
     <label>Reply to<select name="gmail_audience"><option value="internal">People in my organization</option><option value="contacts">My contacts</option><option value="everyone">Everyone</option></select></label>
     <p class="ooo-note" data-ooo-gmail-dates></p>
     <p class="ooo-gap" data-ooo-capability="gmail" hidden></p>
   </section>
  <div class="ooo-form-actions"><p class="ooo-note" data-ooo-notice role="status"></p><button type="submit" class="ooo-save" disabled>Save out of office</button></div>
 </form>
 <section class="ooo-current" aria-labelledby="ooo-current-title"><h3 id="ooo-current-title">Current and upcoming</h3><p class="ooo-note" data-ooo-import-status hidden></p><div data-ooo-current aria-live="polite"><p class="ooo-note">Loading out-of-office entries…</p></div></section>
 <details class="ooo-past" data-ooo-past><summary>Past out of office</summary><div data-ooo-past-list></div></details>
 </div>`;
}

function range(entry,zone){
 const {start_date:first,end_date:last}=entry;
 if(!label(first)||!label(last))return '';
 const ordinal=value=>{
  const day=Number(value.slice(-2));
  return day+((day%100>=11&&day%100<=13)?'th':({1:'st',2:'nd',3:'rd'}[day%10]||'th'));
 };
 const start=`${label(first,monthName)} ${ordinal(first)}`;
 const end=`${label(last,monthName)} ${ordinal(last)}`;
 const firstYear=first.slice(0,4),lastYear=last.slice(0,4);
 if(entry.all_day){
  if(first===last)return `${start}, ${firstYear}`;
  if(first.slice(0,7)===last.slice(0,7))return `${start} – ${ordinal(last)}, ${lastYear}`;
  return `${start}${firstYear===lastYear?'':', '+firstYear} – ${end}, ${lastYear}`;
 }
 const from=clockLabel(entry.start_time),to=clockLabel(entry.end_time);
 const times=[from,to].filter(Boolean).join(' – ');
 if(first===last)return `${start}, ${firstYear}${times?' · '+times:''}${zone?' · '+zone:''}`;
 return `${start}${firstYear===lastYear?'':', '+firstYear}${from?' · '+from:''} – ${end}, ${lastYear}${to?' · '+to:''}${zone?' · '+zone:''}`;
}

function stepMarkup(key,step,shared){
 const link=safeLink(step.link);
 const text=key==='shared'?shared:LABELS[key];
 const destination=key==='gmail'?'Gmail':key==='slack'?'Slack':'Google Calendar';
 return `<li class="ooo-step"><div><strong>${E(text)}</strong>${step.detail?`<p class="ooo-note">${E(step.detail)}</p>`:''}${link?`<a href="${E(link)}" target="_blank" rel="noopener noreferrer">Open in ${destination} ↗</a>`:''}</div><span class="ooo-tag" data-step-status="${E(step.status)}">${E(STATES[step.status]||step.status||'Unknown')}</span></li>`;
}

function entryMarkup(entry,state,open=false){
 const shared=displayName(state.shared_calendar,LABELS.shared);
 const steps=[...Object.keys(LABELS)].filter(key=>entry.steps?.[key]).map(key=>stepMarkup(key,entry.steps[key],shared));
 const attention=Object.values(entry.steps||{}).some(step=>['needs_attention','blocked','failed'].includes(step?.status));
 const followup=entry.browser_state?'<span class="ooo-tag ooo-working">Applying updates</span>':attention?'<span class="ooo-tag ooo-attention">Needs attention</span>':'';
 const responder=entry.gmail_dates?`<p class="ooo-note">Gmail dates · ${E(label(entry.gmail_dates.first_day))} – ${E(label(entry.gmail_dates.last_day))}</p>`:'';
 const retry=entry.deleting?'Retry deletion':'Retry unfinished steps';
 const actions=[entry.can_retry?`<button type="button" class="quiet-button" data-ooo-entry-action="retry">${retry}</button>`:'',entry.can_delete?'<button type="button" class="quiet-button ooo-delete" data-ooo-entry-action="delete">Delete</button>':''].filter(Boolean);
 const browserNotice=entry.browser_note?`<p class="ooo-note">${E(entry.browser_note)}</p>`:'';
 const edit=entry.can_edit?`<button type="button" class="ooo-entry-edit quiet-button" aria-label="Edit ${E(entry.title||'out of office')}" data-ooo-entry-action="edit">Edit</button>`:'';
 return `<div class="ooo-entry-row" data-ooo-entry="${E(entry.id)}"><details class="ooo-entry" ${open?'open':''}><summary><div><strong>${E(entry.title||'Out of office')}</strong><span class="ooo-entry-range">${E(range(entry,state.timezone))}</span></div>${followup}</summary><div class="ooo-entry-details"><ul>${steps.join('')}</ul>${responder}${browserNotice}${actions.length?`<div class="ooo-entry-actions">${actions.join('')}</div>`:''}</div></details>${edit}</div>`;
}

function install(doc){
 const gear=doc.getElementById('settings-toggle')||doc.querySelector('[data-ooo-anchor]');
 if(!gear||doc.getElementById('ooo-toggle'))return;
 const stack=doc.createElement('div');
 stack.className='ooo-utility-stack';
 gear.before(stack);
 const toggle=doc.createElement('button');
 toggle.type='button';toggle.id='ooo-toggle';toggle.className='ooo-toggle';
 toggle.setAttribute('aria-label',HUB);toggle.title=HUB;
 toggle.setAttribute('aria-haspopup','dialog');toggle.setAttribute('aria-controls','ooo-dialog');toggle.innerHTML=PALM;
 const review=gear.previousElementSibling;
 if(review?.matches('.manual-review-controls'))stack.append(review);
 stack.append(gear,toggle);
 const dialog=doc.createElement('dialog');dialog.id='ooo-dialog';dialog.className='ooo-dialog';dialog.setAttribute('aria-labelledby','ooo-title');dialog.innerHTML=formMarkup();
 const confirm=doc.createElement('dialog');confirm.id='ooo-confirm';confirm.className='ooo-dialog ooo-confirm';confirm.setAttribute('aria-labelledby','ooo-confirm-title');
 doc.body.append(dialog,confirm);
 const form=dialog.querySelector('#ooo-form');
 const field=name=>form.elements.namedItem(name);
 const save=form.querySelector('.ooo-save');
 const notice=form.querySelector('[data-ooo-notice]');
 const daysGrid=form.querySelector('[data-ooo-days]');
 const selection=form.querySelector('[data-ooo-selection]');
 const clearDates=form.querySelector('[data-ooo-clear]');
 const monthButtons=Array.from(form.querySelectorAll('[data-ooo-month]'));
 const tabs=Array.from(form.querySelectorAll('[role="tab"]'));
 const custom=new Set();
 const holidays=new Map();
 let state, busy=false, intent, pendingDelete, shownMonth, focusedDay, pickingLast=false, keyboardPreview=false, pollTimer;
 let editing, dirty=false, editAfterSave, pendingSwitch;

 function inform(text,error=false){notice.textContent=text;notice.classList.toggle('ooo-gap',error);}
 function loading(value){busy=value;save.disabled=busy||!state;dialog.setAttribute('aria-busy',String(busy));}
 function activateTab(tab,focus=false){
  for(const button of tabs){
   const active=button===tab;
   button.setAttribute('aria-selected',String(active));
   button.tabIndex=active?0:-1;
   doc.getElementById(button.getAttribute('aria-controls')).hidden=!active;
  }
  if(focus)tab.focus();
 }
 function renderDays(focus=false){
  if(!state?.today||!shownMonth)return;
  const monthStart=shownMonth+'-01';
  const weekStart=dateOf(monthStart).getUTCDay();
  const nextMonth=shiftMonth(shownMonth,1)+'-01';
  const first=field('start_date').value,last=field('end_date').value;
  const dayCount=+shiftDay(nextMonth,-1).slice(-2);
  if(!focusedDay?.startsWith(shownMonth)||focusedDay<state.today){
   focusedDay=shownMonth===state.today.slice(0,7)?state.today:monthStart;
  }
  form.querySelector('[data-ooo-month-label]').textContent=label(monthStart,monthLabel);
  monthButtons[0].disabled=shownMonth<=state.today.slice(0,7);
  monthButtons[1].disabled=false;
  const headers=weekday.map(name=>`<span class="ooo-weekday" aria-label="${name}">${name.slice(0,2)}</span>`);
  const blanks=Array.from({length:weekStart},()=>'<span aria-hidden="true"></span>');
  const dates=Array.from({length:dayCount},(_,i)=>{
   const day=shownMonth+'-'+String(i+1).padStart(2,'0');
   const disabled=day<state.today;
   const part=rangePart(day,first,last);
   return `<button type="button" class="ooo-day" data-ooo-day="${day}" data-range="${part}" aria-label="${label(day,dateLong)}" aria-pressed="${Boolean(part)}" ${day===state.today?'aria-current="date"':''} ${disabled?'disabled':''} tabindex="${day===focusedDay?0:-1}"><span>${i+1}</span></button>`;
  });
  daysGrid.innerHTML=[...headers,...blanks,...dates].join('');
  loadHolidays();
  if(focus)daysGrid.querySelector('[tabindex="0"]')?.focus();
 }
 function decorateHolidays(){
  const dates=holidays.get(shownMonth);
  form.querySelector('[data-ooo-holiday-key]').hidden=!dates||Object.keys(dates).length===0;
  for(const button of daysGrid.querySelectorAll('[data-ooo-day]')){
   const day=button.dataset.oooDay;
   const holiday=dates?.[day]?.join(' · ');
   if(holiday){button.dataset.holiday='true';button.title=holiday;}
   else{delete button.dataset.holiday;button.removeAttribute('title');}
   button.setAttribute('aria-label',label(day,dateLong)+(holiday?' · '+holiday:''));
  }
 }
 function loadHolidays(){
  const month=shownMonth;
  decorateHolidays();
  if(holidays.has(month))return;
  holidays.set(month,null);
  root.fetch(API+'/holidays?month='+encodeURIComponent(month),{cache:'no-store'})
   .then(response=>response.ok?response.json():null)
   .then(result=>{holidays.set(month,result?.holidays||{});if(shownMonth===month)decorateHolidays();})
   .catch(()=>holidays.set(month,{}));
 }
 function previewDays(day){
  if(!pickingLast)return;
  const anchor=field('start_date').value;
  const [first,last]=day&&day!==anchor?[anchor,day].sort():['',''];
  for(const button of daysGrid.querySelectorAll('[data-ooo-day]')){
   const part=rangePart(button.dataset.oooDay,first,last);
   if(part)button.dataset.preview=part;
   else delete button.dataset.preview;
  }
 }
 function selectDay(day){
  if(day<state.today)return;
  const previous=field('start_date').value;
  const dates=pickingLast?[previous,day].sort():[day,day];
  field('start_date').value=dates[0];field('end_date').value=dates[1];
  pickingLast=!pickingLast;focusedDay=day;intent=null;dirty=true;
  renderDays(true);refreshForm();
 }
 function refreshForm(){
  const allDay=field('all_day').checked;
  const gmail=field('gmail_enabled').checked;
  const slack=field('slack_enabled').checked;
  const calendar=field('calendar_enabled').checked;
  const first=field('start_date').value;
  const last=field('end_date').value;
  const title=field('title').value.trim();
  const contact=field('contact').value.trim();
  const date=label(last,dateLong);
  const summary=first?dateLabel.formatRange(dateOf(first),dateOf(last)):'';
  selection.textContent=pickingLast?`${label(first,shortDay)} · Choose the last day`:(summary||'Choose your first day');
  clearDates.hidden=!first;
  form.querySelector('[data-ooo-times]').hidden=allDay;
  for(const key of ['start_time','end_time'])field(key).required=!allDay;
  field('slack_text').required=slack;
  for(const key of ['gmail_subject','gmail_message'])field(key).required=gmail;
  const locked=new Set(editing?.edit_locked_destinations||[]);
  field('calendar_enabled').disabled=locked.has('primary')||locked.has('shared');
  for(const key of ['shared','primary'])field('calendar_'+key).disabled=!calendar||locked.has(key);
  if(state?.shared_calendar_configured===false){
   field('calendar_shared').checked=false;
   field('calendar_shared').disabled=true;
  }
  field('slack_enabled').disabled=locked.has('slack');
  field('gmail_enabled').disabled=locked.has('gmail');
  const enabled={shared:calendar&&field('calendar_shared').checked,primary:calendar&&field('calendar_primary').checked,slack,gmail};
  for(const node of form.querySelectorAll('[data-ooo-capability]')){
   const key=node.dataset.oooCapability;
   const integration=state?.integrations?.[key];
   const missingShared=key==='shared'&&state?.shared_calendar_configured===false;
   node.hidden=!missingShared&&(!enabled[key]||integration?.available!==false||['primary','shared'].includes(key)||(key==='gmail'&&allDay));
   node.textContent=missingShared?'No shared vacation calendar is verified for this account.':key==='gmail'&&!allDay?'Gmail vacation replies use full days.':integration?.detail||'';
  }
  const person=form.querySelector('[data-ooo-contact-link]');
  const contactId=state?.manager_slack_id;
  person.hidden=contact!==displayName(state?.manager)||!/^([UW][A-Z0-9]{8,15})$/.test(contactId||'');
  if(!person.hidden){person.href='https://app.slack.com/team/'+contactId;person.textContent=contact+' on Slack ↗';}
  if(!custom.has('slack_text'))field('slack_text').value=slackDraft(title||'Out of office',last,contact);
  if(!custom.has('gmail_message'))field('gmail_message').value=`Hi,\n\nI’m out of office${date?' through '+date:''}.${contact?' For urgent help, please reach out to '+contact+'.':''}\n\nThanks`;
  const days=gmailDates(first,last,allDay,field('end_time').value);
  const dayRange=days?(days.first_day===days.last_day?label(days.first_day):label(days.first_day)+' – '+label(days.last_day)):'';
  const gmailPreview=form.querySelector('[data-ooo-gmail-dates]');
  const timedRange=range({start_date:first,end_date:last,start_time:field('start_time').value,end_time:field('end_time').value,all_day:false},state?.timezone);
  gmailPreview.textContent=dayRange?`Effective in Gmail · ${dayRange} · ${allDay?'All day':timedRange}`:'Choose dates to see when Gmail will reply.';
  const naming=[title,state?.name,state?.segment,state?.team].filter(Boolean).join('/');
  dialog.querySelector('[data-ooo-shared-title]').textContent=naming;
 }
 function renderEntries(){
  const entries=Array.isArray(state?.entries)?state.entries:[];
  const open=new Set(Array.from(dialog.querySelectorAll('.ooo-entry[open]'),node=>node.closest('[data-ooo-entry]').dataset.oooEntry));
  const upcoming=entries.filter(entry=>!entry.is_past&&entry.id!==editing?.id).sort((a,b)=>String(a.starts_at||a.start_date).localeCompare(String(b.starts_at||b.start_date)));
  const past=entries.filter(entry=>entry.is_past).sort((a,b)=>String(b.starts_at||b.start_date).localeCompare(String(a.starts_at||a.start_date)));
  dialog.querySelector('[data-ooo-current]').innerHTML=upcoming.map(entry=>entryMarkup(entry,state,open.has(entry.id))).join('')||'<p class="ooo-note">No current or upcoming time off.</p>';
  dialog.querySelector('[data-ooo-past-list]').innerHTML=past.map(entry=>entryMarkup(entry,state,open.has(entry.id))).join('')||'<p class="ooo-note">No past entries.</p>';
 }
 function resetForm(){
  editing=null;dirty=false;intent=null;
  form.reset();custom.clear();
  field('contact').value=displayName(state.manager);
  field('start_date').value='';field('end_date').value='';
  form.querySelector('[data-ooo-edit-banner]').hidden=true;
  save.textContent='Save out of office';
  pickingLast=false;shownMonth=state.today.slice(0,7);focusedDay=state.today;
  activateTab(tabs[0]);renderDays();refreshForm();renderEntries();
 }
 function startEditing(entry){
  resetForm();editing=entry;
  for(const key of ['title','start_date','end_date','start_time','end_time','contact','slack_text','gmail_subject','gmail_message','gmail_audience']){
   if(entry[key])field(key).value=entry[key];
  }
  const selected=entry.destinations||Object.fromEntries(Object.keys(LABELS).map(key=>[key,entry.steps[key]?.status!=='skipped']));
  field('all_day').checked=entry.all_day;
  field('calendar_primary').checked=selected.primary;
  field('calendar_shared').checked=selected.shared;
  field('calendar_enabled').checked=selected.primary||selected.shared;
  field('slack_enabled').checked=selected.slack;
  field('gmail_enabled').checked=selected.gmail;
  if(entry.slack_text)custom.add('slack_text');
  if(entry.gmail_message)custom.add('gmail_message');
  if(entry.contact)custom.add('contact');
  form.querySelector('[data-ooo-edit-banner]').hidden=false;
  save.textContent='Save changes';
  shownMonth=[state.today.slice(0,7),entry.start_date.slice(0,7)].sort().at(-1);
  focusedDay=entry.start_date;
  renderDays();refreshForm();renderEntries();inform('');
  field('title').focus();
 }
 function offerEdit(entry){
  if(!dirty){startEditing(entry);return;}
  pendingSwitch=entry;
  confirm.innerHTML=`<header class="ooo-header"><h2 id="ooo-confirm-title">Save your current draft?</h2></header><div class="ooo-body">
    <p>You have unsaved changes. Save this entry before opening ${E(entry.title||'out of office')}?</p>
    <div class="ooo-form-actions"><button type="button" class="quiet-button" data-ooo-cancel autofocus>Keep editing</button>
    <button type="button" class="quiet-button" data-ooo-switch="discard">Discard draft</button><button type="button" class="ooo-save" data-ooo-switch="save">Save draft first</button></div></div>`;
  confirm.showModal();
 }
 function receive(next){
  const previousEntries=JSON.stringify(state?.entries);
  const importFinished=state?.calendar_import_running&&!next.calendar_import_running;
  state=next;
  dialog.querySelector('#ooo-timezone').textContent=state.timezone?`Time zone · ${state.timezone}`:'';
  const importStatus=dialog.querySelector('[data-ooo-import-status]');
  importStatus.textContent=state.calendar_import_running?'Checking Google Calendar…':({partial:'Some existing calendar holds could not be checked.',unavailable:'Existing holds could not be checked. Verify your Calendar connection.'}[state.calendar_import_status]||'');
  importStatus.hidden=!importStatus.textContent;
  dialog.querySelector('[data-ooo-shared-name]').textContent=displayName(state.shared_calendar,LABELS.shared);
  if(!editing&&!custom.has('contact'))field('contact').value=displayName(state.manager);
  const currentMonth=state.today?.slice(0,7);
  if(!shownMonth||shownMonth<currentMonth)shownMonth=currentMonth;
  renderDays();
  refreshForm();
  const changed=previousEntries!==JSON.stringify(state.entries);
  if(changed)renderEntries();
  if((changed||importFinished)&&root.dispatchEvent&&root.Event)root.dispatchEvent(new root.Event('workbench:coverage-change'));
  scheduleStatus();
 }
 function scheduleStatus(){
  root.clearTimeout(pollTimer);
 if(!dialog.open||(!state?.calendar_import_running&&!state?.entries?.some(entry=>entry.browser_state)))return;
  pollTimer=root.setTimeout(async ()=>{
   const previous=state;
   if(!busy){
    try{
     const next=await request();
     if(dialog.open&&!busy&&state===previous){
      if(!next.calendar_import_running&&!next.entries.some(entry=>entry.browser_state)&&previous.entries.some(entry=>entry.browser_state))inform('Update check finished. See each destination below.');
      receive(next);
      return;
     }
    }catch(_){}
   }
   scheduleStatus();
  },2300);
 }
 async function show(){
  dialog.showModal();
  if(busy)return;
  loading(true);
  try{receive(await request());}
  catch(error){inform(error.message||'Could not load out-of-office details.',true);}
  finally{loading(false);}
 }
 async function act(body,feedback){
  if(busy)return false;
  loading(true);inform('');
  try{
   receive(await request(body));
   const applying=state.entries.some(entry=>entry.browser_state);
   inform(applying?'Saved to Workbench. Applying the remaining updates in Codex…':feedback);
   return true;
  }
  catch(error){inform(error.message||'Could not complete the request.',true);return false;}
  finally{loading(false);}
 }
 toggle.addEventListener('click',show);
 dialog.addEventListener('click',event=>{if(event.target===dialog||event.target.closest('[data-ooo-close]'))dialog.close();});
 dialog.addEventListener('close',()=>{root.clearTimeout(pollTimer);toggle.focus();});
 for(const button of monthButtons)button.addEventListener('click',()=>{
  const newMonth=shiftMonth(shownMonth,Number(button.dataset.oooMonth));
  if(newMonth<state.today.slice(0,7))return;
  shownMonth=newMonth;
  renderDays();
  if(button.disabled)monthButtons[1].focus();
 });
 daysGrid.addEventListener('click',event=>{
  const button=event.target.closest('[data-ooo-day]');
  if(button&&!button.disabled){
   keyboardPreview=false;
   selectDay(button.dataset.oooDay);
  }
 });
 const previewTarget=event=>{
  const button=event.target.closest('[data-ooo-day]:not(:disabled)');
  previewDays(button?.dataset.oooDay);
 };
 daysGrid.addEventListener('pointermove',event=>{
  keyboardPreview=false;
  previewTarget(event);
 });
 daysGrid.addEventListener('pointerleave',()=>{if(!keyboardPreview)previewDays();});
 daysGrid.addEventListener('focusin',previewTarget);
 daysGrid.addEventListener('focusout',event=>{
  if(!daysGrid.contains(event.relatedTarget))previewDays();
 });
 clearDates.addEventListener('click',()=>{
  field('start_date').value='';field('end_date').value='';
  pickingLast=false;intent=null;dirty=true;
  renderDays(true);refreshForm();
 });
 daysGrid.addEventListener('keydown',event=>{
  const day=event.target.dataset.oooDay;
  if(!day)return;
  const offsets={ArrowLeft:-1,ArrowRight:1,ArrowUp:-7,ArrowDown:7};
  if(!(event.key in offsets))return;
  event.preventDefault();
  focusedDay=[shiftDay(day,offsets[event.key]),state.today].sort().at(-1);
  shownMonth=focusedDay.slice(0,7);
  renderDays(true);
  keyboardPreview=true;
  previewDays(focusedDay);
 });
 for(const [i,tab] of tabs.entries()){
  tab.addEventListener('click',()=>activateTab(tab));
  tab.addEventListener('keydown',event=>{
   const offsets={ArrowLeft:-1,ArrowRight:1};
   if(!(event.key in offsets))return;
   event.preventDefault();
   activateTab(tabs[(i+offsets[event.key]+tabs.length)%tabs.length],true);
  });
 }
 form.querySelector('[data-ooo-cancel-edit]').addEventListener('click',()=>{
  resetForm();inform('Edit canceled.');
 });
 form.addEventListener('input',event=>{
  intent=null;dirty=true;
  const name=event.target.name;
  if(['slack_text','gmail_message','contact'].includes(name))custom.add(name);
  const calendar=field('calendar_enabled'),primary=field('calendar_primary'),shared=field('calendar_shared');
  if(name==='calendar_enabled'&&calendar.checked&&!primary.checked&&!shared.checked)primary.checked=shared.checked=true;
  if(name==='calendar_primary'||name==='calendar_shared')calendar.checked=primary.checked||shared.checked;
  refreshForm();
 });
 form.addEventListener('submit',async event=>{
  event.preventDefault();
  if(!state||busy)return;
  const nextEdit=editAfterSave;
  editAfterSave=null;
  const invalid=Array.from(form.elements).find(control=>control.willValidate&&!control.validity.valid);
  if(invalid){
   const panel=invalid.closest('[role="tabpanel"]');
   if(panel)activateTab(doc.getElementById(panel.getAttribute('aria-labelledby')));
   invalid.reportValidity();
   return;
  }
  const allDay=field('all_day').checked;
  const first=field('start_date').value,last=field('end_date').value,start=field('start_time').value,end=field('end_time').value;
  if(!first||(first<state.today&&first!==editing?.start_date)){inform('Choose a date today or later.',true);daysGrid.querySelector('[tabindex="0"]')?.focus();return;}
  if(last<first||(!allDay&&last===first&&end<=start)){inform('Choose an end after the start.',true);return;}
  const calendar=field('calendar_enabled').checked,slack=field('slack_enabled').checked,gmail=field('gmail_enabled').checked;
  if(!calendar&&!slack&&!gmail){inform('Choose at least one destination.',true);return;}
  const body={action:editing?'edit':'save',...(editing?{id:editing.id,revision:editing.revision}:{}),
    idempotency_key:intent||(intent=root.crypto.randomUUID()),start_date:first,end_date:last,all_day:allDay,
    start_time:allDay?null:start,end_time:allDay?null:end,title:field('title').value.trim(),contact:field('contact').value.trim(),
    calendar_primary:calendar&&field('calendar_primary').checked,calendar_shared:calendar&&field('calendar_shared').checked,
    slack_enabled:slack,slack_text:slack?field('slack_text').value.trim():'',
    gmail_enabled:gmail,gmail_subject:gmail?field('gmail_subject').value.trim():'',
    gmail_message:gmail?field('gmail_message').value.trim():'',gmail_audience:field('gmail_audience').value};
  const existing=new Set((state.entries||[]).map(entry=>entry.id));
  if(await act(body,editing?'Changes saved. Check each destination below.':'Saved to Workbench. Check each destination below.')){
   const editedId=editing?.id;
   resetForm();
   const replacement=nextEdit&&state.entries.find(entry=>entry.id===nextEdit.id&&entry.can_edit);
   if(replacement){startEditing(replacement);return;}
   const latest=(state.entries||[]).find(entry=>entry.id===editedId||(!existing.has(entry.id)&&entry.start_date===first&&entry.end_date===last));
   const row=latest&&Array.from(dialog.querySelectorAll('[data-ooo-entry]')).find(node=>node.dataset.oooEntry===String(latest.id));
   if(row)row.querySelector('summary').focus();
  }
 });
 function offerDelete(entry){
  pendingDelete=entry;
  const holds=entry.delete_hold_names?.length?entry.delete_hold_names:[];
  const updates=['slack','gmail'].filter(key=>!['removed','ended','skipped'].includes(entry.steps?.[key]?.status||'skipped')).map(key=>LABELS[key]);
  const lines=[...holds,...updates];
  confirm.innerHTML=`<header class="ooo-header"><h2 id="ooo-confirm-title">Delete ${E(entry.title||'out of office')}?</h2></header><div class="ooo-body">
    ${lines.length?`<p>This removes the following holds or updates associated with this entry.</p><ul>${lines.map(item=>`<li>${E(item)}</li>`).join('')}</ul>`:'<p>This removes the entry from your Workbench list.</p>'}
    <p class="ooo-note">Invitations already declined stay declined. Respond to the original invite if you want to attend.</p>
    <div class="ooo-form-actions"><button type="button" class="quiet-button" data-ooo-cancel autofocus>Cancel</button><button type="button" class="ooo-save" data-ooo-delete>Delete entry</button></div></div>`;
  confirm.showModal();
 }
 dialog.addEventListener('click',event=>{
  const button=event.target.closest('[data-ooo-entry-action]');
  if(!button||busy)return;
  const id=button.closest('[data-ooo-entry]')?.dataset.oooEntry;
  const entry=state?.entries?.find(row=>String(row.id)===id);
  if(!entry)return;
  if(button.dataset.oooEntryAction==='edit'&&entry.can_edit)offerEdit(entry);
  if(button.dataset.oooEntryAction==='delete'&&entry.can_delete)offerDelete(entry);
  if(button.dataset.oooEntryAction==='retry'&&entry.can_retry){
   void act({action:'retry',id:entry.id,revision:entry.revision},'Retry checked. See each destination below.');
  }
 });
 confirm.addEventListener('click',async event=>{
  if(event.target===confirm||event.target.closest('[data-ooo-cancel]')){confirm.close();return;}
  const selection=event.target.closest('[data-ooo-switch]')?.dataset.oooSwitch;
  if(selection&&pendingSwitch){
   const target=pendingSwitch;
   confirm.close();
   if(selection==='discard')startEditing(target);
   else{editAfterSave=target;form.requestSubmit();}
   return;
  }
  if(!event.target.closest('[data-ooo-delete]')||!pendingDelete||busy)return;
  const {id,revision}=pendingDelete;
  confirm.close();
  await act({action:'delete',id,revision,confirmed:true},'Delete request processed. Check any remaining steps below.');
 });
 confirm.addEventListener('close',()=>{pendingDelete=null;pendingSwitch=null;});
}

root.WorkbenchOutOfOffice={install,gmailDates,entryMarkup,range};
if(typeof module!=='undefined'&&module.exports)module.exports=root.WorkbenchOutOfOffice;
if(root.document){if(root.document.readyState==='loading')root.document.addEventListener('DOMContentLoaded',()=>install(root.document));else install(root.document);}
})(globalThis);
