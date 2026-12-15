(function(root){
'use strict';
const primaryLanes=['external','internal','coaching'];
const contributorTabs={metrics:'Metrics',pipeline:'Pipeline',highlights:'Highlights',meetings:'1:1'};
const resolve=value=>value==='career'?'internal':value==='operations'?'insights':value;
function fitDayTray(doc){
 const header=doc.querySelector('.compact-header');
 if(!header)return;
 function measure(){
  const anchor=doc.querySelector('.wb-desktop-trays, .workspace');
  if(anchor){
   const top=anchor.getBoundingClientRect().top+(root.scrollY||0);
   doc.documentElement.style.setProperty('--wb-day-top',Math.max(0,top)+'px');
  }
 }
 measure();
 root.addEventListener('resize',measure);
 if(root.ResizeObserver){
  const observer=new root.ResizeObserver(measure);
  observer.observe(header);
  const reviewNotice=doc.getElementById('nightly-review-notice');
  if(reviewNotice)observer.observe(reviewNotice);
 }
}
function install({document:doc,select}){
 const byId=id=>doc.getElementById(id),primary=doc.querySelector('.work-navigation .tabs');
 if(!primary||!byId('insights-panel'))return {resolve,sync(){},primaryLanes};
 const make=(tag,attributes={},text)=>{const node=doc.createElement(tag);for(const [key,value] of Object.entries(attributes))node.setAttribute(key,value);if(text)node.textContent=text;return node;};
 const metrics=byId('insights-panel'),overview=make('div',{id:'metrics-main-content'});
 const profile=byId('coaching-panel'),coaching=make('div',{id:'profile-coaching-content'});
 const profileTab=byId('tab-coaching');
 const metricsTab=byId('tab-insights');
 while(profile.firstChild)coaching.append(profile.firstChild);
 const banner=make('div',{class:'workspace-profile-banner'});
 const profileHeader=make('header',{id:'workspace-profile-header',class:'workspace-profile-header'});
 profileHeader.append(make('h2',{},'My profile'));
 const secondary=make('nav',{'class':'metrics-secondary workspace-profile-nav','aria-label':'Profile views'});
 const sections=Object.entries(contributorTabs).filter(([key])=>key!=='metrics').map(([key,label])=>
  make('button',{id:'profile-'+key+'-tab',type:'button',
                'aria-controls':coaching.id,'data-contributor-section':key},label));
 let section='meetings';
 profileTab.textContent='My profile';
 metricsTab.textContent='Metrics';
 metricsTab.setAttribute('role','button');metricsTab.removeAttribute('aria-selected');
 secondary.append(metricsTab,...sections);
 while(metrics.firstChild)overview.append(metrics.firstChild);
 for(const name of ['teamusage']){
  const button=byId('tab-'+name),panel=byId(name+'-panel');
  if(!button||!panel)continue;
  button.setAttribute('role','button');button.removeAttribute('aria-selected');button.tabIndex=0;
  button.classList.add('quiet-button','profile-usage-link');panel.setAttribute('role','region');metrics.prepend(button);metrics.append(panel);
 }
 const usageControls=byId('teamusage-panel')?make('div',{id:'workbench-usage-controls',hidden:''}):null;
 metrics.prepend(overview);
 metrics.setAttribute('role','region');metrics.setAttribute('aria-labelledby','tab-insights');
 banner.append(profileHeader,secondary);
 profile.append(banner);
 if(usageControls)profile.append(usageControls);
 profile.append(coaching,metrics);
 profileTab.addEventListener('click',event=>{event.stopImmediatePropagation();select('insights');},true);
 for(const button of sections)button.addEventListener('click',()=>{section=button.dataset.contributorSection;select('coaching');});
 const archive=byId('archive-panel'),archiveTab=byId('tab-archive'),toolbar=make('div',{'class':'archive-navigation'});
 const back=make('button',{type:'button','class':'quiet-button','data-archive-back':''},'Back to work');
 toolbar.append(back);
 if(archiveTab){archiveTab.hidden=false;archiveTab.classList.remove('archive-tab');archiveTab.setAttribute('role','button');archiveTab.removeAttribute('aria-selected');archiveTab.textContent='Archive';toolbar.append(archiveTab);}
 archive?.prepend(toolbar);
 let previousLane='internal';
 for(const name of ['external','internal']){
  const footer=make('div',{'class':'work-lane-footer'}),button=make('button',{type:'button','class':'archive-link','data-open-archive':name,'aria-controls':'archive-panel'},'Open Archive');
  button.hidden=true;
  footer.append(button);byId(name+'-panel')?.append(footer);
 }
 const career=byId('career-panel'),careerTab=byId('tab-career');
 if(career){career.setAttribute('role','region');career.setAttribute('aria-label','Optional career suggestions');career.removeAttribute('aria-labelledby');byId('internal-panel')?.insertBefore(career,byId('internal-panel').lastElementChild);}
 if(careerTab){careerTab.hidden=true;careerTab.setAttribute('aria-hidden','true');careerTab.removeAttribute('role');careerTab.removeAttribute('data-lane');career?.before(careerTab);}
 function sync(value){
  value=resolve(value);const inMetrics=['insights','teamusage'].includes(value),active=inMetrics?'coaching':value;
  for(const name of primaryLanes){const button=byId('tab-'+name);button.setAttribute('aria-selected',String(name===active));button.tabIndex=name===active?0:-1;}
  profile.hidden=active!=='coaching';coaching.hidden=value!=='coaching';
  metrics.hidden=!inMetrics;overview.hidden=value!=='insights';
  for(const button of sections)button.setAttribute('aria-pressed',String(value==='coaching'&&button.dataset.contributorSection===section));
  metricsTab.removeAttribute('aria-selected');metricsTab.setAttribute('aria-pressed',String(value==='insights'));metricsTab.tabIndex=0;
  if(usageControls)usageControls.hidden=value!=='teamusage';
  for(const name of ['teamusage']){const button=byId('tab-'+name);button?.removeAttribute('aria-selected');button?.setAttribute('aria-pressed',String(value===name));if(button)button.tabIndex=0;}
  if(career)career.hidden=false;
  if(careerTab)careerTab.hidden=true;
  if(archiveTab){archiveTab.hidden=false;archiveTab.removeAttribute('aria-selected');archiveTab.tabIndex=0;}
  if(['external','internal'].includes(value))previousLane=value;
  back.textContent='Back to '+(previousLane==='external'?'Customer work':'Internal work');
  if(root.CustomEvent&&doc.dispatchEvent)doc.dispatchEvent(new root.CustomEvent('workbench-view-change',{detail:{lane:value,section}}));
 }
 function updateArchive({items=0,deleted=0}){
  for(const button of doc.querySelectorAll('[data-open-archive]')){
   button.hidden=!(items||deleted);
   button.textContent=items?'Open Archive · '+items:deleted?'Recently deleted · '+deleted:'Open Archive';
  }
  if(archiveTab){archiveTab.textContent='Archive'+(items?' · '+items:'');archiveTab.setAttribute('aria-label','Archive · '+items+' saved'+(deleted?' · '+deleted+' recently deleted':''));archiveTab.hidden=false;}
 }
 doc.addEventListener('click',event=>{
  const launch=event.target.closest?.('[data-open-archive]');
  if(launch){previousLane=launch.dataset.openArchive;select('archive');back.focus();}
  if(event.target.closest?.('[data-archive-back]')){
   select(previousLane);
   const launcher=doc.querySelector('[data-open-archive="'+previousLane+'"]');
   (launcher?.hidden?byId('tab-'+previousLane):launcher)?.focus();
  }
 });
 primary.addEventListener('keydown',event=>{
  if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
  const current=event.target.closest?.('[role="tab"]');if(!current)return;
  event.preventDefault();event.stopImmediatePropagation();
  const i=primaryLanes.indexOf(current.dataset.lane),next=event.key==='Home'?0:event.key==='End'?primaryLanes.length-1:(i+(event.key==='ArrowRight'?1:primaryLanes.length-1))%primaryLanes.length;
  const target=primaryLanes[next];
  select(target==='coaching'?'insights':target);byId('tab-'+target).focus();
 },true);
 const api={resolve,sync,primaryLanes,updateArchive};root.WorkbenchNavigation.current=api;return api;
}
root.WorkbenchNavigation={install,resolve,primaryLanes,contributorTabs};if(typeof module!=='undefined')module.exports=root.WorkbenchNavigation;
if(root.document?.readyState==='loading')root.document.addEventListener('DOMContentLoaded',()=>fitDayTray(root.document),{once:true});
else if(root.document)fitDayTray(root.document);
})(typeof globalThis!=='undefined'?globalThis:this);
