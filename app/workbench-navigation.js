(function(root){
'use strict';
const primaryLanes=['external','internal','coaching','insights'];
const resolve=value=>value==='career'?'internal':value;
function install({document:doc,select}){
 const byId=id=>doc.getElementById(id),primary=doc.querySelector('.work-navigation .tabs');
 if(!primary||!byId('insights-panel'))return {resolve,sync(){},primaryLanes};
 const make=(tag,attributes={},text)=>{const node=doc.createElement(tag);for(const [key,value] of Object.entries(attributes))node.setAttribute(key,value);if(text)node.textContent=text;return node;};
 const metrics=byId('insights-panel'),overview=make('div',{id:'metrics-main-content'});
 while(metrics.firstChild)overview.append(metrics.firstChild);
 const secondary=make('nav',{'class':'metrics-secondary','aria-label':'Metrics views'});
 const overviewButton=make('button',{type:'button','data-metrics-overview':'','aria-controls':'metrics-main-content'},'Overview');
 secondary.append(overviewButton);
 for(const name of ['operations','teamusage']){
  const button=byId('tab-'+name),panel=byId(name+'-panel');
  if(!button||!panel)continue;
  button.setAttribute('role','button');button.removeAttribute('aria-selected');button.tabIndex=0;
  button.classList.add('quiet-button');if(name==='operations')button.textContent='Diagnostics';panel.setAttribute('role','region');secondary.append(button);metrics.append(panel);
 }
 metrics.prepend(secondary,overview);
 const archive=byId('archive-panel'),archiveTab=byId('tab-archive'),toolbar=make('div',{'class':'archive-navigation'});
 const back=make('button',{type:'button','class':'quiet-button','data-archive-back':''},'Back to work');
 toolbar.append(back);
 if(archiveTab){archiveTab.hidden=false;archiveTab.classList.remove('archive-tab');archiveTab.setAttribute('role','button');archiveTab.removeAttribute('aria-selected');archiveTab.textContent='Archive';toolbar.append(archiveTab);}
 archive?.prepend(toolbar);
 let previousLane='internal';
 for(const name of ['external','internal']){
  const footer=make('div',{'class':'work-lane-footer'}),button=make('button',{type:'button','class':'archive-link','data-open-archive':name,'aria-controls':'archive-panel'},'Open Archive');
  footer.append(button);byId(name+'-panel')?.append(footer);
 }
 const career=byId('career-panel'),careerTab=byId('tab-career');
 if(career){career.setAttribute('role','region');career.setAttribute('aria-label','Optional career suggestions');career.removeAttribute('aria-labelledby');byId('internal-panel')?.insertBefore(career,byId('internal-panel').lastElementChild);}
 if(careerTab){careerTab.hidden=true;careerTab.setAttribute('aria-hidden','true');careerTab.removeAttribute('role');careerTab.removeAttribute('data-lane');career?.before(careerTab);}
 function sync(value){
  value=resolve(value);const inMetrics=['insights','operations','teamusage'].includes(value),active=inMetrics?'insights':value;
  for(const name of primaryLanes){const button=byId('tab-'+name);button.setAttribute('aria-selected',String(name===active));button.tabIndex=name===active?0:-1;}
  metrics.hidden=!inMetrics;overview.hidden=value!=='insights';
  overviewButton.setAttribute('aria-pressed',String(value==='insights'));
  for(const name of ['operations','teamusage']){const button=byId('tab-'+name);button?.removeAttribute('aria-selected');button?.setAttribute('aria-pressed',String(value===name));if(button)button.tabIndex=0;}
  if(career)career.hidden=false;
  if(careerTab)careerTab.hidden=true;
  if(archiveTab){archiveTab.hidden=false;archiveTab.removeAttribute('aria-selected');archiveTab.tabIndex=0;}
  if(['external','internal'].includes(value))previousLane=value;
  back.textContent='Back to '+(previousLane==='external'?'Customer work':'Internal work');
  if(root.CustomEvent&&doc.dispatchEvent)doc.dispatchEvent(new root.CustomEvent('workbench-view-change',{detail:{lane:value}}));
 }
 function updateArchive({items=0,deleted=0}){
  for(const button of doc.querySelectorAll('[data-open-archive]')){button.textContent=items?'Open Archive · '+items:'Recently deleted · '+deleted;button.hidden=!items&&!deleted;button.parentElement.hidden=button.hidden;}
  if(archiveTab){archiveTab.textContent='Archive'+(items?' · '+items:'');archiveTab.setAttribute('aria-label','Archive · '+items+' saved'+(deleted?' · '+deleted+' recently deleted':''));archiveTab.hidden=false;}
 }
 doc.addEventListener('click',event=>{
  const launch=event.target.closest?.('[data-open-archive]');
  if(launch){previousLane=launch.dataset.openArchive;select('archive');back.focus();}
  if(event.target.closest?.('[data-archive-back]')){select(previousLane);doc.querySelector('[data-open-archive="'+previousLane+'"]')?.focus();}
  if(event.target.closest?.('[data-metrics-overview]'))select('insights');
 });
 primary.addEventListener('keydown',event=>{
  if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
  const current=event.target.closest?.('[role="tab"]');if(!current)return;
  event.preventDefault();event.stopImmediatePropagation();
  const i=primaryLanes.indexOf(current.dataset.lane),next=event.key==='Home'?0:event.key==='End'?primaryLanes.length-1:(i+(event.key==='ArrowRight'?1:primaryLanes.length-1))%primaryLanes.length;
  select(primaryLanes[next]);byId('tab-'+primaryLanes[next]).focus();
 },true);
 const api={resolve,sync,primaryLanes,updateArchive};root.WorkbenchNavigation.current=api;return api;
}
root.WorkbenchNavigation={install,resolve,primaryLanes};if(typeof module!=='undefined')module.exports=root.WorkbenchNavigation;
})(typeof globalThis!=='undefined'?globalThis:this);
