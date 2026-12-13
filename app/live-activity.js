(function(root){
'use strict';

const viewBoxScale=8.39161;
const origin={x:381.297,y:-995.037};
// The two upper terminals and the lower terminal of the wordmark's sprocket.
const terminals=[[15.46,.9],[103.797,5.0],[53.53,147.5]];
const mode=new URLSearchParams(root.location.search).get('mode');
const modeQuery=['personal','demo'].includes(mode)?'?mode='+mode:'';
const sockets=[[122,7],[92,7],[95,38]];
const signalArt=`<g class="wired-pod">
<circle class="wired-case" cx="107" cy="22" r="20"/>
<circle class="wired-halo" cx="107" cy="22" r="19.7"/>
<circle class="wired-flywheel" cx="107" cy="22" r="19.5"/>
<image href="/branding/openai-blossom-white.svg" x="83" y="-2" width="48" height="48"/></g>`;

function install(doc){
 const logo=doc.querySelector('.header-brand .wordmark');
 const wordmark=logo?.querySelector('svg');
 if(!wordmark)return;
 let status=null,busy=false;
 const brandline=doc.createElement('div');
 brandline.className='activity-brandline';
 logo.before(brandline);brandline.append(logo);
 const badge=doc.createElement('div');
 badge.className='workbench-live-sign';
 badge.hidden=true;
 badge.setAttribute('aria-label','Workbench updating');
 badge.setAttribute('aria-describedby','workbench-activity-details');
 badge.innerHTML=`<span class="activity-job" hidden></span><svg class="live-signal" viewBox="81 -2 52 48" aria-hidden="true">${signalArt}</svg><time class="activity-runtime" aria-label="Elapsed time" hidden></time><span id="workbench-activity-details" class="activity-popover" role="tooltip"></span>`;
 brandline.append(badge);
 const signal=badge.querySelector('.live-signal');
 const job=badge.querySelector('.activity-job'), runtime=badge.querySelector('.activity-runtime'), popover=badge.querySelector('.activity-popover');
 const cables=doc.createElementNS('http://www.w3.org/2000/svg','svg');
 cables.setAttribute('class','wired-cables');cables.setAttribute('aria-hidden','true');
 cables.innerHTML=terminals.map(()=>'<g><path class="wired-line" pathLength="100"/><path class="wired-travel wired-travel-forward" pathLength="100"/><path class="wired-travel wired-travel-back" pathLength="100"/></g>').join('');
 brandline.append(cables);

 function measure(){
  if(badge.hidden)return;
  const markMatrix=wordmark.getScreenCTM(),panelMatrix=signal.getScreenCTM(),lineMatrix=cables.getScreenCTM();
  if(!markMatrix||!panelMatrix||!lineMatrix)return;
  const inverse=lineMatrix.inverse(),word=wordmark.getBoundingClientRect();
  const point=(x,y,matrix)=>{
   const p=new root.DOMPoint(x,y).matrixTransform(matrix).matrixTransform(inverse);
   return [p.x,p.y];
  };
  const header=brandline.closest('.compact-header').getBoundingClientRect();
  const upperRail=word.top-9;
  Array.from(cables.children).forEach((group,i)=>{
   const [x,y]=point(origin.x+terminals[i][0]*viewBoxScale,origin.y+terminals[i][1]*viewBoxScale,markMatrix);
   const [endX,endY]=point(sockets[i][0],sockets[i][1],panelMatrix);
   const edge=i<2?Math.max(header.top+5+i*6,upperRail-(1-i)*7):word.bottom+9;
   const rail=new root.DOMPoint(word.left,edge).matrixTransform(inverse).y;
   const tail=i===0?endX+7:i===1?endX-7:endX-6;
   const d=`M ${x} ${y} Q ${x} ${rail} ${x+7} ${rail} H ${tail-6} Q ${tail} ${rail} ${tail} ${rail+(endY-rail)*.65} Q ${tail} ${endY} ${endX} ${endY}`;
   for(const path of group.children)path.setAttribute('d',d);
  });
 }
 const observer=new root.ResizeObserver(measure);
 observer.observe(brandline);observer.observe(wordmark);observer.observe(signal);
 let paintedDetails;
 function paint(){
  const showing=status?.active===true;
  const visibilityChanged=badge.hidden===showing;
  brandline.toggleAttribute('data-live-showing',showing);
  badge.hidden=!showing;badge.tabIndex=showing?0:-1;
  const kind=showing?status.kind||'Workbench updating':'';
  job.textContent=({'5:30 review':'Daily Review','Do for me check':'DFY job running'})[kind]||kind;
  job.hidden=!showing;
  paintClock();
  if(visibilityChanged)measure();
  const lines=showing?[job.textContent,...(status.updates||[])]:[];
  const detail=JSON.stringify(lines);
  if(detail===paintedDetails)return;
  paintedDetails=detail;
  popover.replaceChildren(...lines.map((text,i)=>{
   const line=doc.createElement(i===0?'strong':'span');line.textContent=text;return line;
  }));
 }
 function paintClock(){
  const start=Date.parse(status?.started_at||'');
  runtime.hidden=!(status?.active===true&&Number.isFinite(start));
  if(runtime.hidden)return;
  const seconds=Math.max(0,Math.floor((Date.now()-start)/1000));
  const minute=Math.floor(seconds/60),digits=value=>String(value).padStart(2,'0');
  runtime.textContent=(minute>=60?Math.floor(minute/60)+':'+digits(minute%60):minute)+':'+digits(seconds%60);
 }
 let poll,clock;
 function pause(){
  root.clearTimeout(poll);root.clearInterval(clock);
  poll=clock=undefined;
 }
 function schedule(){
  if(doc.hidden){pause();return;}
  if(busy)return;
  root.clearTimeout(poll);
  const active=status?.active||status?.manual_review?.active||doc.getElementById('manual-review-run')?.dataset.running==='true';
  poll=root.setTimeout(refresh,active?2500:30000);
  if(runtime.hidden){root.clearInterval(clock);clock=undefined;}
  else if(clock===undefined)clock=root.setInterval(paintClock,1000);
 }
 async function refresh(){
  if(doc.hidden||busy)return;
  busy=true;
  try{
   const response=await root.fetch('/api/live-activity'+modeQuery,{cache:'no-store'});
   status=response.ok?await response.json():null;
  }catch(_){status=null;}
  finally{
   busy=false;
   if(!doc.hidden){
    paint();
    doc.dispatchEvent(new root.CustomEvent('workbench-live-activity',{detail:status}));
   }
   schedule();
  }
 }
 function resume(){
  pause();
  // Browsers commonly deliver visibilitychange and focus together.
  if(!doc.hidden&&!busy)poll=root.setTimeout(refresh,100);
 }
 doc.addEventListener('visibilitychange',resume);
 root.addEventListener('focus',resume);
 root.addEventListener('pagehide',pause);
 root.addEventListener('pageshow',event=>{if(event.persisted)resume();});
 // A locally started daily review should never wait for the next idle check.
 doc.getElementById('manual-review-run')?.addEventListener('click',()=>root.queueMicrotask(schedule));
 void refresh();
}
root.document?.addEventListener('DOMContentLoaded',()=>install(root.document));
})(globalThis);
