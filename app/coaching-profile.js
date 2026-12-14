(function(root){
'use strict';
const doc=root.document;
const dates=new Intl.DateTimeFormat(undefined,{dateStyle:'medium'});
const bannerScenes={shore:'Sunny shore',forest:'Sunlit forest',lake:'Alpine lake'};
const bannerPreference='workbench-profile-banner';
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
 const stack=gear.closest('.ooo-utility-stack');
 const review=stack?.querySelector('.manual-review-controls');
 if(review)stack.before(review);
 const actions=element('div',null,'workspace-profile-actions');
 const buttons=element('div',null,'workspace-profile-tools');
 const leave=doc.getElementById('ooo-toggle');
 if(leave)buttons.prepend(leave);
 if(stack&&!stack.children.length)stack.remove();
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
function renderContributorMetrics(host,metrics={}){
 const month=metrics.scorecards?.[0];
 const activity=metrics.activity;
 const cap=metrics.capacity;
 const period=monthLabel(month?.period);
 const revenue=typeof month?.mrr_actual==='number'&&/^[A-Z]{3}$/.test(month.currency||'')?
  new Intl.NumberFormat('en-US',{style:'currency',currency:month.currency,maximumFractionDigits:2}).format(month.mrr_actual):month?.mrr_actual;
 const counts=[month?.led,month?.assisted,month?.supported];
 const metricsGrid=element('dl',null,'workspace-profile-scorecard');
 for(const [title,value,basis] of [
  ['Customer calls',activity?.customer_calls??month?.customer_calls,monthLabel(activity?.customer_calls!=null?activity.period:month?.period)],
  ['Roadblocks',activity?.roadblocks??month?.roadblocks,monthLabel(activity?.roadblocks!=null?activity.period:month?.period)],
  ['Deals won',counts.every(Number.isInteger)?counts.reduce((total,count)=>total+count,0):null,
   counts.every(Number.isInteger)?counts[0]+' led · '+counts[1]+' assisted · '+counts[2]+' supported':period],
  ['Influenced MRR',revenue,period],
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
function renderContributorSection(host,profile,active){
 const shared=profile.shared_profile||profile;
 const evidence=profile.evidence||{};
 const history=profile.history||shared.history||[];
 const goals=(evidence.goals?.length?evidence.goals:shared.goals)||[];
 const commitments=[...new Map([...history.flatMap(row=>[...(row.actions||[]),...(row.commitments||[])]),
  ...(shared.commitments||[])].map(row=>[row.text+'\0'+(row.owner||''),row])).values()];
 const pipeline=profile.pipeline||{};
 const verifiedDeals=pipeline.deals||[];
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
  if(pipeline.observed_at){
   const coverage=pipeline.state==='stale'?'Saved inventory · out of date':
    pipeline.state==='partial'?'Partial inventory':'Verified inventory';
   grid.append(element('p',coverage+' · '+dates.format(new Date(pipeline.observed_at)),'shared-profile-muted shared-profile-pipeline-source'));
  }
  for(const status of ['Active','Tracking']){
   const deals=verifiedDeals.filter(row=>row.status===status);
   const items=deals.map(row=>item(row.name,[row.close_date?'Expected close '+row.close_date:'',...(row.delta||[])].filter(Boolean).join(' · '),
    [link(row.url,'Open deal'),...(row.events||[]).map(event=>link(event.source_url,event.text))]));
   items.forEach((entry,i)=>{if(deals[i].url)entry.dataset.pipelineUrl=deals[i].url;});
   const group=section(status,items.slice(0,8),pipeline.observed_at?'No matching deals in the available snapshot.':'No verified pipeline snapshot is available.');
   if(items.length>8){
    const more=element('details'),list=element('ul',null,'shared-profile-list');
    list.append(...items.slice(8));more.append(element('summary',`View ${items.length-8} more`),list);group.append(more);
   }
   grid.append(group);
  }
 }else if(active==='highlights'){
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
  if(host.dataset.section===section)renderContributorSection(host,profile||{},section);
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
 const showHeader=()=>{if(header&&!header.dataset.loaded)getProfile().then(profile=>{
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
root.WorkbenchCoachingProfile={render,renderHeader,renderUsage,renderContributorMetrics,renderContributorSection,mountBanner};
})(globalThis);
