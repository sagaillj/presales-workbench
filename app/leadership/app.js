'use strict';

const tabs = [...document.querySelectorAll('[data-view]')];
const panel = document.getElementById('view');
const tiers = ['led', 'assisted', 'supported'];
const zone = 'America/New_York';
const monthSelector = WorkbenchHeaderMonth;
let selectedMonth = monthSelector.currentMonth(new Date(),zone);
let data;
let current = 'team';
let person = 'all';
let coachPerson = 'self';
let scorePerson = 'all';
let revision = 0;
let profileView = 'metrics';
let teamCalendarOpen = false;
let teamCalendarWeek = '';
const scheduleButton=document.getElementById('sidebar-toggle');
const scheduleDialog=document.getElementById('manager-schedule');
if(scheduleButton&&scheduleDialog){
 scheduleButton.setAttribute('aria-expanded','false');
 scheduleDialog.querySelector('button').onclick=()=>scheduleDialog.close();
 scheduleDialog.addEventListener('close',()=>{
  if(!scheduleDialog.open)scheduleButton.setAttribute('aria-expanded','false');
 });
 scheduleDialog.addEventListener('keydown',event=>{
  if(event.key==='Escape'&&document.body.classList.contains('wb-desktop-dock')){
   event.preventDefault();scheduleDialog.close();scheduleButton.focus();
  }
 });
 scheduleDialog.addEventListener('click',event=>{
  const box=scheduleDialog.getBoundingClientRect();
  if(event.target===scheduleDialog&&(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom))scheduleDialog.close();
 });
 scheduleButton.onclick=async()=>{
  if(scheduleDialog.open){scheduleDialog.close();return;}
  const list=scheduleDialog.querySelector('.manager-schedule-events');
  list.replaceChildren(el('p','Loading schedule…','muted'));
  if(document.body.classList.contains('wb-desktop-dock'))scheduleDialog.show();
  else scheduleDialog.showModal();
  scheduleButton.setAttribute('aria-expanded','true');
  try{
   const response=await fetch('/api/leadership/day'+viewQuery(),{cache:'no-store'});
   if(!response.ok)throw Error('Schedule unavailable');
   const {events,timezone,viewer_calendar}=await response.json();
   const now=new Date(),label=WorkbenchSchedule.displayDate(now,timezone);
   scheduleDialog.querySelector('time').textContent=label;
   const clock=new Intl.DateTimeFormat('en-US',{timeZone:timezone,hour:'numeric',minute:'2-digit'});
   const today=events.filter(row=>Number.isFinite(Date.parse(row.at))&&WorkbenchSchedule.displayDate(new Date(row.at),timezone)===label);
   list.replaceChildren(...today.map(row=>{
    const item=append(el('div',undefined,'feed-item'),el('strong',row.title),el('p',clock.format(new Date(row.at)),'schedule-time'));
    item.insertAdjacentHTML('beforeend',WorkbenchSchedule.actions(row));
    return item;
   }));
   if(viewer_calendar)list.prepend(el('p','Your Workbench calendar','muted'));
   if(!today.length)list.append(el('p','No events in today’s saved schedule.','muted'));
  }catch{list.replaceChildren(el('p','Could not load today’s schedule.','muted'));}
 };
}
const usageHost = document.createElement('div');
const usageControls = document.createElement('div');
usageControls.id = 'workbench-usage-controls';
const managerThemeKey='workbench-manager-theme';
const themePicker=document.getElementById('manager-appearance');
const managerSettings=document.getElementById('manager-settings');
const managerSettingsToggle=document.getElementById('settings-toggle');
function applyManagerTheme() {
  let preference='inherit', shared='';
  try {
    preference=localStorage.getItem(managerThemeKey)||'inherit';
    shared=localStorage.getItem('workbench-theme');
  } catch (_) {}
  const theme=['light','dark'].includes(preference)?preference:shared;
  if(themePicker)themePicker.value=['light','dark'].includes(preference)?preference:'inherit';
  document.documentElement.dataset.theme=theme==='dark'||theme!=='light'&&matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';
}
applyManagerTheme();
themePicker?.addEventListener('change',()=>{
  try{localStorage.setItem(managerThemeKey,themePicker.value);}catch(_){}
  applyManagerTheme();
});
matchMedia('(prefers-color-scheme: dark)').addEventListener('change',applyManagerTheme);
window.addEventListener('storage',event=>{
  if(event.key===managerThemeKey||event.key==='workbench-theme')applyManagerTheme();
});
const managerSettingsTabs=[...managerSettings?.querySelectorAll('.manager-settings-tabs [role="tab"]')||[]];
function selectManagerSettingsTab(current){
  for(const tab of managerSettingsTabs){
    const active=tab===current;
    tab.setAttribute('aria-selected',String(active));
    tab.tabIndex=active?0:-1;
    document.getElementById(tab.getAttribute('aria-controls')).hidden=!active;
  }
}
for(const tab of managerSettingsTabs){
  tab.addEventListener('click',()=>selectManagerSettingsTab(tab));
  tab.addEventListener('keydown',event=>{
    const next=event.key==='Home'?managerSettingsTabs[0]:event.key==='End'?managerSettingsTabs.at(-1):
      ['ArrowLeft','ArrowRight'].includes(event.key)?managerSettingsTabs.find(item=>item!==tab):null;
    if(!next)return;
    event.preventDefault();
    selectManagerSettingsTab(next);
    next.focus();
  });
}
managerSettingsToggle?.addEventListener('click',()=>managerSettings.showModal());
managerSettings?.querySelector('.manager-settings-close').addEventListener('click',()=>managerSettings.close());
managerSettings?.addEventListener('close',()=>managerSettingsToggle.focus());

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function append(parent, ...nodes) {
  parent.append(...nodes.filter(Boolean));
  return parent;
}
function source(href, text) {
  if (!href) return el('span', text);
  const link = el('a', text);
  link.href = href;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  return link;
}
function empty(text) { return el('p', text, 'empty'); }
function name(id, members = data.members) { return members.find(row => row.id === id)?.name || 'Unassigned'; }
function heading(title, description, selector) {
  return append(el('header', undefined, 'section-head'),
    append(el('div'), el('h1', title), el('p', description, 'muted')), selector);
}
function filter(members, selected, change, includeAll = true, nameLabel = 'Filter by direct report') {
  const select = el('select');
  select.setAttribute('aria-label', nameLabel);
  const options = includeAll ? [{id:'all',name:'All direct reports'}, ...members] : members;
  options.forEach(row => {
    const option = el('option', row.name);
    option.value = row.id;
    select.append(option);
  });
  select.value = selected;
  select.addEventListener('change', () => change(select.value));
  return select;
}
function cards(items, makeCard, message) {
  return items.length ? append(el('div', undefined, 'list'), ...items.map(makeCard)) : empty(message);
}
function card(title, subtitle, detail, next, status, origin, related) {
  const tag = status ? el('span', status, status === 'Healthy' ? 'tag ok' : 'tag') : null;
  return append(el('article', undefined, status === 'Today' ? 'card primary' : 'card'),
    append(el('div', undefined, 'card-head'), el('h2', title), tag),
    subtitle ? el('p', subtitle, 'muted') : null,
    el('p', detail),
    next ? el('p', next, 'next') : null,
    origin || related ? append(el('div', undefined, 'source'), origin, related) : null);
}
function workCard(row, options = {}) {
  const title = row.title || row.name;
  const origin = row.source_url ? source(row.source_url,row.source || 'Open source') : null;
  const summary = append(el('summary'), append(el('span',undefined,'compact-line'),
    el('strong',title), options.subtitle ? el('small',options.subtitle) : null));
  const detail = append(el('div',undefined,'task-detail'),
    row.context || row.detail ? el('p',row.context || row.detail) : null,
    row.next ? el('p',row.next) : null, origin,options.related);
  if (row.commitment_task && data.commitment_actions_enabled) {
    const done=el('button','Mark done','quiet-button');
    done.type='button';
    const status=el('small',undefined,'muted');
    status.setAttribute('role','status');
    done.addEventListener('click',async ()=>{
      done.disabled=true;
      try {
        const response=await fetch('/api/progress?mode=personal',{method:'POST',
          headers:{'Content-Type':'application/json'},body:JSON.stringify({task_id:row.id,done:true})});
        if(!response.ok) throw Error('Could not update this task.');
        const state=await fetch('/api/leadership'+viewQuery(),{cache:'no-store'});
        if(!state.ok) throw Error('Task saved. Reload Teamwork to see the latest state.');
        data=await state.json();
        contributorCache.clear();
        render();
      } catch (error) {status.textContent=error.message;done.disabled=false;}
    });
    const personal=el('a','Open personal Workbench');
    personal.href='/?mode=personal&view=ic';
    detail.append(append(el('div',undefined,'manager-resource-links'),done,personal,status));
  }
  const disclosure = append(el('details',undefined,'compact-summary'),summary,detail);
  disclosure.open = options.open === true;
  return append(el('article',undefined,'compact-card'),disclosure);
}
function portrait(member) {
  const initials = member.name.split(/\s+/).map(part => part[0]).slice(0,2).join('');
  const face = el('span', initials, 'portrait');
  face.setAttribute('aria-hidden','true');
  if (member.avatar_url) {
    const image = el('img');
    image.alt = '';
    image.hidden = true;
    image.addEventListener('load', () => {image.hidden=false;}, {once:true});
    image.referrerPolicy = 'no-referrer';
    image.addEventListener('error', () => image.remove(), {once:true});
    image.src = member.avatar_url;
    face.append(image);
  }
  return face;
}
const capacityColumns = {
  open_attached:'Open attached deals', worked_t30:'Worked deals (30d)',
  work_rate_t30:'Work rate (30d)', attached_t30:'New assignments (30d)',
  attached_work_rate_t30:'New assignment work rate (30d)', benchmark:'Capacity benchmark',
  capacity_t30:'Capacity (30d)'
};
function capacityValue(row, key) {
  if (!Number.isFinite(row?.[key])) return 'Unavailable';
  return key.includes('rate') || key === 'capacity_t30' ? row[key].toFixed(1) + '%' : String(row[key]);
}
function calendarDate(iso) {
  return new Intl.DateTimeFormat('en-US',{dateStyle:'medium',timeZone:'UTC'})
    .format(new Date(iso + 'T00:00:00Z'));
}
function profileURL(member, section) {
  const url=new URL(location.href);
  if (member) url.searchParams.set('person',member);
  else url.searchParams.delete('person');
  if (section && section!=='metrics') url.searchParams.set('section',section);
  else url.searchParams.delete('section');
  return url.pathname+url.search;
}
function linkToProfile(member,label,className) {
  const link=el('a',label,className);
  link.href=profileURL(member);
  link.addEventListener('click',event=>{
    if (!event.ctrlKey && !event.metaKey && !event.altKey && !event.shiftKey && event.button===0) {
      event.preventDefault();
      const returnLabel = current === 'profile' && profileView === 'metrics' ? 'Metrics' : current === 'internal' ? 'Internal work' : 'Teamwork';
      history.pushState({returnLabel},'',link.href);
      render();
      window.scrollTo(0,0);
    }
  });
  return link;
}
function closeProfile() {
  if (history.state?.returnLabel || history.state?.fromTeamwork) history.back();
  else {
    history.replaceState(null,'',profileURL());
    render();
  }
}
function memberHexLink(member, href) {
  if (!href) return null;
  const link = source(href);
  link.className = 'member-slack';
  link.title = 'Open ' + member.name + '’s Hex scorecard';
  link.setAttribute('aria-label', link.title);
  const icon = el('img');
  icon.src = '/branding/hex-icon.png';
  icon.alt = '';
  link.append(icon);
  return link;
}
function reportCard(member) {
  const snapshot = data.hex_capacity;
  const metrics = snapshot?.members[member.id];
  const activity = member.workbench_activity;
  const badge = activity ? el('span','Workbench','wu-workbench-pill') : null;
  if (badge) {
    badge.dataset.activity = activity;
    badge.title = activity === 'recent' ? 'Workbench activity in the last 7 days' : 'Workbench usage reported';
    badge.setAttribute('aria-label',badge.title);
  }
  let slack = null;
  if (/^slack:\/\/user\?team=[TE][A-Z0-9]+&id=[UW][A-Z0-9]+$/.test(member.slack_dm_url||'')) {
    slack = source(member.slack_dm_url);
    slack.className = 'member-slack';
    slack.title = 'Message '+member.name+' in Slack';
    slack.setAttribute('aria-label',slack.title);
    const icon = el('img');
    icon.src = '/branding/slack-icon.svg';
    icon.alt = '';
    slack.append(icon);
  }
  const report = data.scorecards?.[selectedMonth] || data.metrics;
  const score = report?.mode === 'verified' && report.metrics?.find(row => row.member === member.id);
  const hex = memberHexLink(member, score?.hex_profile_url || metrics?.hex_profile_url);
  const capacity = Number.isFinite(metrics?.capacity_t30) ?
    append(el('p',undefined,'member-capacity'),el('span','Capacity'),el('strong',capacityValue(metrics,'capacity_t30'))) : null;
  if(capacity)capacity.title = '30-day capacity · Observed ' + calendarDate(snapshot.observed_on);
  return append(el('article', undefined, 'card member-card'),
    append(el('header', undefined, 'member-head'), portrait(member),
      append(el('div'), append(el('div',undefined,'member-name-line'),append(el('h2'),data.mode==='sample' ? el('span',member.name) : linkToProfile(member.id,member.name)),badge), el('p',member.role,'muted'),
        member.timezone ? el('p',member.timezone.replaceAll('_',' '),'muted') : null, capacity), slack, hex));
}
const weekLabel = new Intl.DateTimeFormat('en-US',{month:'short',day:'numeric',year:'numeric',timeZone:'UTC'});
const weekdayLabel = new Intl.DateTimeFormat('en-US',{weekday:'short',timeZone:'UTC'});
const dayNumber = new Intl.DateTimeFormat('en-US',{day:'numeric',timeZone:'UTC'});
const coverageTime = new Intl.DateTimeFormat('en-US',{month:'short',day:'numeric',hour:'numeric',minute:'2-digit',timeZone:zone});
const calendarInstant = day => new Date(day + 'T00:00:00Z');
function moveCalendarDay(day, offset) {
  const date = calendarInstant(day);
  date.setUTCDate(date.getUTCDate() + offset);
  return date.toISOString().slice(0,10);
}
function teamCalendarGrid(week) {
  const days = Array.from({length:7}, (_, index) => moveCalendarDay(week.week_start,index));
  const overlapping = new Map(week.overlaps.map(item => [item.day,item.count]));
  const header = days.map(day => {
    const instant = calendarInstant(day);
    const count = overlapping.get(day);
    const column = append(el('th'), el('span',weekdayLabel.format(instant),'team-cal-weekday'),
      el('span',dayNumber.format(instant),'team-cal-date'), count ? el('span',count + ' out','team-cal-overlap') : null);
    column.scope = 'col';
    column.title = calendarDate(day);
    if (day === week.today) column.setAttribute('aria-current','date');
    return column;
  });
  const people = new Map(week.members.map(member => [member.id,[]]));
  for (const absence of week.absences) people.get(absence.member_id)?.push(absence);
  const rows = week.members.map(member => {
    const label = append(el('th'),append(el('span',undefined,'table-member'),portrait(member),el('span',member.name)));
    label.scope = 'row';
    const statuses = days.map(day => {
      const matches = people.get(member.id).filter(absence => absence.start_day <= day && day <= absence.end_day);
      return matches.some(absence => absence.all_day) ? 'all' : matches.length ? 'part' : '';
    });
    const cells = statuses.map((status,index) => {
      const cell = el('td');
      const milestones = (week.milestones || []).filter(row => row.member === member.id && row.day === days[index]);
      const markers = milestones.map(row => {
        const marker = el('span',row.label,'team-cal-milestone');
        marker.dataset.kind = row.kind;
        return marker;
      });
      if (!status) {
        cell.append(...markers,el('span','No absence reported','team-cal-sr'));
        return cell;
      }
      const label = status === 'all' ? 'Out of office' : 'Part of day';
      const bar = el('span',statuses[index-1] === status ? undefined : label,'team-cal-bar');
      bar.setAttribute('aria-hidden','true');
      bar.dataset.duration = status;
      bar.classList.toggle('team-cal-first',statuses[index-1] !== status);
      bar.classList.toggle('team-cal-last',statuses[index+1] !== status);
      return append(cell,bar,el('span',label,'team-cal-sr'),...markers);
    });
    return append(el('tr'),label,...cells);
  });
  const person = el('th','Direct reports');
  person.scope = 'col';
  const table = append(el('table'),append(el('thead'),append(el('tr'),person,...header)),append(el('tbody'),...rows));
  table.setAttribute('aria-label','Direct-report out-of-office dates and milestones');
  const viewport = append(el('div',undefined,'table-wrap team-cal-grid'),table);
  viewport.tabIndex = 0;
  viewport.setAttribute('role','region');
  viewport.setAttribute('aria-label','Team calendar grid');
  return viewport;
}
function showTeamCalendar(renderRevision) {
  const title = el('h1','Team calendar');
  title.id = 'team-calendar-title';
  title.tabIndex = -1;
  const back = el('button','Teamwork','quiet-button team-cal-back');
  back.type = 'button';
  back.addEventListener('click',() => {
    teamCalendarOpen = false;
    render();
    document.getElementById('open-team-calendar')?.focus();
  });
  const period = el('strong','This week','team-cal-period');
  const status = el('p','','muted team-cal-source');
  status.setAttribute('role','status');
  const result = el('div');
  const prev = el('button','‹','quiet-button');
  const next = el('button','›','quiet-button');
  const today = el('button','This week','quiet-button');
  const controls = append(el('div',undefined,'team-cal-controls'),today,prev,next);
  for (const [button,label] of [[prev,'Previous week'],[next,'Next week'],[today,'Return to this week']]) {
    button.type = 'button';
    button.setAttribute('aria-label',label);
    button.title = label;
  }
  const section = append(el('section',undefined,'team-calendar'),
    append(el('header',undefined,'team-cal-header'),append(el('div'),back,title),
      append(el('div',undefined,'team-cal-week'),period,controls)),
    status,result);
  section.setAttribute('aria-labelledby',title.id);
  panel.append(section);
  let request = 0;
  let activeWeek;
  async function load(week = '') {
    const pending = ++request;
    section.setAttribute('aria-busy','true');
    for (const button of [prev,next,today]) button.disabled = true;
    status.textContent = 'Loading team calendar…';
    result.replaceChildren();
    try {
      const params = new URLSearchParams(viewQuery());
      if (week) params.set('week',week);
      const response = await fetch('/api/leadership/team-calendar?' + params,{cache:'no-store'});
      if (!response.ok) throw new Error('Calendar unavailable');
      const payload = await response.json();
      if (revision !== renderRevision || pending !== request) return;
      activeWeek = payload.week_start;
      teamCalendarWeek = activeWeek;
      period.textContent = weekLabel.formatRange(calendarInstant(payload.week_start),calendarInstant(payload.week_end));
      status.dataset.coverage = payload.coverage.state;
      const checkedAt = Date.parse(payload.coverage.checked_at);
      status.textContent = [payload.coverage.detail || 'Coverage unavailable.',
        Number.isFinite(checkedAt) ? 'Checked ' + coverageTime.format(new Date(checkedAt)) + ' ET' : ''].filter(Boolean).join(' · ');
      if (payload.coverage.state === 'unavailable' && !payload.milestones?.length || !payload.members.length) {
        result.append(empty(payload.members.length ? 'No verified absence data for this week.' : 'No verified direct reports.'));
      } else {
        result.append(teamCalendarGrid(payload));
      }
    } catch (_) {
      if (revision !== renderRevision || pending !== request) return;
      status.dataset.coverage = 'unavailable';
      status.textContent = 'Could not load the team calendar.';
      const retry = el('button','Try again','quiet-button');
      retry.type = 'button';
      retry.addEventListener('click',() => load(week));
      result.append(retry);
    } finally {
      if (revision === renderRevision && pending === request) {
        section.removeAttribute('aria-busy');
        prev.disabled = next.disabled = !activeWeek;
        today.disabled = false;
      }
    }
  }
  prev.addEventListener('click',() => load(moveCalendarDay(activeWeek,-7)));
  next.addEventListener('click',() => load(moveCalendarDay(activeWeek,7)));
  today.addEventListener('click',() => load());
  load(teamCalendarWeek);
}
const prepSections = {
  last_discussion:'Last 1:1', since_last:'Since the last 1:1', worth_discussing:'Worth discussing',
  follow_ups:'Commitments', qci_goals:'Goals and QCI', current_deals:'Current deals',
  recent_closed:'Recently closed', deal_slack:'Deal Slack', positive_feedback:'Positive feedback',
  opportunities:'Opportunities'
};
const resourceNames = {qci:'QCI',hex:'Hex',competencies:'SE competencies'};
function prepGroups(sections) {
  return Object.entries(prepSections).flatMap(([key,title]) => {
    if (!sections[key]?.length) return [];
    const items = sections[key].map(row => append(el('li'),el('span',row.text),
      row.why ? el('small',' · ' + row.why,'muted') : null,
      row.source_url ? append(el('small'),document.createTextNode(' · '),
        source(row.source_url,row.source_label || 'Open source')) : null));
    return [append(el('section',undefined,'prep-group'),el('h3',title),append(el('ul'),...items))];
  });
}
function resourceLinks(links) {
  return append(el('div',undefined,'manager-resource-links'),...Object.entries(resourceNames)
    .filter(([key]) => key!=='hex' && links[key]).map(([key,label]) => source(links[key],label + ' ↗')));
}
function prepCard(row,timezone) {
  const when = new Intl.DateTimeFormat('en-US',{dateStyle:'medium',timeStyle:'short',timeZone:timezone})
    .format(new Date(row.starts_at));
  const coaching = el('button','Coaching','quiet-button');
  coaching.type = 'button';
  coaching.addEventListener('click',() => {coachPerson=row.member;selectTab('coaching',true);});
  const hide=el('button','Hide prep','quiet-button');
  hide.type='button';
  hide.addEventListener('click',()=>{
    dismissedPrep.add(row.id);
    try {localStorage.setItem(prepStorageKey(),JSON.stringify([...dismissedPrep].slice(-100)));} catch (_) {}
    render();
  });
  const groups = prepGroups(row.sections);
  const card = append(el('details',undefined,'card manager-prep-card'),
    append(el('summary'),append(el('span',undefined,'manager-prep-heading'),
      el('span','Prepare for 1:1 with ' + row.name),el('small',when,'manager-prep-time'))),
    append(el('div',undefined,'manager-prep-body'),
      append(el('div',undefined,'manager-resource-links'),source(row.source_url,'Open in Calendar ↗'),linkToProfile(row.member,'Open profile'),coaching,hide),
      groups.length ? append(el('div',undefined,'manager-prep-groups'),...groups) : null,
      !row.sections.last_discussion?.some(item => !item.text.endsWith('· calendar record')) ?
        el('p','Previous discussion notes are unavailable.','muted') : null,
      row.coverage.crm && row.coverage.crm !== 'recent_deals_checked' ?
        el('p','Deal coverage is incomplete.','muted') : null,
      !row.coverage.slack ? el('p','Deal Slack coverage is unavailable.','muted') : null,
      resourceLinks(row.links)));
  return card;
}
function prepData() {
  return fetch('/api/leadership/prep' + viewQuery(),{cache:'no-store'}).then(response => {
    if (!response.ok) throw Error('1:1 prep unavailable');
    return response.json();
  });
}
const dismissedPrep=new Set();
function prepStorageKey() {return 'workbench-prep-hidden:'+(data.source_url || location.pathname);}
function showPrep(host, snapshotRevision) {
  prepData().then(value => {
    if (revision !== snapshotRevision) return;
    const includes = row => person === 'all' || row.member === person;
    const due = value.cards.filter(row => includes(row) && !dismissedPrep.has(row.id)).map(row => prepCard(row,value.timezone));
    if (due.length) due[0].open = true;
    const reminders = value.reminders.filter(includes).map(row => {
      const label = row.name + ' · ' + row.label + ' · ' + calendarDate(row.day);
      return append(el('li'),row.source_url ? source(row.source_url,label) : el('span',label));
    });
    const suggestions = (value.suggestions || []).filter(includes).map(row =>
      append(el('li'),source(row.source_url,row.name + ' · ' + row.text),el('small',' · ' + row.why,'muted')));
    const coming = reminders.length ? append(el('section',undefined,'card manager-reminders'),
      el('h2','Coming up'),append(el('ul'),...reminders)) : null;
    const opportunities = suggestions.length ? append(el('section',undefined,'card manager-reminders'),
      el('h2','Opportunities'),append(el('ul'),...suggestions)) : null;
    host.replaceChildren(...[...due,coming,opportunities].filter(Boolean));
    if (value.coverage.calendar === 'unavailable' || value.coverage.calendar === 'partial') {
      host.append(el('p','1:1 calendar coverage is ' + value.coverage.calendar + '.','muted manager-prep-notice'));
    }
  }).catch(() => {if (revision === snapshotRevision) host.replaceChildren(empty('1:1 prep is unavailable.'));});
}
function managerResources(snapshot, selected, renderRevision) {
  const team = selected === 'self' || selected === 'all';
  const key = team ? 'all' : selected;
  const own = snapshot.links[key] || {};
  const inherited = team ? {} : snapshot.links.all || {};
  const section = append(el('section',undefined,'card manager-resources'),el('h2',team ? 'Team resources' : '1:1 resources'),
    resourceLinks({...inherited,...own}));
  if (!snapshot.editable) return Object.keys({...inherited,...own}).length ? section : null;
  const form = el('form',undefined,'manager-resource-form');
  const status = el('span',undefined,'muted');
  status.setAttribute('role','status');
  for (const [name,title] of Object.entries(resourceNames)) {
    const input = el('input');
    input.type = 'url';
    input.name = name;
    input.value = own[name] || '';
    input.placeholder = inherited[name] ? 'Uses the team link' : 'https://';
    form.append(append(el('label'),el('span',title),input));
  }
  const save = el('button','Save links','quiet-button');
  form.append(append(el('div',undefined,'manager-resource-links'),save,status));
  form.addEventListener('submit', async event => {
    event.preventDefault();
    save.disabled = true;
    try {
      const reply = await fetch('/api/leadership/links',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({person:key,links:Object.fromEntries(new FormData(form))})});
      const data = await reply.json();
      if (!reply.ok) throw Error(data.error || 'Could not save links.');
      if (revision === renderRevision) render();
    } catch (error) {
      status.textContent = error.message;
    } finally { save.disabled = false; }
  });
  section.append(append(el('details'),el('summary','Edit resource links'),form));
  return section;
}
function reviewData() {
  return fetch('/api/leadership/review' + viewQuery(),{cache:'no-store'}).then(response => {
    if (!response.ok) throw Error('Review unavailable');
    return response.json();
  });
}

function interventionRow(row, enabled, host) {
  const caption = append(el('div',undefined,'intervention-caption'),
    el('strong',row.name),el('small',row.se + (row.reviewed ? ' · Reviewed' : ''),'muted'));
  const label = row.reviewed ? 'Latest verified change' :
    row.reviewed_at ? 'Since your last review' : 'What changed';
  const evidence = append(el('div',undefined,'manager-resource-links'),
    source(row.url,'Open deal ↗'),source(row.request_url,'SE request ↗'),source(row.change_url,'Change source ↗'));
  if (enabled && !row.reviewed) {
    const button=el('button','Mark reviewed','quiet-button');
    const status=el('small',undefined,'muted');
    status.setAttribute('role','status');
    button.type='button';
    button.addEventListener('click',async () => {
      button.disabled=true;
      try {
        const response=await fetch('/api/leadership/review' + viewQuery(),{method:'POST',
          headers:{'Content-Type':'application/json'},body:JSON.stringify({deal:row.id,fingerprint:row.fingerprint})});
        if (!response.ok) throw Error('Reload to review the current request.');
        if (host.isConnected) render();
      } catch (error) {
        status.textContent=error.message;
        button.disabled=false;
      }
    });
    append(evidence,button,status);
  }
  const detail=append(el('details',undefined,'card intervention'),
    append(el('summary'),caption),
    append(el('div',undefined,'manager-prep-body'),
      append(el('div',undefined,'intervention-copy'),el('h3','Decision or action needed'),el('p',row.action)),
      append(el('div',undefined,'intervention-copy'),el('h3',label),el('p',row.change)),evidence));
  if (row.url) detail.dataset.interventionUrl=row.url;
  return detail;
}

async function showInterventions(host, belongs, snapshotRevision) {
  try {
    const {queue}=await reviewData();
    if (revision!==snapshotRevision) return;
    const filtered=queue.cards.filter(belongs);
    const message=queue.state==='verified' ? 'No verified manager actions are open for this view.' :
      'Current manager action coverage is incomplete.';
    const rows=filtered.map(row => interventionRow(row,queue.review_enabled,host));
    if (rows.length) rows[0].open=true;
    host.replaceChildren(...[el('h2','Deal interventions'),...rows,
      !rows.length || queue.state!=='verified' ? empty(message) : null].filter(Boolean));
    window.WorkbenchPrivate?.interventions(panel);
  } catch (_) {
    if (revision===snapshotRevision) host.replaceChildren(el('h2','Deal interventions'),empty('Manager action evidence is unavailable.'));
  }
}

function timestamp(seconds) {
  const parts = [Math.floor(seconds/3600),Math.floor(seconds/60)%60,seconds%60];
  return (parts[0] ? parts : parts.slice(1)).map(n => String(n).padStart(2,'0')).join(':');
}

function coachingHighlight(highlight) {
  return append(el('article',undefined,'call-highlight'),
    el('span',highlight.kind==='strong_example' ? 'Strong example on this call' : 'Moment to review on this call','highlight-kind'),
    el('h3',highlight.title),el('p',highlight.point),
    highlight.goal ? el('p',highlight.goal,'muted') : null,
    append(el('ul'),...highlight.moments.map(moment => {
      const link=source(moment.source_url,timestamp(moment.offset_seconds));
      if(moment.provider) link.title='Open '+moment.provider+' recording · cue '+timestamp(moment.offset_seconds);
      return append(el('li'),link,el('span',moment.summary));
    })),
    source(highlight.call_url,'Open call ↗'));
}

async function showCallHighlights(host, selected, snapshotRevision) {
  try {
    const {coaching}=await reviewData();
    if (revision!==snapshotRevision) return;
    const matching=Object.entries(coaching.people).filter(([id]) => selected==='all' || id===selected);
    const period=calendarDate(coaching.start)+' – '+calendarDate(moveCalendarDay(coaching.end,-1));
    const coverage=coaching.state==='verified' ? 'Verified call inventory' :
      coaching.state==='partial' ? 'Partial call coverage' : 'No verified highlights for this period yet';
    host.replaceChildren(append(el('section',undefined,'card coaching-highlights'),
      el('h2','Call highlights'),el('p',period+' · '+coverage,'muted'),
      ...matching.map(([,row]) => {
        const group=append(el('details'),el('summary',row.name+' · '+row.calls_reviewed+' of '+row.calls_found+' calls reviewed'),
          row.start ? el('small',calendarDate(row.start)+' – '+calendarDate(moveCalendarDay(row.end,-1)),'muted') : null,
          ...row.highlights.map(coachingHighlight));
        group.open=selected!=='all';
        if (!row.highlights.length) group.append(el('p','No source-backed moment was selected.','muted'));
        return group;
      })));
  } catch (_) {
    if (revision===snapshotRevision) host.replaceChildren(empty('Call highlights are unavailable.'));
  }
}

async function showInsightsSheet(host) {
  const endpoint='/api/leadership/insights-sheet?mode=personal';
  const request=async body=>{
    const response=await fetch(endpoint,body
      ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}
      : {cache:'no-store'});
    const payload=await response.json();
    if(!response.ok)throw Error(payload.error||'Could not load insights sharing.');
    return payload;
  };
  let state;
  try { state=await request(); } catch (_) { return; }
  if(!host.isConnected)return;
  const details=el('details',undefined,'insights-share roster-fold');
  const summary=el('summary','Shared insights');
  const content=el('div');
  details.append(summary,content);
  host.append(details);

  function paint(){
    const form=el('form');
    const sheet=el('input'),tab=el('input'),accept=el('input');
    sheet.type='url';sheet.value=state.url;sheet.required=true;
    tab.value=state.tab;tab.required=true;tab.maxLength=100;
    accept.type='checkbox';accept.required=true;
    const save=el('button','Enable sharing','quiet-button');
    save.type='submit';
    const pause=el('button','Pause sharing','quiet-button');
    pause.type='button';pause.hidden=!state.enabled;
    const feedback=el('p',state.enabled?'Sharing after daily reviews':'Sharing is off','muted');
    feedback.setAttribute('role','status');
    const link=el('a','Open Google Sheet');
    link.href=state.url;link.target='_blank';link.rel='noopener';link.hidden=!state.url;
    const field=(caption,input)=>{
      const label=el('label');
      if(input.type==='checkbox')label.className='insights-consent';
      label.append(el('span',caption),input);
      return label;
    };
    async function change(body){
      save.disabled=true;pause.disabled=true;
      try{state=await request({...body,revision:state.revision});paint();}
      catch(error){feedback.textContent=error.message;save.disabled=false;pause.disabled=false;}
    }
    form.addEventListener('submit',event=>{
      event.preventDefault();
      change({action:'enable',url:sheet.value,tab:tab.value,accepted:accept.checked});
    });
    pause.addEventListener('click',()=>change({action:'pause'}));
    const actions=el('div',undefined,'insights-actions');
    actions.append(save,pause);
    form.append(field('Google Sheet URL',sheet),field('Your manager tab',tab),
                field(state.disclosure,accept),actions);
    content.replaceChildren(feedback,link);
    if(state.last.day){
      const labels=['Technical criteria','Credit checks','Team patterns'];
      const outcome=state.last.state==='saved'
        ? labels.map((label,i)=>label+' '+state.last.counts[i]).join(' · ')
        : 'Sheet write needs attention';
      content.append(el('p',state.last.day+' · '+outcome));
    }
    content.append(form);
  }
  paint();
}

function showWork(internal) {
  if (internal) {
    if (data.mode==='verified') {
      window.WorkbenchPilot?.weekly?.(panel);
      const insights=el('section');
      panel.append(insights);
      showInsightsSheet(insights);
    }
    panel.append(cards(data.internal_actions, (row,index) => {
      const prep = row.coaching_member ? el('button','Open 1:1 prep','link') : null;
      prep?.addEventListener('click',() => {coachPerson=row.coaching_member;selectTab('coaching',true);});
      return workCard(row,{open:index===0,subtitle:row.priority,related:prep});
    },'No verified internal work is loaded.'));
    return;
  }
  const belongs = row => person === 'all' || row.member === person;
  const actions = data.actions.filter(belongs);
  const deals = data.deals.filter(belongs);
  const actionDeals = new Set(actions.map(row => row.deal).filter(Boolean));
  const work = data.mode==='sample' ? [...actions, ...deals.filter(row => !actionDeals.has(row.id) && row.risk !== 'Healthy')] : actions.filter(row => !row.deal);
  if (data.members.length) {
    const calendar = data.team_calendar_enabled ? el('button','Team calendar','quiet-button') : null;
    if (calendar) {
      calendar.id = 'open-team-calendar';
      calendar.type = 'button';
      calendar.addEventListener('click',() => {
        teamCalendarOpen = true;
        render();
        document.getElementById('team-calendar-title')?.focus();
      });
    }
    panel.append(append(el('div',undefined,'manager-filter'),calendar,
      filter(data.members, person, id => {person = id; render();})));
  }
  if (data.members.length && data.mode !== 'sample') {
    const queue = el('section',undefined,'list manager-interventions');
    const prep = el('div',undefined,'list manager-prep');
    panel.append(queue,prep);
    showInterventions(queue,belongs,revision);
    showPrep(prep,revision);
  }
  if (work.length || data.mode==='sample') panel.append(cards(work,(row,index) => {
    const deal = deals.find(item => item.id === row.deal);
    const related = deal ? append(el('details'),el('summary',deal.name),
      el('p',deal.detail),deal.source_url ? source(deal.source_url,'Open deal') : null) : null;
    return workCard(row,{open:index===0,subtitle:name(row.member),related});
  },'No verified customer work needs a team decision.'));
  const roster = data.members.filter(belongs);
  if (roster.length) {
    const disclosure = append(el('details',undefined,'roster-fold'), el('summary','Direct reports · ' + roster.length),
      append(el('div',undefined,'roster-grid'), ...roster.map(reportCard)));
    disclosure.open = !work.length && data.mode === 'preview';
    panel.append(disclosure);
  }
}
async function showCoaching(renderRevision) {
  const selected = coachPerson;
  const scopes = [{id:'self',name:'My coaching'},{id:'all',name:'Team coaching'},...data.members];
  const picker = filter(scopes, selected, id => {coachPerson = id; render();}, false, 'Coaching scope');
  append(panel, heading('Coaching', 'Private quarterly priorities, examples of progress, and a follow-up for your next 1:1.', picker));
  const result = el('div');
  result.setAttribute('aria-live','polite');
  if (selected==='self' && data.mode==='verified') window.WorkbenchPrivate?.manager(panel,'profile');
  if (selected!=='self' && data.mode==='verified') window.WorkbenchPilot?.coaching(panel,selected);
  if (selected!=='self' && data.mode!=='sample') {
    const highlights=el('div');
    panel.append(highlights);
    showCallHighlights(highlights,selected,renderRevision);
  }
  panel.append(result);
  const resources = el('div');
  panel.append(resources);
  if (data.mode !== 'sample') prepData().then(snapshot => {
    if (revision === renderRevision) append(resources,managerResources(snapshot,selected,renderRevision));
  }).catch(() => {});
  try {
    const reply = await fetch('/api/leadership/coaching?person=' + encodeURIComponent(selected) + viewQuery(true), {cache:'no-store'});
    if (!reply.ok) throw Error('Coaching unavailable');
    const {notes,one_on_one:brief} = await reply.json();
    if (revision !== renderRevision) return;
    const content = [];
    if (selected !== 'self' && selected !== 'all') {
      const prep = append(el('article',undefined,'card'),el('h2','1:1 prep'));
      const groups = Object.entries({
        last_discussion:'Last 1:1',qci_goals:'Goals and QCI',follow_ups:'Follow up',
        shared_signals:'Shared deal and Workbench signals'
      }).filter(([key]) => brief?.[key]?.length);
      for (const [key,title] of groups) {
        const items = brief[key].map(row => append(el('li'),el('span',row.text),
          row.source_url ? append(el('small'),document.createTextNode(' · '),
            source(row.source_url,row.source_label || 'Open source')) : null));
        prep.append(append(el('section',undefined,'prep-group'),el('h3',title),append(el('ul'),...items)));
      }
      if (!groups.length) prep.append(el('p','No verified 1:1 material is loaded for this person.','muted'));
      content.push(prep);
    }
    if (notes.length || !content.length) content.push(cards(notes,
      row => card(row.title, name(selected,scopes), row.note, row.follow_up, null, null, null),
      data.mode === 'preview' ? 'Private coaching is unavailable in this roster preview.' : 'No private coaching notes for this selection.'));
    result.replaceChildren(...content);
  } catch (_) {
    if (revision === renderRevision) result.replaceChildren(empty('Coaching is unavailable for this person.'));
  }
}
function score(value) {return Number.isInteger(value) ? String(value) : 'Unavailable';}
function capital(value) {return value[0].toUpperCase() + value.slice(1);}
function selectedScorecard() {
  if (data.mode === 'sample' && selectedMonth === data.metrics.period) return data.metrics;
  return data.scorecards?.[selectedMonth] || null;
}
function renderMonth() {
  const report = selectedScorecard();
  const values = report?.header || {};
  let revenue = values.team_imrr_display || '—';
  if (Number.isFinite(values.team_imrr) && values.currency) {
    revenue = new Intl.NumberFormat('en-US',{style:'currency',currency:values.currency,
      notation:'compact',maximumFractionDigits:1}).format(values.team_imrr);
  }
  const pct = value => Number.isFinite(value) ? value.toFixed(1) + '%' : '—';
  const capacityRows = data.hex_capacity?.observed_on.startsWith(selectedMonth) ?
    Object.values(data.hex_capacity.members).filter(row => Number.isInteger(row.worked_t30) && row.benchmark > 0) : [];
  const capacity = capacityRows.length ? 100 * capacityRows.reduce((sum,row) => sum + row.worked_t30,0) /
    capacityRows.reduce((sum,row) => sum + row.benchmark,0) : null;
  const capacityNote = capacityRows.length && values.team_capacity_pct == null ?
    `${capacityRows.length} of ${data.members.length} direct reports matched · Worked deals ÷ benchmarks` : '';
  const cells = [
    ['Led + Assisted wins',Number.isInteger(values.led_assisted_wins) ? String(values.led_assisted_wins) : '—'],
    ['Team capacity (30d)',pct(values.team_capacity_pct ?? capacity),capacityNote]
  ];
  const attained=values.team_attainment_pct;
  const goal=el('div',undefined,'manager-goal-track');
  if(Number.isFinite(attained)){
    const progress=el('span',undefined,'manager-goal-fill');
    progress.style.width=Math.max(0,Math.min(attained,100))+'%';
    goal.append(progress);
  }
  goal.append(el('span',pct(attained),'manager-goal-value'));
  goal.setAttribute('aria-label',Number.isFinite(attained)?'Team goal attainment '+pct(attained):'Team goal attainment unavailable');
  const revenueCell=append(el('div',undefined,'metric manager-revenue'),
    append(el('div',undefined,'manager-revenue-top'),el('span',revenue,'metric-value'),el('span','Team iMRR','metric-label')),goal);
  document.getElementById('manager-metrics').replaceChildren(...cells.map(([label,value,hint]) => {
    const cell = append(el('div',undefined,'metric'), el('span',value,'metric-value'),el('span',label,'metric-label'));
    cell.title = hint || (value === '—' ? 'No verified Hex value for this period' :
      (data.mode === 'sample' ? 'Fictional example · ' : 'Hex · ') + monthSelector.label(selectedMonth,true));
    return cell;
  }),revenueCell);
  monthSelector.mount(document.querySelector('.metrics-dock'),{
    month:selectedMonth,zone,onChange(month) {selectedMonth=month;renderMonth();if(current==='profile'&&profileView==='metrics')render();}
  });
}
function metricMemberName(member) {
  return data.mode === 'sample' ? el('span',member.name) : linkToProfile(member.id,member.name,'contributor-text-link');
}
function showMetrics() {
  const report = selectedScorecard();
  const snapshot = data.hex_capacity;
  const members = data.members.filter(row => scorePerson === 'all' || row.id === scorePerson);
  const metrics = new Map((report?.metrics || []).map(row => [row.member, row]));
  const matched = members.map(member => metrics.get(member.id)).filter(Boolean);
  const complete = members.length > 0 && matched.length === members.length;
  const prior = complete && matched.every(row => row.prior);
  const chooser = filter(data.members, scorePerson, id => {scorePerson = id; render();},
    true, 'Show team scorecard or a direct report');
  const metricDate = monthSelector.label(selectedMonth,true);
  const hex = report?.source_url || data.metrics?.source_url || snapshot?.source_url;
  const component = report?.components || {};
  const managerMetrics = [
    ['Blended attainment',component.blended_mtd_pct],
    ['Team Led + Assisted attainment',component.team_la_mtd_pct],
    ['Group MRR attainment',component.group_mrr_mtd_pct],
  ].filter(([,value]) => Number.isFinite(value));
  append(panel,heading('Manager scorecard',metricDate+' · '+(report?.mode==='sample'?'Sample scorecard':'Hex'),
    hex ? source(hex,'Open Hex') : null),
    managerMetrics.length ? append(el('div',undefined,'kpis'),...managerMetrics.map(([label,value])=>
      append(el('div',undefined,'kpi'),el('span',label),el('strong',value+'%')))) :
      empty('Manager attainment is unavailable for this period.'));
  append(panel, heading('Team scorecard', [
    report ? metricDate + ' · ' + (report.mode === 'sample' ? 'Sample scorecard' : 'Hex scorecard') : 'No Hex scorecard for ' + metricDate,
    snapshot ? 'Capacity observed ' + calendarDate(snapshot.observed_on) : null
  ].filter(Boolean).join(' · '), chooser),
    report?.notice ? el('p', report?.notice, 'notice') : null,
    append(el('div',undefined,'kpis'), ...tiers.map(kind => {
      const total = complete ? matched.reduce((sum,row) => sum + row[kind],0) : null;
      const delta = prior ? total - matched.reduce((sum,row) => sum + row.prior[kind],0) : null;
      return append(el('div',undefined,'kpi'), el('span',capital(kind)), el('strong',score(total)),
        delta === null ? null : el('span',(delta > 0 ? '+' : '') + delta + ' vs prior month','change'));
    })));
  const detailColumns = report?.metrics.some(row => row.mrr_actual) ?
    [['mrr_actual','iMRR'],['mrr_target','MTD target'],['mrr_pct','iMRR attainment'],
     ['led_assisted_actual','Led + Assisted MRR'],['led_assisted_pct','Led + Assisted attainment']] : [];
  const head = append(el('tr'), ...['Direct report',...detailColumns.map(([,title]) => title),
    ...tiers.map(capital),...(snapshot ? ['Capacity (30d)'] : [])].map(title => el('th',title)));
  const body = append(el('tbody'), ...members.map(member => {
    const item = metrics.get(member.id) || {};
    const details = detailColumns.map(([key]) => el('td',item[key] == null ? 'Unavailable' :
      String(item[key]) + (key.endsWith('_pct') ? '%' : '')));
    const person = append(el('th'),append(el('span',undefined,'table-member'),portrait(member),metricMemberName(member)));
    person.scope = 'row';
    const capacity = snapshot?.members[member.id];
    const capacityCell = snapshot ? el('td') : null;
    if(capacity){
      const more = append(el('details',undefined,'roster-capacity'),el('summary',capacityValue(capacity,'capacity_t30')),
        append(el('dl'),el('dt','Hex segment'),el('dd',capacity.segment || 'Unavailable'),
          ...Object.entries(capacityColumns).filter(([key]) => key !== 'capacity_t30').flatMap(([key,label]) =>
            [el('dt',label),el('dd',capacityValue(capacity,key))])));
      capacityCell.append(more);
    }else if(capacityCell)capacityCell.textContent = 'Unavailable';
    return append(el('tr'),person,...details,...tiers.map(kind => el('td',score(item[kind]))),capacityCell);
  }));
  if(members.length)panel.append(append(el('div',undefined,'table-wrap'),append(el('table'),append(el('thead'),head),body)));
  const coverage = [
    report ? report.metrics.length + ' of ' + data.members.length + ' scorecards' : '',
    snapshot ? Object.keys(snapshot.members).length + ' of ' + data.members.length + ' capacity matches' : ''
  ].filter(Boolean).join(' · ');
  if(coverage)panel.append(append(el('p',undefined,'source'),el('span',coverage)));
}
const profileTabs=WorkbenchNavigation.contributorTabs;
let profileRange='quarter';
const contributorCache=new Map();
const moneyPeriod = period => new Intl.DateTimeFormat('en-US',{month:'long',year:'numeric',timeZone:'UTC'})
  .format(new Date(period+'-01T00:00:00Z'));
function shortDate(value) {
  if (!value) return '';
  if (value.length===10) return calendarDate(value);
  return new Intl.DateTimeFormat('en-US',{dateStyle:'medium',timeStyle:'short',timeZone:zone}).format(new Date(value));
}
function profileGroup(title, description, contents) {
  return append(el('section',undefined,'card contributor-group'),el('h2',title),
    description ? el('p',description,'muted') : null,...contents);
}
function profileEvidence(title, values) {
  return values.length ? profileGroup(title,null,[append(el('ul'),...values.map(row=>
    append(el('li'),source(row.source_url,row.text))))]) : null;
}
function moreProfile(member, section, label) {
  const link=el('a',label,'contributor-text-link');
  link.href=profileURL(member,section);
  link.addEventListener('click',event=>{
    if(event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || event.button!==0) return;
    event.preventDefault();
    history.replaceState(history.state,'',link.href);
    render();
  });
  return link;
}
function helpPanel(profile) {
  return profileGroup('Where '+profile.manager.split(' ')[0]+' can help',null,
    profile.needs_help.length ? profile.needs_help.map(row=>interventionRow(row,false,panel)) :
      [el('p',profile.help_coverage==='verified' ? 'No verified manager actions are open.' :
        'No verified manager action is available in the sources checked.','muted')]);
}
function contributorMetrics(profile) {
  const sourceRows=WorkbenchCoachingProfile.contributorScorecards(profile.metrics);
  const latest=sourceRows[0]?.period || profile.metrics.capacity?.observed_on.slice(0,7);
  const [year,month]=latest ? latest.split('-').map(Number) : [0,0];
  const firstMonth=profileRange==='quarter' ? 1+Math.floor((month-1)/3)*3 : 1;
  const range=sourceRows.filter(row=>row.period>=year+'-'+String(firstMonth).padStart(2,'0') && row.period<=latest);
  const controls=append(el('div',undefined,'contributor-pipeline-controls'),...['quarter','year'].map(key=>{
    const button=el('button',key==='quarter' ? 'Quarter' : 'Year','quiet-button');
    button.type='button';button.setAttribute('aria-pressed',String(profileRange===key));
    button.addEventListener('click',()=>{profileRange=key;render();});
    return button;
  }));
  const messages=profile.metrics.messages;
  const capacityHistory=profile.metrics.capacity_history.filter(row=>row.observed_on.slice(0,7)>=year+'-'+String(firstMonth).padStart(2,'0'));
  const table=append(el('div',undefined,'contributor-score-table'),...range.map(row=>
    append(el('div',undefined,'contributor-score-row'),
      el('span',moneyPeriod(row.period)),el('span',WorkbenchCoachingProfile.contributorMoney(row.mrr_actual,row.currency)),
      el('span',row.source_basis==='hubspot_won'?(row.closed_won_count==null?'HubSpot unavailable':row.closed_won_count+' deals won'):(row.led+row.assisted)+' led/assisted wins'))));
  const won=range.flatMap(row=>row.worked_wins||[]);
  const details=won.length?append(el('details',undefined,'compact-summary'),el('summary','Won deals'),
      append(el('ul'),...won.map(row=>append(el('li'),
        source('https://app.hubspot.com/contacts/53/record/0-3/'+encodeURIComponent(row.id),row.name),
        document.createTextNode(' · '+WorkbenchCoachingProfile.contributorMoney(row.mrr)))))):null;
  return [profileGroup('Revenue by month',range.length?null:'No verified revenue is available.',[controls,table,details].filter(Boolean)),
    profile.metrics.capacity ? profileGroup('Capacity benchmark',null,[
      el('p',[Number.isFinite(profile.metrics.capacity.worked_t30) ? profile.metrics.capacity.worked_t30+' worked deals' : '',
        Number.isFinite(profile.metrics.capacity.benchmark) ? profile.metrics.capacity.benchmark+' benchmark' : ''].filter(Boolean).join(' · '),'muted'),
      capacityHistory.length>1 ? append(el('div',undefined,'contributor-score-table'),...capacityHistory.map(row=>
        append(el('div',undefined,'contributor-score-row'),el('span',shortDate(row.observed_on)),
          el('span',row.capacity_t30.toFixed(0)+'%'),el('span',Number.isFinite(row.worked_t30) ? row.worked_t30+' worked deals' : '—')))) : null
    ]) : null,
    messages ? profileGroup('Slack direct messages','Top-level messages · '+shortDate(messages.start)+' – '+shortDate(messages.end),[
      el('p',profile.manager.split(' ')[0]+' '+messages.manager_messages+' · '+profile.person.name.split(' ')[0]+' '+messages.contributor_messages),
      source(messages.source_url,'Open Slack ↗')
    ]) : null];
}
async function showContributor(id, token, section) {
  const back=el('button','← '+(history.state?.returnLabel||'Teamwork'),'quiet-button contributor-back');
  back.type='button';
  back.addEventListener('click',closeProfile);
  panel.append(back);
  const host=el('div',undefined,'contributor');
  panel.append(host);
  try {
    const cached=contributorCache.get(id);
    let profile=cached && Date.now()-cached.at<60_000 ? cached.profile : null;
    if (!profile) {
      const response=await fetch('/api/leadership/contributor?person='+encodeURIComponent(id)+viewQuery(true),{cache:'no-store'});
      if(!response.ok) throw Error('Contributor unavailable');
      profile=await response.json();
      contributorCache.set(id,{at:Date.now(),profile});
    }
    if (token!==revision) return;
    const person=profile.person;
    const banner=el('div',undefined,'workspace-profile-banner');
    const header=el('header');
    WorkbenchCoachingProfile.renderHeader(header,{...person,title:person.role,manager:profile.manager});
    const menu=append(el('nav',undefined,'metrics-secondary workspace-profile-nav'),...Object.entries(profileTabs).map(([key,label])=>{
      const link=moreProfile(id,key,label);
      link.setAttribute('aria-pressed',String(section===key));
      if(section===key)link.setAttribute('aria-current','page');
      return link;
    }));
    menu.setAttribute('aria-label','Profile views');
    const scorecard=el('div');
    const content=el('div',undefined,'contributor-content');
    if(section==='metrics'){
      WorkbenchCoachingProfile.renderContributorMetrics(scorecard,profile.metrics);
      append(content,scorecard,...contributorMetrics(profile));
      if(profile.metrics.hubspot_won?.state==='checking'){
        const sync=el('p','Checking HubSpot wins…','muted');
        content.prepend(sync);
        const timer=Date.now();
        const refresh=async()=>{
          if(token!==revision||Date.now()-timer>36_000)return;
          try{
            const response=await fetch('/api/leadership/contributor?person='+encodeURIComponent(id)+viewQuery(true),{cache:'no-store'});
            if(!response.ok)return;
            const updated=await response.json();
            if(token!==revision)return;
            if(updated.metrics.hubspot_won?.state==='checking'){
              setTimeout(refresh,2500);
              return;
            }
            contributorCache.set(id,{at:Date.now(),profile:updated});
            WorkbenchCoachingProfile.renderContributorMetrics(scorecard,updated.metrics);
            content.replaceChildren(scorecard,...contributorMetrics(updated).filter(Boolean));
          }catch(_){sync.textContent='HubSpot refresh unavailable.';}
        };
        setTimeout(refresh,2500);
      }
    }
    else {
      const {hex,...resources}=profile.resources||{};
      WorkbenchCoachingProfile.renderContributorSection(content,{...profile,resources},section);
    }
    if(section==='pipeline'){
      if(profile.needs_help.length)content.append(helpPanel(profile));
    }
    if(section==='meetings'){
      const watch=profileEvidence('What to watch',profile.evidence.watchpoints);
      if(watch)content.append(watch);
      const feedback=profileEvidence('Manager feedback',profile.evidence.feedback);
      if(feedback)content.append(feedback);
    }
    append(host,append(banner,header,menu),content);
    WorkbenchCoachingProfile.mountBanner(banner);
  } catch (_) {
    if(token===revision) host.replaceChildren(empty('This contributor profile is unavailable.'));
  }
}

function render() {
  if(!data)return;
  window.WorkbenchPilot?.init(data.mode==='verified'?'manager':null);
  const token = ++revision;
  panel.replaceChildren();
  if (data.mode === 'unavailable' && current!=='profile') {
    panel.append(empty('No verified team roster is available.'));
    return;
  }
  if (data.mode === 'sample' && current !== 'profile') {
    panel.append(el('p','Sample roster and work. No verified direct-report roster is loaded.','notice'));
  }
  const route=new URLSearchParams(location.search);
  const member=route.get('person');
  if (member && data.mode!=='sample' && data.members.some(row=>row.id===member)) {
    const requested=route.get('section')==='shared'?'meetings':route.get('section');
    showContributor(member,token,Object.hasOwn(profileTabs,requested) ? requested : 'metrics');
    return;
  }
  if (current === 'team' && teamCalendarOpen && data.team_calendar_enabled) showTeamCalendar(token);
  else if (current === 'team' || current === 'internal') showWork(current === 'internal');
  if(current==='team'&&!teamCalendarOpen&&person==='all'){
    window.WorkbenchDealSignals?.mount(panel,data.deal_signals);
    if(data.mode==='verified')window.WorkbenchPrivate?.manager(panel,'work');
  }
  if (current === 'profile') {
    const banner=el('div',undefined,'workspace-profile-banner');
    const header=el('header');
    WorkbenchCoachingProfile.renderHeader(header,data.profile);
    const nav=el('nav',undefined,'metrics-secondary workspace-profile-nav');
    nav.setAttribute('aria-label','Profile views');
    for(const [key,label] of [['metrics','Metrics'],['coaching','Coaching'],['usage','Workbench Usage']]){
      const button=el('button',label);
      button.type='button';button.id='manager-profile-'+key;
      button.setAttribute('aria-pressed',String(profileView===key));
      button.addEventListener('click',()=>{
        profileView=key;render();document.getElementById(button.id)?.focus();
      });
      nav.append(button);
    }
    panel.append(append(banner,header,nav));
    WorkbenchCoachingProfile.mountBanner(banner,{controls:true});
    if(profileView==='coaching')showCoaching(token);
    if(profileView==='metrics')showMetrics();
    if(profileView==='metrics' && data.mode==='verified')window.WorkbenchPilot?.metrics(panel,scorePerson);
    if(profileView==='usage'){
      if(data.mode==='verified')window.WorkbenchPilot?.usage(panel);
      if(window.WorkbenchAdoption){
        panel.append(usageControls,usageHost);
        window.WorkbenchAdoption.mount(usageHost,{endpoint:'/api/leadership/workbench-usage'+viewQuery(),toolbar:usageControls,renderUserTiming:window.WorkbenchRunMetrics?.mountUser});
      }else{
        const usage=el('section');panel.append(usage);WorkbenchCoachingProfile.renderUsage(usage);
      }
    }
  }
}
function selectTab(view, focus = false) {
  if(view==='coaching'||view==='metrics'){profileView=view;view='profile';}
  else if(view==='profile'&&current!==view)profileView='metrics';
  if (new URLSearchParams(location.search).has('person')) history.replaceState(null,'',profileURL());
  if (current !== view) {person = 'all'; current = view;}
  for (const tab of tabs) {
    const active = tab.dataset.view === current;
    tab.setAttribute('aria-selected',String(active));
    tab.tabIndex = active ? 0 : -1;
    if (active) {
      panel.setAttribute('aria-labelledby',tab.id);
      if (focus) tab.focus();
    }
  }
  render();
}
for (const [index,tab] of tabs.entries()) {
  tab.addEventListener('click',() => selectTab(tab.dataset.view));
  tab.addEventListener('keydown',event => {
    const delta = {ArrowLeft:-1,ArrowRight:1}[event.key];
    if (delta === undefined && !['Home','End'].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === 'Home' ? tabs[0] : event.key === 'End' ? tabs.at(-1) :
      tabs[(index + delta + tabs.length) % tabs.length];
    selectTab(next.dataset.view,true);
  });
}
function viewQuery(hasQuery = false) {
  const currentQuery = new URLSearchParams(location.search);
  const query = new URLSearchParams();
  for (const key of ['sample','manager','mode']) for (const value of currentQuery.getAll(key)) query.append(key,value);
  return query.size ? (hasQuery ? '&' : '?') + query : '';
}
(async () => {
  try {
    const response = await fetch('/api/leadership' + viewQuery(),{cache:'no-store'});
    if (!response.ok) throw Error('Pilot unavailable');
    data = await response.json();
    try {for(const id of JSON.parse(localStorage.getItem(prepStorageKey()) || '[]')) dismissedPrep.add(id);} catch (_) {}
    addEventListener('popstate',render);
    if (data.mode === 'sample') selectedMonth = data.metrics.period;
    document.getElementById('team').textContent = data.team;
    document.getElementById('mode').textContent = data.mode === 'sample' ? 'Sample · Read-only' :
      data.mode === 'preview' ? 'Verified roster · Read-only preview' : 'Direct reports · Read-only';
    if (data.source_url) document.getElementById('mode').append(' · ',source(data.source_url,'Roster'));
    renderMonth();
    render();
  } catch (_) {
    panel.replaceChildren(empty('Could not load the Workbench leadership pilot.'));
  } finally {
    panel.removeAttribute('aria-busy');
  }
})();

WorkbenchDailyRecap.install('/api/leadership/daily-recap' + viewQuery());
