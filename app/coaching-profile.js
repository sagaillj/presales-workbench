(function(root){
'use strict';
const doc=root.document;
const dates=new Intl.DateTimeFormat(undefined,{dateStyle:'medium'});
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
function render(host,profile){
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
 host.replaceChildren(header,grid);
}
let profileRequest;
function getProfile(){
 if(profileRequest)return profileRequest;
 const params=new URLSearchParams(root.location.search);
 profileRequest=root.fetch('/api/my-profile'+(params.has('mode')?'?mode='+encodeURIComponent(params.get('mode')):''),{cache:'no-store'})
  .then(response=>{if(!response.ok)throw new Error('Profile unavailable');return response.json();})
  .catch(error=>{profileRequest=null;throw error;});
 return profileRequest;
}
async function load(host){
 host.setAttribute('aria-busy','true');
 try{
  render(host,await getProfile());
 }catch{
  host.replaceChildren(element('p','Couldn’t load My profile. Switch back to Coaching and reopen it to retry.'));
 }finally{host.removeAttribute('aria-busy');}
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
 finally{host.removeAttribute('aria-busy');}
}
function install(){
 const host=doc.getElementById('my-coaching-profile');
 const work=doc.getElementById('coaching-work');
 const controls=doc.querySelectorAll('[data-coaching-view]');
 if(!host||!work)return;
 const header=doc.getElementById('workspace-profile-header');
 const showHeader=()=>{if(header&&!header.dataset.loaded)getProfile().then(profile=>{renderHeader(header,profile);header.dataset.loaded='true';}).catch(()=>{});};
 if(!doc.getElementById('coaching-panel')?.hidden)showHeader();
 doc.addEventListener('workbench-view-change',event=>{
  if(['coaching','insights','teamusage'].includes(event.detail.lane))showHeader();
  if(event.detail.lane==='teamusage'){
   const usage=doc.querySelector('[data-personal-usage]');
   if(usage&&!usage.hasAttribute('aria-busy'))renderUsage(usage);
  }
 });
 const usage=doc.querySelector('[data-personal-usage]');
 if(usage&&!doc.getElementById('teamusage-panel')?.hidden)renderUsage(usage);
 for(const button of controls)button.addEventListener('click',()=>{
  const showProfile=button.dataset.coachingView==='profile';
  if(showProfile===!host.hidden)return;
  host.hidden=!showProfile;
  work.hidden=showProfile;
  for(const control of controls)control.setAttribute('aria-pressed',String(control===button));
  if(showProfile&&!host.hasAttribute('aria-busy'))load(host);
 });
 const openFromSchedule=()=>{
  if(root.location.hash!=='#profile')return;
  doc.getElementById('tab-coaching')?.click();
  doc.querySelector('[data-coaching-view="profile"]')?.click();
 };
 openFromSchedule();
 root.addEventListener('hashchange',openFromSchedule);
}
doc.addEventListener('DOMContentLoaded',install);
root.WorkbenchCoachingProfile={render,renderHeader,renderUsage};
})(globalThis);
