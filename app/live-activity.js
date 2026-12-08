(function(root){
'use strict';
const styles=[['orbit','Orbit'],['pulse','Pulse'],['scan','Scan']];
const key='workbench-activity-style';
const mask=name=>'<span class="activity-mark" data-style="'+name+'" aria-hidden="true"></span>';
function install(doc){
 const logo=doc.querySelector('.header-brand .wordmark'),settings=doc.getElementById('settings-panel-general');
 if(!logo)return;
 let style=styles.some(([name])=>name===localStorage.getItem(key))?localStorage.getItem(key):'orbit';
 const badge=doc.createElement('div');badge.className='workbench-activity';
 badge.innerHTML='<button type="button" aria-label="Workbench activity. Switch indicator style."></button><span class="activity-popover" role="tooltip" id="workbench-activity-details"></span>';
 badge.querySelector('button').setAttribute('aria-describedby','workbench-activity-details');
 logo.append(badge);
 let samples;
 if(settings){
  samples=doc.createElement('details');
  samples.innerHTML='<summary>Live activity indicator</summary><div class="activity-previews">'+styles.map(([name,label])=>'<button type="button" class="quiet-button" data-activity-style="'+name+'">'+mask(name)+label+'</button>').join('')+'</div>';
  settings.append(samples);
  samples.addEventListener('click',event=>{const button=event.target.closest('[data-activity-style]');if(button)use(button.dataset.activityStyle);});
 }
 function use(name){
  style=name;localStorage.setItem(key,name);badge.querySelector('button').innerHTML=mask(name);
  for(const sample of samples?.querySelectorAll('[data-activity-style]')||[])sample.setAttribute('aria-pressed',String(sample.dataset.activityStyle===style));
 }
 function paint(value){
  badge.hidden=!value.active;
  const popover=badge.querySelector('.activity-popover');
  popover.replaceChildren();
  const title=doc.createElement('strong');title.textContent='Workbench is running';popover.append(title);
  for(const text of value.updates||[]){const row=doc.createElement('span');row.textContent=text;popover.append(row);}
 }
 let busy=false;
 async function refresh(){
  if(doc.hidden||busy)return;
  busy=true;
  try{
   const response=await root.fetch('/api/live-activity'+(['demo','personal'].includes(new URLSearchParams(root.location.search).get('mode'))?root.location.search:'') ,{cache:'no-store'});
   if(!response.ok)throw Error();
   paint(await response.json());
  }catch(_){paint({active:false});}
  finally{busy=false;}
 }
 badge.querySelector('button').addEventListener('click',()=>use(styles[(styles.findIndex(([name])=>name===style)+1)%styles.length][0]));
 paint({active:true,updates:['Loading Workbench']});use(style);
 void refresh();root.setInterval(refresh,2500);doc.addEventListener('visibilitychange',refresh);
}
if(root.document)root.document.addEventListener('DOMContentLoaded',()=>install(root.document));
})(typeof globalThis!=='undefined'?globalThis:this);
