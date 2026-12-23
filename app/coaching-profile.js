(function(root){
'use strict';
const doc=root.document;
const dates=new Intl.DateTimeFormat(undefined,{dateStyle:'medium'});
const bannerScenes={shore:'Sunny shore',forest:'Sunlit forest',lake:'Alpine lake'};
const bannerPreference='workbench-profile-banner';
const pipelineTime=new Intl.DateTimeFormat('en-US',{dateStyle:'medium',timeStyle:'short',timeZone:'America/New_York'});
const pipelineHealthLabels={green:'Green',yellow:'Yellow',red:'Red'};
// See branding/pipeline-landscapes/CREDITS.md for the photograph licenses.
const pipelineFallbackScenes=[
 'moraine-lake','anza-borrego','catoctin-mountain','zabriskie-point','donner-lake',
 'monument-valley','hubbard-glacier','yosemite-glacier-point','grand-canyon','bryce-canyon',
 'joshua-tree','antelope-canyon','maroon-bells','mcway-falls','lake-mcclure',
 'eagle-river','tetlin-refuge','quinault-rain-forest','sawtooth-valley','great-sand-dunes',
 'schwabacher-landing',
];
let profileActions, profileArrows, scene;
function element(tag,text,className){
 const node=doc.createElement(tag);
 if(text)node.textContent=text;
 if(className)node.className=className;
 return node;
}
function link(url,label){
 if(!url)return '';
 try{if(new URL(url).protocol!=='https:')return '';}catch{return '';}
 const anchor=element('a',label+' ↗');
 anchor.href=url;
 anchor.target='_blank';
 anchor.rel='noopener noreferrer';
 return anchor;
}
function section(title,entries,empty){
 const group=element('section',null,'shared-profile-section');
 group.append(element('h3',title));
 if(entries.length){
  const list=element('ul',null,'shared-profile-list');
  list.append(...entries);
  group.append(list);
 }else group.append(element('p',empty,'shared-profile-muted'));
 return group;
}
function item(label,detail,links=[]){
 const row=element('li');
 row.append(element('strong',label));
 if(detail)row.append(element('p',detail));
 const sources=links.filter(Boolean);
 if(sources.length){
  const footer=element('div',null,'shared-profile-links');
  footer.append(...sources);
  row.append(footer);
 }
 return row;
}
function timestamp(seconds){
 const minutes=Math.floor(seconds/60);
 return minutes+':'+String(seconds%60).padStart(2,'0');
}
function renderHeader(host,profile,members=[]){
 const name=profile?.name||'My profile';
 const initial=element('span',profile?.name?.split(/\s+/).slice(0,2).map(word=>word[0]).join('')||'·','workspace-profile-initial');
 initial.setAttribute('aria-hidden','true');
 const portrait=element('span',null,'workspace-profile-portrait');portrait.append(initial);
 if(profile?.avatar_url){
  const image=element('img');image.alt='';image.referrerPolicy='no-referrer';
  image.addEventListener('error',()=>image.remove(),{once:true});image.src=profile.avatar_url;portrait.append(image);
 }
 const identity=element('div',null,'workspace-profile-identity');
 identity.append(element('h2',name));
 if(profile?.title)identity.append(element('p',profile.title));
 if(profile?.manager)identity.append(element('p','Manager · '+profile.manager));
 host.classList.add('workspace-profile-header');
 host.replaceChildren(portrait,identity);
 if(members.length){
  const roster=element('div',null,'workspace-profile-roster');
  roster.append(element('strong','Direct reports · '+members.length));
  const people=element('div',null,'workspace-profile-people');
  for(const member of members){const person=element('span',member.name);people.append(person);}
  roster.append(people);host.append(roster);
 }
}
function savedScene(){
 try {
  const value=root.localStorage.getItem(bannerPreference);
  if(Object.hasOwn(bannerScenes,value))return value;
 }catch{}
 return 'shore';
}
function applyScene(value){
 scene=value;
 for(const banner of doc.querySelectorAll('.workspace-profile-banner'))banner.dataset.scene=value;
 for(const control of doc.querySelectorAll('[data-banner-choice]')){
  control.setAttribute('aria-pressed',String(control.dataset.bannerChoice===value));
 }
}
function chooseScene(value){
 try{root.localStorage.setItem(bannerPreference,value);}catch{}
 applyScene(value);
}
function sceneChoices(){
 const choices=element('div',null,'profile-banner-choices');
 choices.setAttribute('role','group');
 choices.setAttribute('aria-label','Profile background');
 for(const [value,name] of Object.entries(bannerScenes)){
  const choice=element('button',null,'profile-banner-choice');
  choice.type='button';choice.dataset.bannerChoice=value;
  choice.setAttribute('aria-pressed',String((scene||savedScene())===value));
  const preview=element('span',null,'profile-banner-swatch');
  preview.dataset.scene=value;preview.setAttribute('aria-hidden','true');
  choice.append(preview,element('span',name));
  choice.addEventListener('click',()=>chooseScene(value));
  choices.append(choice);
 }
 return choices;
}
function installProfileActions(){
 if(profileActions)return profileActions;
 const gear=doc.getElementById('settings-toggle');
 if(!gear)return null;
 const actions=element('div',null,'workspace-profile-actions');
 const buttons=element('div',null,'workspace-profile-tools');
 const carousel=element('div',null,'workspace-banner-arrows');
 carousel.setAttribute('role','group');carousel.setAttribute('aria-label','Cycle profile backgrounds');
 const keys=Object.keys(bannerScenes);
 for(const [direction,label,path] of [[-1,'Previous background','m12 4-5 5 5 5'],[1,'Next background','m7 4 5 5-5 5']]){
  const control=element('button');
  control.type='button';control.title=label;control.setAttribute('aria-label',label);
  control.innerHTML='<svg viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+path+'"/></svg>';
  control.addEventListener('click',()=>{
   const current=keys.indexOf(scene||savedScene());
   chooseScene(keys[(current+direction+keys.length)%keys.length]);
  });
  carousel.append(control);
 }
 profileActions=actions;
 profileArrows=carousel;
 actions.append(buttons,gear,carousel);
 const appearance=doc.getElementById('appearance-settings')||doc.getElementById('manager-appearance');
 if(appearance){
  const settings=element('section',null,'appearance-section profile-banner-settings');
  settings.append(element('h3','Profile background'),sceneChoices());
  appearance.after(settings);
 }
 return actions;
}
function mountBanner(banner,{controls=false}={}){
 banner.dataset.scene=scene||savedScene();
 if(controls){
  const actions=installProfileActions();
  if(actions){
   banner.prepend(actions);
   const nav=banner.querySelector('.workspace-profile-nav');
   if(nav&&profileArrows&&!nav.parentElement.classList.contains('workspace-profile-navigation')){
    const navigation=element('div',null,'workspace-profile-navigation');
    nav.before(navigation);
    navigation.append(profileArrows,nav);
   }
  }
 }
}
function render(host,profile,{showHeader=true}={}){
 host.classList.add('shared-coaching-profile');
 const header=element('header');
 header.append(element('h2',profile?.name||'My profile'));
 header.append(element('p',profile?.manager?'Shared with '+profile.manager:'Shared coaching record','shared-profile-muted'));
 const notes=(profile?.history||[]).map(row=>item(dates.format(new Date(row.at)),row.summary,
  [link(row.source_url,'Open calendar event'),link(row.summary_url,'Open notes')]));
 const commitments=(profile?.commitments||[]).map(row=>item(row.text,
  [row.owner,row.status==='Owner status unavailable'?'Completion unverified':row.status].filter(Boolean).join(' · '),
  [link(row.source_url,'Source'),link(row.completion_url,'Completion')]));
 const goals=(profile?.goals||[]).map(row=>item(row.text,null,[link(row.source_url,'Open goal')]));
 const highlights=(profile?.highlights||[]).map(row=>item(row.title,row.point,[
  ...row.moments.map(moment=>link(moment.source_url,(moment.provider||'Recording')+' · '+timestamp(moment.offset_seconds))),
  link(row.call_url,'Open call')]));
 const grid=element('div',null,'shared-profile-groups');
 grid.append(section('Shared 1:1 notes',notes,'No verified shared 1:1 notes yet.'),
  section('Commitments',commitments,'No verified shared commitments yet.'),
  section('QCI goals',goals,'No verified shared QCI goals yet.'),
  section('Highlights',highlights,'No verified shared highlights yet.'));
 host.replaceChildren(...(showHeader?[header,grid]:[grid]));
}
function contributorScorecards(metrics){
 const hex=metrics.scorecards||[];
 const won=metrics.hubspot_won||{};
 const rows=new Map(hex.map(row=>[row.period,row]));
 if(won.current_month&&!won.months?.[won.current_month]){
  const month=won.current_month;
  rows.set(month,{...rows.get(month),period:month,mrr_actual:null,closed_won_count:null,source_basis:'hubspot_won'});
 }
 for(const [period,row] of Object.entries(won.months||{})){
  rows.set(period,{...rows.get(period),period,mrr_actual:row.actual,currency:row.currency,
                   closed_won_count:row.deals.length,source_basis:'hubspot_won',worked_wins:row.deals});
 }
 return [...rows.values()].sort((left,right)=>right.period.localeCompare(left.period));
}
function contributorMoney(amount,currency='USD'){
 return typeof amount==='number'&&/^[A-Z]{3}$/.test(currency||'')?
  new Intl.NumberFormat('en-US',{style:'currency',currency,maximumFractionDigits:2}).format(amount):amount??'—';
}
function renderContributorMetrics(host,metrics={}){
 const month=contributorScorecards(metrics)[0];
 const activity=metrics.activity;
 const cap=metrics.capacity;
 const period=monthLabel(month?.period);
 const revenue=contributorMoney(month?.mrr_actual,month?.currency);
 const counts=[month?.led,month?.assisted,month?.supported];
 const metricsGrid=element('dl',null,'workspace-profile-scorecard');
 for(const [title,value,basis] of [
  ['Customer calls',activity?.customer_calls??month?.customer_calls,monthLabel(activity?.customer_calls!=null?activity.period:month?.period)],
  ['Roadblocks',activity?.roadblocks??month?.roadblocks,monthLabel(activity?.roadblocks!=null?activity.period:month?.period)],
  ['Deals won',month?.source_basis==='hubspot_won'?month.closed_won_count:counts.every(Number.isInteger)?counts.reduce((total,count)=>total+count,0):null,period],
  ['Influenced MRR',revenue==='—'?null:revenue,period],
  ['Capacity (30 days)',Number.isFinite(cap?.capacity_t30)?cap.capacity_t30.toFixed(1)+'%':null,cap?.observed_on||'Hex unavailable'],
 ]){
  const metric=element('div');
  metric.append(element('dt',title),element('dd',String(value??'—')),element('small',value!=null?basis:'Unavailable'));
  metricsGrid.append(metric);
 }
 host.replaceChildren(metricsGrid);
}
function monthLabel(period){
 return /^\d{4}-(0[1-9]|1[0-2])$/.test(period||'')?
  new Intl.DateTimeFormat('en-US',{month:'short',year:'numeric',timeZone:'UTC'}).format(new Date(period+'-01T00:00:00Z')):'';
}
function meetingItems(history){
 return history.map(row=>{
  const meeting=item(dates.format(new Date(row.at)),row.summary||'Discussion summary unavailable.',
   [link(row.source_url,'Calendar'),link(row.summary_url,'Discussion source')]);
  if(row.summary_proof?.length){
   const excerpts=element('details');
   const list=element('ul');
   list.append(...row.summary_proof.map(proof=>element('li',`${proof.offset} · ${proof.speaker} · ${proof.text}`)));
   excerpts.append(element('summary','Transcript excerpts'),list);
   meeting.append(excerpts);
  }
  return meeting;
 });
}
const pipelineDisclosure=new Map(), dealDisclosure=new Set(), pipelineFilters=new Map(), pipelineSlides=new Map();
doc.addEventListener('pointerdown',event=>{
 for(const menu of doc.querySelectorAll('.pipeline-slack-options[open]')){
  if(!menu.contains(event.target))menu.open=false;
 }
});
const pipelineDay=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/New_York',dateStyle:'short'});
const pipelineIcons={
 slack:'/branding/slack-icon.svg',
 trumpet:'/branding/trumpet-icon.png',
 hubspot:'/branding/hubspot-sprocket.svg',
};
const resourceGlyphs={
 gong:'<path d="M4 8v8m4-12v16m4-14v12m4-14v16m4-12v8"/>',
 sheet:'<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M7 9h10M7 13h10M7 17h10m-5-8v8"/>',
 doc:'<path d="M5 3h9l5 5v13H5zM14 3v5h5M8 12h8m-8 4h8"/>',
 settings:'<path d="M4 6h16M4 12h16M4 18h16M8 4v4m8 2v4m-6 2v4"/>',
};
function pipelineResourceLabel(control,label,key){
 const symbol=element('span',null,'pipeline-resource-symbol');
 symbol.setAttribute('aria-hidden','true');
 if(pipelineIcons[key]){
  const icon=element('img');icon.alt='';icon.src=pipelineIcons[key];symbol.append(icon);
 }else if(resourceGlyphs[key]){
  symbol.dataset.resourceIcon=key;
  symbol.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'+resourceGlyphs[key]+'</svg>';
 }
 control.replaceChildren(symbol,element('span',label));
 return control;
}
const pipelineResources={internal:{name:'Internal Slack',icon:'slack'},partner:{name:'Partner Slack',icon:'slack'},trumpet:{name:'Trumpet',icon:'trumpet'}};
function pipelineResourceTray(row,room){
 const legacy=row.slack_url!==row.internal_slack_url&&row.slack_url!==row.partner_slack_url?row.slack_url:null;
 const menu=element('details',null,'pipeline-slack-options pipeline-resource-tray');
 const toggle=element('summary',null,'pipeline-shortcut pipeline-resource-toggle');
 toggle.setAttribute('aria-label','Deal resources for '+(row.company_name||row.name));
 toggle.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="m3 7 9-4 9 4-9 4-9-4Zm0 5 9 4 9-4M3 17l9 4 9-4"/></svg>';
 const options=element('div',null,'pipeline-slack-links pipeline-shortcuts');
 menu.append(toggle,options);
 function draw(){
  const routes=[['internal',row.internal_slack_url]];
  if(row.partner||row.partner_slack_url)routes.push(['partner',row.partner_slack_url]);
  const roomUrl=row.room_url||room?.room_url;
  if(roomUrl)routes.push(['trumpet',roomUrl]);
  for(const entry of [...options.children])if(!entry.classList.contains('pipeline-ask'))entry.remove();
  for(const [kind,url] of routes){
   const {name,icon}=pipelineResources[kind];
   const existing=link(url,name);
   if(existing){
    existing.addEventListener('click',()=>{menu.open=false;});
    options.append(pipelineResourceLabel(existing,name,icon));
   }
  }
  if(legacy){
   const existing=link(legacy,'Linked Slack');
   if(existing)options.append(pipelineResourceLabel(existing,'Linked Slack', 'slack'));
  }
  const gong=link(row.gong_url,'Latest recording in Gong');
  if(gong)options.append(pipelineResourceLabel(gong,'Latest recording in Gong','gong'));
  for(const resource of row.resource_links||[]){
   const destination=link(resource.url,resource.label);
   if(destination)options.append(pipelineResourceLabel(destination,resource.label,resource.url.includes('/spreadsheets/')?'sheet':'doc'));
  }
  const crm=link(row.url,'Open in HubSpot');
  if(crm)options.append(pipelineResourceLabel(crm,'Open in HubSpot','hubspot'));
 }
 menu.addEventListener('focusout',event=>{
  if(event.relatedTarget&&!menu.contains(event.relatedTarget))menu.open=false;
 });
 menu.addEventListener('keydown',event=>{
  if(event.key==='Escape'&&menu.open){event.stopPropagation();menu.open=false;toggle.focus();}
 });
 draw();
 return menu;
}
function dealAmount(row,wholeDollars=false){
 if(!Number.isFinite(row.amount)||!row.currency)return '';
 try{
  const priced=Number(row.amount.toFixed(2));
  const amount=wholeDollars?Math.ceil(priced):priced;
  const digits=Number.isInteger(amount)?0:2;
  return new Intl.NumberFormat(undefined,{style:'currency',currency:row.currency,minimumFractionDigits:digits,maximumFractionDigits:digits}).format(amount);
 }
 catch{return '';}
}
function compareDeals(a,b,useHome){
 const one=useHome?a.home_amount:a.amount;
 const two=useHome?b.home_amount:b.amount;
 const order=(Number.isFinite(two)?two:-Infinity)-(Number.isFinite(one)?one:-Infinity);
 return order||a.name.localeCompare(b.name);
}
function dealNote(label,detail,url){
 const note=element('div',null,'pipeline-note');
 const text=link(url,detail);
 if(text)text.textContent=detail;
 note.append(element('span',label,'pipeline-note-label'),text||element('span',detail));
 return note;
}
const pipelineMeetingTime=new Intl.DateTimeFormat('en-US',{
 timeZone:'America/New_York',month:'short',day:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short',
});
function pipelineNextAction(row){
 const meeting=row.next_meeting;
 const scheduled=Date.parse(meeting?.starts_at||'')>Date.now();
 const note=element('span',null,'pipeline-next-action');
 if(scheduled){
  const text=meeting.label+' · '+pipelineMeetingTime.format(new Date(meeting.starts_at));
  const detail=[meeting.title,text].filter(Boolean).join(' · ');
  const anchor=link(meeting.source_url,text);
  if(anchor){anchor.textContent=text;anchor.title=detail;note.append(anchor);}
  else note.textContent=text;
 }else if(row.sales_next_step_headline){
  note.append(element('strong','Next · '),doc.createTextNode(row.sales_next_step_headline));
  note.title=row.sales_next_step_headline;
 }else return null;
 return note;
}
function pipelineDate(value){
 const date=new Date(value+'T12:00:00');
 return Number.isNaN(date.getTime())?'':dates.format(date);
}

function pipelineInsights(row,today){
 const insights=[];
 const forecast=row.workbench_forecast;
 const crm=forecast?.crm_amount;
 const basis={monthly:'per month',annual:'per year',contract:'contract total'};
 const amount=dealAmount(row);
 const estimate=forecast&&dealAmount(forecast);
 if(amount&&estimate&&forecast.context_url&&forecast.currency===row.currency&&basis[forecast.basis]){
  const delta=Math.round((forecast.amount-row.amount)*100)/100;
  const material=delta!==0&&Math.abs(delta)>=Math.abs(row.amount)*.1;
  const crmRecord=crm?.source_url?.split(/[?#]/)[0];
  const matches=crmRecord&&crmRecord===row.url?.split(/[?#]/)[0]&&crm.amount===row.amount&&crm.currency===row.currency;
  const currentBasis=matches?crm.basis:null;
  const priced=estimate+' '+basis[forecast.basis];
  if(currentBasis===forecast.basis&&material){
   const gap=dealAmount({amount:Math.abs(delta),currency:row.currency});
   insights.push({
    title:'Scoped price is '+gap+' '+(delta<0?'below':'above')+' HubSpot',
    evidence:'HubSpot shows '+amount+' and the priced scope comes to '+priced+'.',
    action:'Confirm the current quote and which amount belongs in the forecast.',
    links:[link(row.url,'HubSpot deal'),link(forecast.context_url,'Pricing evidence')],
   });
  }else if(currentBasis!==forecast.basis&&(material||currentBasis)){
   insights.push({
    title:'Check whether both amounts use the same terms',
    evidence:'HubSpot shows '+amount+(currentBasis?' '+basis[currentBasis]:'')+'. The priced scope comes to '+priced+'.',
    action:'Confirm the billing period and included products before adjusting the forecast.',
    links:[link(row.url,'HubSpot deal'),link(forecast.context_url,'Pricing evidence')],
   });
  }
 }

 const recorded=pipelineDate(row.close_date);
 const forecastClose=row.workbench_close;
 const start=forecastClose?.start_on;
 const end=forecastClose?.end_on||start;
 const asMonth=forecastClose?.precision==='month';
 const monthLabel=new Intl.DateTimeFormat('en-US',{month:'long',year:'numeric',timeZone:'UTC'});
 const closeLabel=value=>asMonth?monthLabel.format(new Date(value+'T00:00:00Z')):pipelineDate(value);
 const pastWindow=forecastClose?.kind==='estimate'&&(asMonth?row.close_date?.slice(0,7)>end?.slice(0,7):row.close_date>end);
 if(recorded&&pipelineDate(start)&&forecastClose.source_url&&(row.close_date<start||pastWindow)){
  const first=closeLabel(start), last=closeLabel(end);
  const expected=forecastClose.kind==='earliest'?'Earliest supported timing is '+first:
   'Workbench estimates '+(first===last?first:first+' through '+last);
  insights.push({
   title:pastWindow?'CRM close is after the estimated window':'CRM close is earlier than the evidence supports',
   evidence:'HubSpot shows '+recorded+'. '+expected+'. '+forecastClose.reason,
   action:'Confirm the next buyer milestone and reconcile the close date.',
   links:[link(row.url,'HubSpot deal'),link(forecastClose.source_url,'Timing evidence')],
  });
 }else if(recorded){
  const demo=(row.scheduled_meetings||[row.next_meeting]).find(meeting=>
   meeting?.label==='Demo'&&meeting.source_url&&timelineDay(meeting.starts_at)>row.close_date&&timelineDay(meeting.starts_at)>=today);
  if(demo){
   insights.push({
    title:'The customer demo is after the CRM close date',
    evidence:'HubSpot shows '+recorded+'. Calendar has the demo on '+pipelineDate(timelineDay(demo.starts_at))+'.',
    action:'Confirm whether the demo is required before signature and adjust the forecast if needed.',
    links:[link(row.url,'HubSpot deal'),link(demo.source_url,'Scheduled demo')],
   });
  }
 }

 const friction=row.tech_win_friction;
 const daysFromToday=value=>(Date.parse(value)-Date.parse(today))/86400000;
 const daysToClose=daysFromToday(row.close_date);
 const daysSinceFriction=-daysFromToday(friction?.source_date);
 if(row.tech_win!=='Yes'&&friction?.summary&&daysToClose>=0&&daysToClose<=14&&daysSinceFriction>=0&&daysSinceFriction<=14){
  insights.push({
   title:'An unresolved technical issue is approaching the close date',
   evidence:'The close date is '+recorded+'. '+friction.summary,
   action:'Confirm whether it gates signature and agree who owns the proof.',
   links:[link(friction.source_url||row.url,'Deal evidence')],
  });
 }
 return insights;
}

function pipelineReview(row,today,timeline,stale){
 const review=element('div',null,'pipeline-notes');
 const carousel=element('div',null,'pipeline-carousel');
 const copy=element('p');
 const panel=element('section',null,'pipeline-slide');
 const baseline=pipelineDate(row.weekly_baseline_on);
 const note=row.se_update||row.tech_win_friction||row.last_reported_friction;
 const noteDate=note?.source_date?pipelineDate(note.source_date):'';
 const sourceLabel=note?.source_label||'SE note';
 const withoutUpdatePrefix=value=>value?.replace(/^(?:SE\s+)?update\s*:\s*(\p{L})?/iu,(_,first)=>first?.toLocaleUpperCase()||'');
 const noteCopy=withoutUpdatePrefix(note?.summary);
 const friction=withoutUpdatePrefix(row.tech_win_friction?.summary||row.last_reported_friction?.summary);
 const techWin=row.tech_win==='Yes'?'Tech Win recorded':row.tech_win?'Tech Win · '+row.tech_win:'';
 const week={
  label:'Past week',
  copy:row.weekly_change||(baseline?'No change captured since '+baseline+'.':'This snapshot has no earlier review to compare.'),
  links:[link(row.weekly_change_url,'Review evidence')],
 };
 const se={
  label:'SE update',status:row.tech_win?techWin:'',
  copy:noteCopy||(row.tech_win==='Yes'?'Review the customer’s remaining commercial steps.':'Confirm the next technical milestone with the deal team.'),
  links:[link(note?.source_url,noteDate?sourceLabel+' · '+noteDate:sourceLabel)],
  footnote:row.se_update&&friction&&friction!==noteCopy?friction:noteDate&&!note?.source_url?sourceLabel+' · '+noteDate:'',
 };
 const sales={
  label:'Sales update',
  copy:[row.sales_feedback||row.sales_next_step_headline||'Confirm who owns the next commercial step.',row.sales_risk].filter(Boolean).join(' · '),
  links:[link(row.sales_feedback_url,'Sales feedback'),row.sales_next_step?link(row.url,'HubSpot next step'):null],
 };
 const update=element('div',null,'pipeline-update-grid');
 for(const {label,status,copy,links,footnote} of [week,se,sales]){
  const section=element('section',null,'pipeline-update-section');
  section.append(element('h4',label));
  if(status)section.append(element('span',status,'pipeline-update-status'));
  section.append(element('p',copy));
  const sources=[footnote?element('span',footnote):null,...links].filter(Boolean);
  if(sources.length){
   const details=element('div',null,'pipeline-slide-links');
   details.append(...sources);section.append(details);
  }
  update.append(section);
 }
 const insight=stale?null:pipelineInsights(row,today)[0];
 if(insight){
  const item=element('section',null,'pipeline-insight');
  item.append(element('h4',insight.title),element('p',insight.evidence),element('p',insight.action,'pipeline-insight-action'));
  const sources=insight.links.filter(Boolean);
  if(sources.length){
   const references=element('div',null,'pipeline-slide-links');
   references.append(...sources);item.append(references);
  }
  update.append(item);
 }
 const volume=row.call_volume;
 const callTypes=Number.isInteger(volume?.total)&&volume.total>0?pipelineCallTypes(volume):[];
 const calls=callTypes.length?element('details',null,'pipeline-activity-calls'):null;
 if(calls){
  const stats=element('dl',null,'pipeline-slide-stats');
  for(const {label,count} of callTypes){
   const entry=element('div');
   entry.append(element('dt',label),element('dd',String(count)));
   stats.append(entry);
  }
  calls.append(element('summary','Call breakdown'),stats);
 }
 const emailCount=(row.timeline_emails||[]).length;
 const activitySummary=calls||emailCount?element('div',null,'pipeline-activity-summary'):null;
 if(calls)activitySummary.append(calls);
 if(emailCount)activitySummary.append(element('span',emailCount+(emailCount===1?' email':' emails')));
 const team=pipelineDealTeam(row);
 const slides=[
  {id:'update',tab:'Update'},
  {id:'activity',tab:'Activity',copy:timeline?'':'No timeline activity recorded yet.'},
  {id:'team',tab:'Deal team'},
 ];
 const controls=element('div',null,'pipeline-carousel-controls');
 const tabs=element('div',null,'pipeline-carousel-tabs');
 tabs.setAttribute('role','tablist');
 tabs.setAttribute('aria-label','Review topics for '+row.name);
 const previous=element('button','‹','pipeline-carousel-arrow');
 const following=element('button','›','pipeline-carousel-arrow');
 for(const [button,label] of [[previous,'Previous review topic'],[following,'Next review topic']]){
  button.type='button';button.setAttribute('aria-label',label);button.title=label;
 }
 const id='pipeline-slides-'+row.id;
 panel.id=id;panel.setAttribute('role','tabpanel');panel.tabIndex=0;
 const options=slides.map((slide,index)=>{
  const tab=element('button',slide.tab);
  tab.type='button';tab.id=id+'-'+slide.id;tab.setAttribute('role','tab');tab.setAttribute('aria-controls',id);
  tab.addEventListener('click',()=>activate(index));
  tab.addEventListener('keydown',event=>{
   const step=event.key==='ArrowRight'?1:event.key==='ArrowLeft'?-1:0;
   const target=event.key==='Home'?0:event.key==='End'?slides.length-1:step?(index+step+slides.length)%slides.length:null;
   if(target===null)return;
   event.preventDefault();activate(target);options[target].focus();
  });
  return tab;
 });
 let selected=0, gesture;
 function activate(index,direction=0){
  selected=(index+slides.length)%slides.length;
  const slide=slides[selected];
  pipelineSlides.set(String(row.id),slide.id);
  for(let position=0;position<options.length;position+=1){
   options[position].setAttribute('aria-selected',String(position===selected));
   options[position].tabIndex=position===selected?0:-1;
  }
  panel.dataset.topic=slide.id;
  panel.setAttribute('aria-labelledby',options[selected].id);
  copy.textContent=slide.copy||'';copy.hidden=!slide.copy;
  update.hidden=slide.id!=='update';
  if(timeline)timeline.hidden=slide.id!=='activity';
  team.hidden=slide.id!=='team';
  if(activitySummary)activitySummary.hidden=slide.id!=='activity';
  if(direction&&!root.matchMedia('(prefers-reduced-motion: reduce)').matches){
   for(const motion of panel.getAnimations())motion.cancel();
   panel.animate([{transform:'translateX('+(direction*24)+'px)',opacity:.45},
    {transform:'translateX(0)',opacity:1}],{duration:180,easing:'ease-out'});
  }
 }
 previous.addEventListener('click',()=>activate(selected-1,-1));
 following.addEventListener('click',()=>activate(selected+1,1));
 panel.addEventListener('pointerdown',event=>{
  if(event.isPrimary&&event.button===0&&!event.target.closest('a,button')){
   gesture={id:event.pointerId,x:event.clientX,y:event.clientY};
  }
 });
 panel.addEventListener('pointerup',event=>{
  if(gesture?.id!==event.pointerId)return;
  const dx=event.clientX-gesture.x,dy=event.clientY-gesture.y;
  gesture=null;
  if(Math.abs(dx)>48&&Math.abs(dx)>Math.abs(dy)*1.5){
   const direction=dx<0?1:-1;
   activate(selected+direction,direction);
  }
 });
 panel.addEventListener('pointercancel',()=>{gesture=null;});
 tabs.append(...options);
 controls.append(tabs,previous,following);
 panel.append(update,team,copy);
 if(timeline)panel.append(timeline);
 if(activitySummary)panel.append(activitySummary);
 carousel.append(controls,panel);
 const initial=pipelineSlides.get(String(row.id));
 activate(Math.max(0,slides.findIndex(slide=>slide.id===initial)));
 review.append(carousel);
 if(row.slack_url&&![row.internal_slack_url,row.partner_slack_url].includes(row.slack_url)){
  const unclassified=link(row.slack_url,'Slack channel · audience unverified');
  if(unclassified)review.append(unclassified);
 }
 return review;
}
const pipelineCallGroups={internal:'Internal',external:'Customer',partner:'Partner',unclassified:'Type unrecorded'};
function pipelineCallTypes(volume){
 const types=[];
 for(const [group,heading] of Object.entries(pipelineCallGroups)){
  if(!volume[group])continue;
  const exact=(volume.types||[]).filter(type=>type.group===group);
  if(!exact.length){types.push({label:heading,count:volume[group]});continue;}
  for(const type of exact){
   const label=type.label.replace(/^(Internal|External|Discovery|Solution Considerations|Business Considerations) - /,'');
   types.push({label:label===heading?label:heading+' · '+label,count:type.count});
  }
 }
 return types;
}
function pipelineCallVolume(volume){
 if(!volume||!Number.isInteger(volume.total)||volume.total<1)return null;
 const groups=Object.entries(pipelineCallGroups)
  .filter(([key])=>Number.isInteger(volume[key])&&volume[key]>0);
 if(!groups.length)return null;
 const button=element('button',null,'pipeline-call-volume');
 button.type='button';
 const total=element('span',null,'pipeline-call-total');
 const receiver=element('span',null,'pipeline-call-icon');
 receiver.setAttribute('aria-hidden','true');
 receiver.innerHTML='<svg viewBox="0 0 24 12" width="17" height="9" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M2 7.2a14 14 0 0 1 20 0l-2 2.4-4.3-1V6a12 12 0 0 0-7.4 0v2.6l-4.3 1Z"/></svg>';
 const circle=element('span',null,'pipeline-call-circle');
 let angle=0;
 const wedges=groups.map(([key])=>{
  const start=angle;
  angle+=volume[key]/volume.total*360;
  return 'var(--calls-'+key+') '+start+'deg '+angle+'deg';
 });
 circle.style.setProperty('--call-ring','conic-gradient('+wedges.join(',')+')');
 circle.append(element('strong',String(volume.total)),receiver);
 total.append(circle);
 const breakdown=element('span',null,'pipeline-call-breakdown');
 const legend=element('span',null,'pipeline-call-legend');
 for(const [key,name] of groups){
  const item=element('span');item.dataset.callGroup=key;
  item.append(element('strong',String(volume[key])),doc.createTextNode(' '+(key==='unclassified'?'unrecorded':name.toLowerCase())));
  legend.append(item);
 }
 breakdown.append(receiver.cloneNode(true),legend);
 const totalLabel=volume.total+' confirmed PreSales '+(volume.total===1?'call':'calls');
 const breakdownLabel=groups.map(([key,name])=>volume[key]+' '+name.toLowerCase()).join(', ');
 let expanded=false;
 function show(){
  breakdown.hidden=!expanded;
  button.setAttribute('aria-pressed',String(expanded));
  button.setAttribute('aria-label',(expanded?breakdownLabel:totalLabel)+(expanded?'. Show total':'. Show breakdown'));
 }
 button.append(total,breakdown);
 button.addEventListener('click',()=>{expanded=!expanded;show();});
 if(volume.unattributed>0){
  button.title=volume.unattributed+' '+(volume.unattributed===1?'call lacks':'calls lack')+' owner attribution.';
 }
 show();
 return button;
}
function pipelineHint(node,text){
 node.dataset.pipelineHint=text;
}
function pipelineStageRail(stage){
 if(!stageRailAvailable(stage))return null;
 const rail=element('div',null,'pipeline-stage-rail');
 rail.setAttribute('role','group');
 rail.setAttribute('aria-label','HubSpot deal stage');
 const entered=Date.parse(stage.entered_at);
 const days=Number.isFinite(entered)?Math.max(0,Math.floor((Date.now()-entered)/86400000)):null;
 const segments=[];
 stage.labels.forEach((label,index)=>{
  const active=index===stage.current;
  const segment=element('span',null,'pipeline-stage-segment');
  segment.dataset.step=active?'current':index<stage.current?'previous':'upcoming';
  const hint=active?label+(days===null?'':days===0?' · Entered today':' · '+days+(days===1?' day':' days')+' in stage'):label;
  segment.setAttribute('role','img');
  segment.setAttribute('aria-label',active?'Current stage: '+hint:hint);
  segment.tabIndex=active?0:-1;
  pipelineHint(segment,hint);
  segments.push(segment);rail.append(segment);
  segment.addEventListener('keydown',event=>{
   const direction=event.key==='ArrowRight'?1:event.key==='ArrowLeft'?-1:0;
   const next=event.key==='Home'?0:event.key==='End'?segments.length-1:
    direction?(index+direction+segments.length)%segments.length:null;
   if(next===null)return;
   event.preventDefault();
   for(const [position,item] of segments.entries())item.tabIndex=position===next?0:-1;
   segments[next].focus();
  });
 });
 return rail;
}
const timelineKinds={opened:'Opportunity opened',assigned:'SE assigned',stage:'Stage entered',external:'Customer call',
 internal:'Internal call',partner:'Partner call',unclassified:'Call',email:'Customer email',slack:'Slack messages',scheduled:'Scheduled',today:'Today',close:'Close timing'};
const timelineCallKinds=new Set(['external','internal','partner','unclassified']);
const timelineEmailTime=new Intl.DateTimeFormat('en-US',{hour:'numeric',minute:'2-digit',timeZone:'America/New_York',timeZoneName:'short'});
function timelineDay(value){
 if(typeof value!=='string')return '';
 if(/^\d{4}-\d{2}-\d{2}$/.test(value))return pipelineDate(value)?value:'';
 return Number.isFinite(Date.parse(value))?pipelineDay.format(new Date(value)):'';
}
function pipelineTimelineScale(days,today){
 const time=day=>Date.parse(day+'T00:00:00Z');
 const first=time(days[0][0]);
 const lastDay=days.at(-1)[0];
 const duration=Math.max(1,time(lastDay)-first);
 const [lastScheduled]=days.findLast(([day,items])=>day>today&&items.some(item=>item.kind==='scheduled'))||[today];
 const anchor=time(lastScheduled)-first;
 const remaining=duration-anchor;
 const gapDays=Math.round(remaining/86400000);
 const compressed=anchor>0&&gapDays>28&&remaining/duration>.3;
 const percent=day=>{
  const offset=time(day)-first;
  if(!compressed)return 100*offset/duration;
  return offset<=anchor?70*offset/anchor:70+30*(offset-anchor)/remaining;
 };
 return {percent,breakDay:compressed?lastScheduled:null,gapDays};
}
function pipelineTimeline(row,ageLabel,engineer){
 const today=pipelineDay.format(new Date());
 const stage=row.deal_stage;
 const events=new Map();
 function add(at,kind,label,url,detail,activity=0){
  const day=timelineDay(at);
  if(!day)return;
  if(!events.has(day))events.set(day,[]);
  events.get(day).push({kind,label,url,detail,activity});
 }
 add(row.opened_date,'opened','Opportunity opened',row.url);
 add(row.se_assigned_on,'assigned','Solutions engineer assigned',row.url,engineer?.name);
 const stageDay=timelineDay(stage?.entered_at);
 if(stage?.labels?.[stage.current])add(stageDay,'stage','Entered '+stage.labels[stage.current],row.url);
 for(const call of row.call_timeline||[]){
  const day=timelineDay(call.day||call.at);
  if(!day||day>today)continue;
  const group=['external','internal','partner'].includes(call.group)?call.group:'unclassified';
  add(day,group,timelineKinds[group],call.url,[call.label,call.provider].filter(Boolean).join(' · '),1);
 }
 for(const email of row.timeline_emails||[]){
  const day=timelineDay(email.at);
  if(!day||day>today||!['inbound','outbound'].includes(email.direction))continue;
  const label=email.customer===false?(email.direction==='inbound'?'Email received':'Email sent'):
   (email.direction==='inbound'?'Email from customer':'Email to customer');
  const provider=email.provider==='gmail'?'Gmail':'HubSpot';
  add(day,'email',label,email.url,timelineEmailTime.format(new Date(email.at))+' · '+provider,1);
 }
 for(const entry of row.timeline_communication||[]){
  if(entry.day<=today&&Number.isSafeInteger(entry.count)&&entry.count>0){
   const label=entry.count+(entry.count===1?' Slack message':' Slack messages');
   const scope=entry.historical?'Historical deal channel':'Verified deal channel';
   add(entry.day,'slack',label,entry.url,entry.bounded?scope+' · Search sample':scope,entry.count);
  }
 }
 const scheduled=row.scheduled_meetings?.length?row.scheduled_meetings:row.next_meeting?[row.next_meeting]:[];
 for(const meeting of scheduled){
  if(Date.parse(meeting.starts_at)<=Date.now()||!meeting.source_url)continue;
  const when=Number.isFinite(Date.parse(meeting.starts_at))?pipelineMeetingTime.format(new Date(meeting.starts_at)):'';
  add(meeting.starts_at,'scheduled',meeting.title||meeting.label||'Scheduled meeting',meeting.source_url,when);
 }
 add(today,'today','Today');
 const forecast=row.workbench_close;
 const forecastEnd=forecast?.kind==='estimate'&&forecast.precision!=='month'?(forecast.end_on||forecast.start_on):null;
 const monthText=value=>new Intl.DateTimeFormat('en-US',{month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(value+'T00:00:00Z'));
 if(forecast?.start_on&&forecast.precision==='month'){
  const range=forecast.end_on?monthText(forecast.start_on)+' to '+monthText(forecast.end_on):monthText(forecast.start_on);
  add(forecast.start_on,'close',forecast.kind==='earliest'?'Earliest forecast month':'Workbench forecast month',forecast.source_url,range);
 }else if(forecast?.start_on&&forecast.kind==='earliest'){
  add(forecast.start_on,'close','Earliest projected close',forecast.source_url,forecast.reason);
 }else if(forecastEnd){
  if(forecast.end_on&&forecast.end_on!==forecast.start_on)add(forecast.start_on,'close','Forecast window opens',forecast.source_url);
  add(forecastEnd,'close',forecast.end_on?'Forecast window ends':'Projected close',forecast.source_url,forecast.reason);
 }
 if(row.close_date)add(row.close_date,'close',row.close_date<today?'CRM close date passed':'CRM close date',row.url);
 if(events.size===1&&!events.get(today).some(item=>item.kind!=='today')&&!stage)return null;
 const days=[...events].sort(([a],[b])=>a.localeCompare(b));
 const start=days[0][0], end=days.at(-1)[0];
 const {percent,breakDay,gapDays}=pipelineTimelineScale(days,today);
 const timeline=element('section',null,'pipeline-call-timeline');
 const gapLabel=breakDay?gapDays+' days from '+pipelineDate(breakDay)+' to '+pipelineDate(end)+' shown at a reduced scale.':'';
 timeline.setAttribute('aria-label',gapLabel?'Deal timeline. '+gapLabel:'Deal timeline');
 const stageFooter=element('div',null,'pipeline-timeline-stage-footer');
 if(stageRailAvailable(stage))stageFooter.append(pipelineStageRail(stage));
 if(ageLabel)stageFooter.append(element('span',ageLabel,'pipeline-timeline-age'));
 const track=element('div',null,'pipeline-timeline-track');
 const axis=element('span',null,'pipeline-timeline-axis');
 track.style.setProperty('--today',percent(today)+'%');
 if(stageDay&&stageDay<=today){
  const band=element('span',null,'pipeline-timeline-stage-band');
  band.style.left=Math.max(0,percent(stageDay))+'%';
  axis.append(band);
 }
 axis.setAttribute('aria-hidden','true');track.append(axis);
 if(breakDay){
  const scaleBreak=element('span',null,'pipeline-timeline-break');
  scaleBreak.style.left=percent(breakDay)+'%';
  scaleBreak.title=gapLabel;
  scaleBreak.setAttribute('aria-hidden','true');
  track.append(scaleBreak);
 }
 const dateLabels=element('div',null,'pipeline-timeline-dates');
 const from=start===today?'Today':pipelineDate(start);
 const endLabel=end===today?'Today':end===forecastEnd?'Forecast · '+pipelineDate(end):end===row.close_date?'CRM close · '+pipelineDate(end):pipelineDate(end);
 dateLabels.append(element('span',from),element('span',endLabel));
 if(start===end)dateLabels.lastChild.remove();
 if(percent(today)>17&&percent(today)<83){
  const current=element('span','Today','pipeline-timeline-today');
  current.style.left=percent(today)+'%';
  dateLabels.append(current);
 }
 const detail=element('div',null,'pipeline-timeline-detail');
 detail.id='pipeline-day-detail-'+row.id;
 detail.hidden=true;
 detail.setAttribute('role','region');
 detail.setAttribute('aria-label','Timeline event details');
 const pins=[];
 // Short timelines can sit beside their latest recorded event on wider cards.
 const latest=days.length<=7?days.findLastIndex(([day,items])=>
  day<=today&&items.some(item=>item.kind!=='today'&&item.kind!=='close')):-1;
 if(latest>=0)timeline.classList.add('pipeline-timeline-compact');
 let selected=-1,pinned=-1,hideTimer;
 function dismiss(){
  root.clearTimeout(hideTimer);
  if(selected>=0)pins[selected].setAttribute('aria-expanded','false');
  selected=-1;
  detail.hidden=latest<0;
  detail.toggleAttribute('data-idle',latest>=0);
  if(latest>=0)renderEvent(latest);
 }
 function show(index){
  root.clearTimeout(hideTimer);
  if(selected===index)return;
  if(selected>=0)pins[selected].setAttribute('aria-expanded','false');
  selected=index;
  pins[index].setAttribute('aria-expanded','true');
  detail.removeAttribute('data-idle');
  renderEvent(index);
  detail.hidden=false;
 }
 function renderEvent(index){
  const [day,items]=days[index];
  detail.style.setProperty('--anchor',percent(day)+'%');
  const list=element('ul');
  for(const item of items){
   const entry=element('li');entry.dataset.kind=item.kind;
   entry.append(link(item.url,item.label)||element('strong',item.label));
   if(item.detail)entry.append(element('span',item.detail));
   list.append(entry);
  }
  detail.replaceChildren(element('strong',pipelineDate(day)),list);
 }
 function hideSoon(){
  root.clearTimeout(hideTimer);
  hideTimer=root.setTimeout(()=>{if(pinned>=0)show(pinned);else dismiss();},160);
 }
 detail.addEventListener('pointerenter',()=>root.clearTimeout(hideTimer));
 detail.addEventListener('pointerleave',hideSoon);
 timeline.addEventListener('focusout',event=>{
  if(event.relatedTarget&&!timeline.contains(event.relatedTarget)){pinned=-1;dismiss();}
 });
 const placed=[];
 for(const [index,[day,items]] of days.entries()){
  const left=percent(day);
  const activity=items.reduce((total,item)=>total+item.activity,0);
  const onlyEmail=items.every(item=>item.kind==='email');
  const volume=Math.min(onlyEmail?12:34,Math.round(5*Math.sqrt(activity)));
  const photo=items.some(item=>item.kind==='assigned')&&engineer?.avatar_url;
  const call=items.find(item=>timelineCallKinds.has(item.kind));
  const size=photo?26:onlyEmail?14:18;
  const neighbors=placed.filter(mark=>left-mark.left<Math.max(size,mark.size)*.42).sort((a,b)=>a.bottom-b.bottom);
  let bottom=7+volume;
  for(const mark of neighbors){
   if(bottom<mark.bottom+mark.size+2&&bottom+size+2>mark.bottom)bottom=mark.bottom+mark.size+2;
  }
  placed.push({left,bottom,size});
  const weighted=items.find(item=>item.activity>0);
  if(weighted){
   const bar=element('span',null,'pipeline-timeline-volume');
   bar.dataset.kind=weighted.kind;bar.style.setProperty('--progress',left+'%');
   bar.style.setProperty('--volume',volume+'px');bar.setAttribute('aria-hidden','true');track.append(bar);
  }
  const pin=element('button',null,'pipeline-timeline-tick');pin.type='button';
  pin.style.setProperty('--progress',left+'%');pin.style.setProperty('--height',bottom+'px');
  pin.dataset.kind=photo?'assigned':call?.kind||items[0].kind;
  if(call&&!photo)pin.dataset.signal='call';
  if(onlyEmail)pin.dataset.signal='email';
  if(photo){
   const image=element('img');image.src=photo;image.alt='';image.loading='lazy';
   image.addEventListener('error',()=>{image.remove();delete pin.dataset.hasPhoto;},{once:true});
   pin.dataset.hasPhoto='true';pin.append(image);
  }
  if(items.length>1)pin.dataset.multi='true';
  const counts=new Map();
  for(const item of items)counts.set(item.label,(counts.get(item.label)||0)+1);
  const label=pipelineDate(day)+' · '+[...counts].map(([name,count])=>count===1?name:count+' × '+name).join(' · ');
  pin.setAttribute('aria-label',label);
  pin.setAttribute('aria-expanded','false');pin.setAttribute('aria-controls',detail.id);
  pin.addEventListener('pointerenter',()=>show(index));
  pin.addEventListener('pointerleave',hideSoon);
  pin.addEventListener('focus',()=>show(index));
  pin.addEventListener('click',()=>{
   if(pinned===index){pinned=-1;dismiss();}
   else{pinned=index;show(index);}
  });
  pin.addEventListener('keydown',event=>{
   const target=event.key==='ArrowLeft'?index-1:event.key==='ArrowRight'?index+1:null;
   if(target!==null&&pins[target]){event.preventDefault();pinned=-1;pins[target].focus();}
   if(event.key==='ArrowDown'&&selected===index&&detail.querySelector('a')){
    event.preventDefault();pinned=index;detail.querySelector('a').focus();
   }
  });
  pins.push(pin);track.append(pin);
 }
 timeline.addEventListener('keydown',event=>{
  if(event.key!=='Escape'||selected<0)return;
  event.stopPropagation();pinned=-1;
  if(detail.contains(doc.activeElement))pins[selected].focus();
  dismiss();
 });
 track.style.setProperty('--track-height',Math.max(...placed.map(mark=>mark.bottom+mark.size))+3+'px');
 timeline.append(track,dateLabels);
 if(stageFooter.childElementCount)timeline.append(stageFooter);
 timeline.append(detail);
 dismiss();
 return timeline;
}
function stageRailAvailable(stage){
 return Array.isArray(stage?.labels)&&Number.isInteger(stage.current)&&Boolean(stage.labels[stage.current]);
}
function pipelineDealTeam(row){
 const team=element('section',null,'pipeline-deal-team');
 const internal=[
  row.sales_owner_contact&&{...row.sales_owner_contact,role:'AE'},
  ...(row.sales_support_contacts||[]),
  row.sales_manager_contact&&{...row.sales_manager_contact,role:'Manager'},
  row.sales_director_contact&&{...row.sales_director_contact,role:'Director'},
 ].filter(Boolean);
 const groups=[
  {kind:'hubspot',label:'HubSpot',logo:pipelineIcons.hubspot,members:internal},
  {kind:'partner',label:'Partner',name:row.partner?.name,logo:row.partner?.logo_url,members:row.external_people?.partners},
  {kind:'customer',label:row.company_name||row.name.split(/\s+[–—-]\s+/)[0],logo:row.logo_url,members:row.external_people?.customers},
 ];
 for(const {kind,label,name,logo,members=[]} of groups){
  if(kind==='partner'&&!name&&!members.length)continue;
  const group=element('section',null,'pipeline-team-group');
  group.dataset.teamKind=kind;
  const heading=element('h4',null,'pipeline-team-label');
  const mark=element('span',null,'pipeline-team-mark');
  mark.setAttribute('aria-hidden','true');
  if(logo){
   const image=element('img');image.alt='';image.src=logo;
   image.addEventListener('error',()=>image.remove(),{once:true});mark.append(image);
  }
  const organization=name||label;
  const initials=organization.split(/\s+/).slice(0,2).map(word=>word[0]).join('');
  mark.prepend(element('span',initials));
  heading.append(mark,element('span',label));
  if(name)heading.append(element('span',name,'pipeline-team-org'));
  group.append(heading);
  const people=element('ul',null,'pipeline-sales-contacts');
  people.setAttribute('aria-label',label+' deal contacts');
  for(const person of members){
   if(!person?.name)continue;
   const name=person.name+' · '+person.role;
   const action=person.slack_url?'Message '+person.name+' in Slack':'Open '+person.name+' in HubSpot';
   const target=link(person.slack_url||person.contact_url,action);
   const contact=target||element('span');
   contact.className='pipeline-sales-contact';
   contact.setAttribute('aria-label',target?action+' ('+person.role+')':name);
   contact.title=name;
   const portrait=element('span',null,'pipeline-sales-portrait');
   const initials=person.name.trim().split(/\s+/).slice(0,2).map(word=>word[0]).join('');
   const fallback=element('span',initials);fallback.setAttribute('aria-hidden','true');portrait.append(fallback);
   if(person.avatar_url){
    const image=element('img');image.alt='';image.src=person.avatar_url;
    image.addEventListener('error',()=>image.remove(),{once:true});portrait.append(image);
   }
   const meta=element('span',null,'pipeline-team-meta');
   meta.append(element('strong',person.name),element('span',person.role));
   contact.replaceChildren(portrait,meta);
   const item=element('li');item.append(contact);people.append(item);
  }
  group.append(people.childElementCount?people:element('p',
   kind==='customer'?'No customer contacts verified.':'No contacts verified.','pipeline-team-empty'));
  team.append(group);
 }
 return team;
}
const pipelineEmailRefreshes=new Map();
function pipelineEmailRefresh(row,company,identity,replaceCard,access){
 const button=element('button',null,'pipeline-email-refresh');
 button.type='button';button.title='Refresh deal email';
 button.setAttribute('aria-label','Refresh deal email for '+company);
 button.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 7v5h-5M4 17v-5h5M5.2 8a7.5 7.5 0 0 1 12.3-2L20 12M4 12l2.5 6A7.5 7.5 0 0 0 18.8 16"/></svg>';
 const status=element('p',null,'pipeline-email-refresh-status');
 status.setAttribute('role','status');
 identity.append(status);
 const show=(result)=>{
  status.textContent=result?.message||'';
  status.hidden=!status.textContent;
  button.disabled=result?.state==='running';
 };
 show(pipelineEmailRefreshes.get(row.id));
 const endpoint='/api/pipeline-email';
 async function request(url,options){
  const response=await root.fetch(url,options);
  const result=await response.json();
  if(!response.ok)throw Error(result.error||'Could not refresh deal email.');
  return result;
 }
 button.addEventListener('click',async()=>{
  if(pipelineEmailRefreshes.get(row.id)?.state==='running')return;
  const update=result=>{pipelineEmailRefreshes.set(row.id,result);show(result);};
  update({state:'running',message:'Checking HubSpot and Gmail…'});
  try{
   let result=await request(endpoint,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({deal_id:String(row.id),member:access})});
   for(let poll=0;result.state==='running'&&poll<130;poll++){
    await new Promise(resolve=>root.setTimeout(resolve,3000));
    result=await request(endpoint+'?'+new URLSearchParams({deal_id:row.id,member:access}));
   }
   if(result.state==='running')throw Error('Refresh is still running. Try again in a moment to check its status.');
   update(result);
   if(result.state==='verified'){
    if(Array.isArray(result.timeline_emails))replaceCard({...row,timeline_emails:result.timeline_emails,call_timeline:result.call_timeline||row.call_timeline});
   }
  }catch(error){update({state:'blocked',message:error.message});}
 });
 return button;
}
function renderDeal(row,room,today,engineer,stale,scene,access){
 const card=element('li',null,'pipeline-card');
 card.dataset.pipelineDeal=row.id;
 const header=element('div',null,'pipeline-card-header');
 if(pipelineHealthLabels[row.health])card.dataset.health=row.health;
 const company=row.company_name||row.name.split(/\s+[–—-]\s+/)[0];
 if(scene)card.style.setProperty('--scene','url("/branding/pipeline-landscapes/'+scene+'.jpg")');
 const mark=link(row.company_website,'Visit '+company+' website')||element('span');
 mark.className='pipeline-mark';
 pipelineHint(mark,company);
 if(row.company_website){
  mark.setAttribute('aria-label','Visit '+company+' website');
 }else{mark.setAttribute('role','img');mark.setAttribute('aria-label',company);}
 mark.innerHTML='<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20h16M6 20V5h9v15m0-9h3v9M9 8h3m-3 4h3m-3 4h3"/></svg>';
 if(row.logo_url){
  const image=element('img');image.alt='';image.src=row.logo_url;
  image.addEventListener('error',()=>image.remove(),{once:true});mark.append(image);
 }
 const title=element('button',company,'pipeline-name');
 title.type='button';title.title=row.name;
 const identity=element('div',null,'pipeline-identity');
 identity.append(title);
 const age=Math.floor((Date.parse(today)-Date.parse(row.opened_date))/86400000);
 const ageLabel=Number.isFinite(age)&&age>=0?(age===0?'Opened today':age+'d open'):'';
 const close=pipelineDate(row.close_date);
 const calls=pipelineCallVolume(row.call_volume);
 const meta=element('div',null,'pipeline-card-meta');
 if(close){
  const date=element('time',close,'pipeline-close-date pipeline-close-value');
  date.dateTime=row.close_date;
  date.setAttribute('aria-label','Close date '+close);
  pipelineHint(date,'Close date');
  meta.append(date);
 }
 identity.append(meta);
 const refresh=access===undefined?null:pipelineEmailRefresh(row,company,identity,fresh=>{
  if(!card.isConnected)return;
  const focus=doc.activeElement===refresh;
  const replacement=renderDeal(fresh,room,today,engineer,stale,scene,access);
  card.replaceWith(replacement);
  if(focus)replacement.querySelector('.pipeline-email-refresh')?.focus({preventScroll:true});
 },access);
 if(refresh)meta.append(refresh);
 const next=pipelineNextAction(row);
 if(next)identity.append(next);
 const amount=dealAmount(row,true),value=element('span',amount||'—','pipeline-amount');
 value.title=amount?dealAmount(row):'Deal amount unavailable';
 if(row.partner){
  const brands=element('div',null,'pipeline-brand-pair');
  const description='Partner: '+row.partner.name;
  const website=link(row.partner.website,description);
  const partner=website||element('span');
  if(!website)partner.setAttribute('role','img');
  partner.className='pipeline-partner-mark';pipelineHint(partner,description);
  partner.setAttribute('aria-label',description);
  const initials=row.partner.name.split(/\s+/).slice(0,2).map(word=>word[0]).join('');
  const fallback=element('span',initials);fallback.setAttribute('aria-hidden','true');partner.replaceChildren(fallback);
  if(row.partner.logo_url){
   const image=element('img');image.src=row.partner.logo_url;image.alt='';
   image.addEventListener('error',()=>image.remove(),{once:true});partner.append(image);
  }
  brands.append(mark,partner);header.append(brands);
 }else header.append(mark);
 header.append(identity);

 const body=element('div',null,'pipeline-card-details');
 const timeline=pipelineTimeline(row,ageLabel,engineer);
 const stage=pipelineStageRail(row.deal_stage);
 body.append(pipelineReview(row,today,timeline,stale));
 const more=element('button',null,'pipeline-shortcut pipeline-chevron');more.type='button';
 more.setAttribute('aria-label','Deal details for '+row.name);more.title='Deal details';
 const expanded=dealDisclosure.has(String(row.id));
 more.setAttribute('aria-expanded',String(expanded));
 body.hidden=!expanded;
 function toggle(){
  body.hidden=!body.hidden;
  if(stage)stage.hidden=!body.hidden;
  if(body.hidden)dealDisclosure.delete(String(row.id));else dealDisclosure.add(String(row.id));
  more.setAttribute('aria-expanded',String(!body.hidden));
  title.setAttribute('aria-expanded',String(!body.hidden));
 }
 const shortcuts=pipelineResourceTray(row,room);
 more.setAttribute('aria-controls',body.id='pipeline-details-'+row.id);
 title.setAttribute('aria-controls',body.id);
 title.setAttribute('aria-expanded',String(expanded));
 title.addEventListener('click',toggle);
 more.addEventListener('click',toggle);
 card.addEventListener('click',event=>{
  if(!event.target.closest('a,button,summary,input,dialog,.pipeline-card-details,.pipeline-resource-tray,.pipeline-call-timeline,.pipeline-stage-rail'))toggle();
 });
 if(calls)header.append(calls);
 header.append(value,shortcuts,more);
 const backdrop=element('div',null,'pipeline-card-backdrop');
 backdrop.setAttribute('aria-hidden','true');
 card.append(backdrop,header,body);
 if(stage){stage.hidden=expanded&&Boolean(timeline);card.append(stage);}
 if(card.dataset.health){
  const health=element('span',null,'pipeline-health');
  const label='HubSpot deal health · '+pipelineHealthLabels[row.health];
  health.setAttribute('role','img');health.setAttribute('aria-label',label);
  pipelineHint(health,label);
  card.append(health);
 }
 return card;
}
function pipelineCloseRange(filter,today){
 if(filter.date==='custom')return {from:filter.from,to:filter.to};
 if(filter.date!=='this'&&filter.date!=='next')return {};
 const [year,month]=today.split('-').map(Number);
 const offset=filter.date==='next'?1:0;
 const boundary=(monthIndex,day)=>new Date(Date.UTC(year,monthIndex,day)).toISOString().slice(0,10);
 return {from:boundary(month-1+offset,1),to:boundary(month+offset,0)};
}
function pipelineDealScenes(deals){
 // Deterministic for the same deal set, even across different sort orders.
 const scenes=new Map();
 const sorted=deals.slice().sort((a,b)=>String(a.id).localeCompare(String(b.id)));
 sorted.forEach((row,index)=>scenes.set(row.id,pipelineFallbackScenes[index % pipelineFallbackScenes.length]));
 return scenes;
}
function renderPipeline(grid,profile,pipeline){
 grid.classList.add('profile-pipeline');
 const bar=element('div',null,'pipeline-toolbar');
 let source;
 if(pipeline.observed_at){
  const observed=pipelineTime.format(new Date(pipeline.observed_at));
  const label=pipeline.state==='stale'?'Older snapshot':pipeline.source==='hubspot_native'?'HubSpot checked':'Pipeline checked';
  source=element('p',label+' · '+observed+' ET','shared-profile-muted shared-pipeline-source');
 }
 const key=profile.person?.id||profile.id||profile.email||profile.name||'personal';
 const access=pipeline.email_access;
 const engineer={name:profile.person?.name||profile.name||profile.shared_profile?.name,avatar_url:profile.person?.avatar_url||profile.avatar_url||profile.shared_profile?.avatar_url};
 const today=pipelineDay.format(new Date());
 const deals=(pipeline.deals||[]).filter(deal=>['Active','Tracking'].includes(deal.status));
 const scenes=pipelineDealScenes(deals);
 const filters=element('div',null,'pipeline-filter');
 const search=element('input',null,'pipeline-search');
 search.type='search';search.placeholder='Search deals';
 search.setAttribute('aria-label','Search deals');
 const savedFilters=pipelineFilters.get(key)||{};
 search.value=savedFilters.query||'';
 const closeDate=element('select',null,'pipeline-close-date-filter');
 closeDate.setAttribute('aria-label','Filter by close date');
 for(const [value,label] of [['any','Any close date'],['this','Closing this month'],['next','Closing next month'],['custom','Custom close dates']]){
  const option=element('option',label);option.value=value;closeDate.append(option);
 }
 closeDate.value=savedFilters.date||'any';
 const choice=element('select');
 choice.setAttribute('aria-label','Filter by sales manager');
 const custom=element('div',null,'pipeline-custom-dates');
 custom.setAttribute('role','group');custom.setAttribute('aria-label','Custom close dates');
 const [from,to]=['From','To'].map((label,index)=>{
  const field=element('label',label);
  const input=element('input');
  input.type='date';
  input.setAttribute('aria-label','Close date '+label.toLowerCase());
  input.value=(index===0?savedFilters.from:savedFilters.to)||'';
  field.append(input);custom.append(field);
  return input;
 });
 const dateError=element('span','Choose an end date on or after the start date.','pipeline-date-error');
 dateError.setAttribute('role','status');
 custom.append(dateError);
 filters.append(search,closeDate,choice,custom);bar.append(filters);
 if(source)bar.append(source);
 grid.append(bar);
 const groups=element('div',null,'pipeline-groups');
 grid.append(groups);
 const configurable=new Map(Object.values(profile.trumpet_rooms||{}).map(room=>[room.key.split(':')[1],room]));
 function renderGroups(){
  const state=pipelineFilters.get(key)||{};
  const range=pipelineCloseRange(state,today);
  const invalid=Boolean(range.from&&range.to&&range.from>range.to);
  custom.hidden=closeDate.value!=='custom';
  dateError.hidden=!invalid;
  to.setAttribute('aria-invalid',String(invalid));
  if(invalid){groups.replaceChildren();return;}
  const terms=search.value.toLocaleLowerCase().trim().split(/\s+/).filter(Boolean);
  const matching=deals.filter(row=>{
   if((range.from||range.to)&&(!row.close_date||range.from&&row.close_date<range.from||range.to&&row.close_date>range.to))return false;
   const stage=row.deal_stage?.labels?.[row.deal_stage.current];
   const resources=(row.resource_links||[]).map(resource=>resource.label);
   const searchable=[row.name,row.company_name,row.id,row.partner?.name,row.sales_owner_contact?.name,row.sales_manager,stage,...resources]
    .filter(Boolean).join(' ').toLocaleLowerCase();
   return terms.every(term=>searchable.includes(term));
  });
  const managers=[...new Set(matching.map(row=>row.sales_manager).filter(Boolean))].sort((a,b)=>a.localeCompare(b));
  const anyManager=element('option','Sales manager');anyManager.value='';
  choice.replaceChildren(anyManager,...managers.map(manager=>element('option',manager)));
  choice.hidden=!managers.length;
  const selected=managers.includes(state.manager)?state.manager:'';
  choice.value=selected;
  if(state.manager&&!selected)pipelineFilters.set(key,{...state,manager:''});
  const visible=selected?matching.filter(row=>row.sales_manager===selected):matching;
  const ranked=visible.filter(row=>Number.isFinite(row.amount));
  const useHome=new Set(ranked.map(row=>row.currency)).size>1&&ranked.every(row=>Number.isFinite(row.home_amount));
  groups.replaceChildren();
  for(const status of ['Active','Tracking']){
   const items=visible.filter(row=>row.status===status).sort((a,b)=>compareDeals(a,b,useHome));
   const group=element('section',null,'pipeline-group');
   group.dataset.status=status.toLowerCase();
   const disclosureKey=key+' '+status;
   const initial=terms.length?Boolean(items.length):pipelineDisclosure.get(disclosureKey)??(status==='Active'||!visible.some(row=>row.status==='Active'));
   const control=element('button',null,'pipeline-group-title');
   control.type='button';
   const marker=element('span',null,'pipeline-group-marker');marker.setAttribute('aria-hidden','true');
   control.append(marker,element('span',status),element('span',String(items.length),'pipeline-count'));
   const body=element('div',null,'pipeline-group-body');
   body.id='pipeline-group-'+String(key).replace(/[^a-z0-9_-]/gi,'-')+'-'+status.toLowerCase();
   control.setAttribute('aria-controls',body.id);
   const strip=element('div',null,'pipeline-group-strip');
   strip.setAttribute('role','group');strip.setAttribute('aria-label',status+' deals');
   function toggle(open){
    control.setAttribute('aria-expanded',String(open));marker.textContent=open?'−':'+';
    body.hidden=!open;strip.hidden=open;
    if(!terms.length)pipelineDisclosure.set(disclosureKey,open);
   }
   control.addEventListener('click',()=>toggle(body.hidden));
   group.append(control,body,strip);
   if(items.length){
    const list=element('ul',null,'pipeline-list');
    list.append(...items.map(row=>renderDeal(row,configurable.get(String(row.id)),today,engineer,
     pipeline.state==='stale',scenes.get(row.id),access)));
    for(const [index,row] of items.entries()){
     const company=row.company_name||row.name.split(/\s+[–—-]\s+/)[0];
     const logo=element('button',null,'pipeline-group-logo');logo.type='button';logo.title=row.name;
     logo.setAttribute('aria-label','Open '+row.name);
     logo.append(element('span',company.split(/\s+/).slice(0,2).map(word=>word[0]).join('')));
     if(row.logo_url){
      const photo=element('img');photo.alt='';photo.src=row.logo_url;
      photo.addEventListener('error',()=>photo.remove(),{once:true});logo.append(photo);
     }
     logo.addEventListener('click',()=>{
      toggle(true);
      const title=list.children[index].querySelector('.pipeline-name');
      if(title.getAttribute('aria-expanded')!=='true')title.click();
      title.focus();
     });
     strip.append(logo);
    }
    body.append(list);
   }else{
    const message=pipeline.observed_at?'No '+status.toLowerCase()+' deals in this view.':'No verified pipeline snapshot is available.';
    body.append(element('p',message,'shared-profile-muted'));
    strip.append(element('p',message,'shared-profile-muted'));
   }
   toggle(initial);
   groups.append(group);
  }
 }
 search.addEventListener('input',()=>{pipelineFilters.set(key,{...pipelineFilters.get(key),query:search.value});renderGroups();});
 choice.addEventListener('change',()=>{pipelineFilters.set(key,{...pipelineFilters.get(key),manager:choice.value});renderGroups();});
 function saveDates(){
  pipelineFilters.set(key,{...pipelineFilters.get(key),date:closeDate.value,from:from.value,to:to.value});
  renderGroups();
 }
 closeDate.addEventListener('change',saveDates);
 from.addEventListener('change',saveDates);
 to.addEventListener('change',saveDates);
 renderGroups();
}
function renderContributorSection(host,profile,active){
 const shared=profile.shared_profile||profile;
 const evidence=profile.evidence||{};
 const history=profile.history||shared.history||[];
 const goals=(evidence.goals?.length?evidence.goals:shared.goals)||[];
 const commitments=[...new Map([...history.flatMap(row=>[...(row.actions||[]),...(row.commitments||[])]),
  ...(shared.commitments||[])].map(row=>[row.text+'\0'+(row.owner||''),row])).values()];
 const pipeline=profile.pipeline||{};
 const asItems=entries=>entries.map(row=>item(row.text,null,[link(row.source_url,'Source')]));
 const meetings=entries=>section('1:1',meetingItems(entries),'No verified 1:1 summaries are available.');
 const actions=()=>section('Commitments',commitments.map(row=>item(row.text,
  [row.owner,row.status].filter(Boolean).join(' · '),[link(row.source_url,'Source'),link(row.completion_url,'Completion')])),
  'No verified shared commitments are available.');
 const grid=element('div',null,'shared-profile-groups');
 if(active==='meetings'){
  grid.append(meetings(history),actions(),section('Goals and QCI',asItems(goals),'No verified goals are available.'));
  if(Object.keys(profile.resources||{}).length)grid.append(section('Resources',Object.entries(profile.resources)
   .map(([name,url])=>item(name==='qci'?'QCI':name==='hex'?'Hex':name,null,[link(typeof url==='string'?url:url?.url,'Open source')])),'No verified links are available.'));
 }else if(active==='pipeline'){
  if(evidence.priorities?.length)grid.append(section('Current priorities',asItems(evidence.priorities),''));
  renderPipeline(grid,profile,pipeline);
 }else if(active==='highlights'){
  if(profile.win_highlights?.length)grid.append(section('SE wins',profile.win_highlights.map(win=>{
   const quote=win.customer_quote;
   const entry=item(win.title,win.summary,[link(win.deal_url,'HubSpot deal'),link(quote?.source_url,'Customer email')]);
   if(quote?.excerpts?.length){
    const excerpt=element('blockquote',null,'profile-win-quote');
    for(const text of quote.excerpts)excerpt.append(element('p',text));
    excerpt.append(element('cite',[quote.speaker,quote.role,pipelineDate(quote.date)].filter(Boolean).join(' · ')));
    entry.append(excerpt);
   }
   if(win.boundary)entry.append(element('p',win.boundary,'shared-profile-muted'));
   return entry;
  }),'No SE wins saved.'));
  const past=(profile.highlight_history||[]).flatMap(group=>group.highlights||[]);
  const highlights=past.length?past:(profile.highlights?.highlights||shared.highlights||[]);
  grid.append(section('Call highlights',highlights.map(row=>item(row.title,row.point,
   [...(row.moments||[]).map(moment=>link(moment.source_url,(moment.provider||'Recording')+' · '+timestamp(moment.offset_seconds))),
    link(row.call_url,'Open call')])),'No verified call highlights are available.'));
 }
 host.replaceChildren(grid);
 if(active==='pipeline')root.WorkbenchPilot?.pipeline(grid,profile);
}
let profileRequest;
function getProfile(refresh=false){
 if(profileRequest&&!refresh)return profileRequest;
 const params=new URLSearchParams(root.location.search);
 profileRequest=root.fetch('/api/my-profile'+(params.has('mode')?'?mode='+encodeURIComponent(params.get('mode')):''),{cache:'no-store'})
  .then(response=>{if(!response.ok)throw new Error('Profile unavailable');return response.json();})
  .catch(error=>{profileRequest=null;throw error;});
 return profileRequest;
}
async function load(host,section){
 host.dataset.section=section;
 host.setAttribute('aria-busy','true');
 try{
  const profile=await getProfile(section==='pipeline');
  if(host.dataset.section===section){
   renderContributorSection(host,profile||{},section);
   const header=doc.getElementById('workspace-profile-header');
   if(header&&profile)renderHeader(header,profile);
  }
 }catch{
  if(host.dataset.section===section)host.replaceChildren(element('p','Couldn’t load this section of your profile.'));
 }finally{if(host.dataset.section===section)host.removeAttribute('aria-busy');}
}
async function renderUsage(host){
 host.setAttribute('aria-busy','true');
 try{
  const params=new URLSearchParams(root.location.search);
  const mode=params.get('mode');
  const query=['personal','demo'].includes(mode)?'?mode='+mode:'';
  const response=await root.fetch('/api/operations/report'+query,{cache:'no-store'});
  if(!response.ok)throw Error('Usage unavailable');
  const report=await response.json();
  const saved=[report.hours_saved_estimated_low,report.hours_saved_estimated_high];
  const estimate=saved.every(Number.isFinite)?((saved[0]+saved[1])/2).toFixed(1)+' h':'—';
  const grid=element('dl',null,'workspace-profile-usage');
  for(const [label,value] of [['Tasks completed',report.tasks_completed_user_reported],['Estimated time saved',estimate],['Recorded operations',report.operations],['Partial or blocked',report.partial_operations]]){
   const metric=element('div');metric.append(element('dt',label),element('dd',String(value??'—')));grid.append(metric);
  }
  host.replaceChildren(element('h3','This week'),grid);
 }catch{host.replaceChildren(element('p','Local Workbench usage is unavailable.', 'shared-profile-muted'));}
 finally{
  host.removeAttribute('aria-busy');
  root.WorkbenchRunMetrics?.mountLocal(host);
 }
}
function install(){
 const host=doc.getElementById('my-coaching-profile');
 const work=doc.getElementById('coaching-work');
 if(!host||!work)return;
 const header=doc.getElementById('workspace-profile-header');
 const banner=header?.closest('.workspace-profile-banner');
 if(banner)mountBanner(banner,{controls:true});
 const showHeader=()=>{if(header&&(!header.dataset.loaded||!header.querySelector('.workspace-profile-portrait img')))getProfile(!!header.dataset.loaded).then(profile=>{
  renderHeader(header,profile);
  header.dataset.loaded='true';
 }).catch(()=>{});};
 const showCoaching=(section='meetings')=>{
  work.hidden=section!=='meetings';
  if(host.dataset.section!==section||!host.childNodes.length||section==='pipeline'&&!host.hasAttribute('aria-busy'))void load(host,section);
 };
 host.hidden=false;
 if(!doc.getElementById('coaching-panel')?.hidden){
  showHeader();
  if(!doc.getElementById('profile-coaching-content')?.hidden)void showCoaching();
 }
 doc.addEventListener('workbench-view-change',event=>{
  if(['coaching','insights','teamusage'].includes(event.detail.lane))showHeader();
  if(event.detail.lane==='coaching')showCoaching(event.detail.section);
  if(event.detail.lane==='teamusage'){
   const usage=doc.querySelector('[data-personal-usage]');
   if(usage&&!usage.hasAttribute('aria-busy'))renderUsage(usage);
  }
 });
 const usage=doc.querySelector('[data-personal-usage]');
 if(usage&&!doc.getElementById('teamusage-panel')?.hidden)renderUsage(usage);
 const openFromSchedule=()=>{
  if(root.location.hash!=='#profile')return;
  const coachingTab=doc.getElementById('profile-meetings-tab')||doc.getElementById('tab-coaching');
  coachingTab?.click();
  host.scrollIntoView({block:'nearest'});
 };
 openFromSchedule();
 root.addEventListener('hashchange',openFromSchedule);
}
doc.addEventListener('DOMContentLoaded',install);
doc.addEventListener('DOMContentLoaded',()=>{
 if(doc.body.classList.contains('manager'))installProfileActions();
});
root.addEventListener('storage',event=>{if(event.key===bannerPreference)applyScene(savedScene());});
root.WorkbenchCoachingProfile={render,renderHeader,renderUsage,renderContributorMetrics,contributorScorecards,contributorMoney,renderContributorSection,mountBanner};
})(globalThis);
