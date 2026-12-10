(function(root){
'use strict';

function install(doc){
 const recap=doc.getElementById('workbench-weekly-recap');
 const mode=new URLSearchParams(root.location.search).get('mode');
 const modeQuery=['personal','demo'].includes(mode)?'?mode='+mode:'';
 const panel=doc.getElementById('internal-panel');
 if(!recap||!panel)return;
 const key='workbench-product-updates-dispositions';
 let dismissed={};
 try{dismissed=JSON.parse(root.localStorage.getItem(key)||'{}')||{};}catch(_){}
 let loaded='', busy=false, returnFocus, packet, index=0;
 const archive=doc.querySelector('#archive-panel .archive-view');
 const saved=doc.createElement('section');
 saved.className='recap-archived';
 archive?.append(saved);
 const archiveLink=doc.createElement('button');
 archiveLink.type='button';archiveLink.className='archive-link';archiveLink.textContent='Archived Workbench Updates';
 panel.append(archiveLink);
 archiveLink.addEventListener('click',()=>doc.querySelector('#tab-archive')?.click());


 recap.innerHTML='<div class="recap-heading"><div><h2 id="recap-title">Workbench Updates</h2><p data-recap-week></p></div><div class="recap-controls"><button type="button" data-recap-step="-1" aria-label="Previous update">‹</button><output aria-live="polite" data-recap-position></output><button type="button" data-recap-step="1" aria-label="Next update">›</button></div></div><div class="recap-track" aria-label="This week’s updates" tabindex="0"></div><div class="recap-actions"><button type="button" class="quiet-button" data-recap-disposition="archived">Archive</button><button type="button" class="done-button" data-recap-disposition="done"><span aria-hidden="true">✓</span> Mark done</button></div><dialog class="recap-lightbox" aria-labelledby="recap-image-title"><div><h3 id="recap-image-title"></h3><button type="button" class="quiet-button" data-recap-close>Close</button></div><img alt=""></dialog>';
 const track=recap.querySelector('.recap-track');
 const dialog=recap.querySelector('dialog');
 const [previous,next]=recap.querySelectorAll('[data-recap-step]');
 const position=recap.querySelector('[data-recap-position]');

 function controls(){
  previous.disabled=index===0;
  next.disabled=!packet||index>=packet.cards.length-1;
  position.value=(index+1)+' / '+(packet?.cards.length||0);
 }
 function step(direction){
  const updated=index+direction;
  if(!packet||updated<0||updated>=packet.cards.length)return;
  index=updated;draw();
 }
 function persist(){
  root.localStorage.setItem(key,JSON.stringify(dismissed));
  draw();
 }
 function drawArchive(){
  const rows=Object.entries(dismissed).filter(([,status])=>status==='archived').sort().reverse();
  archiveLink.hidden=!rows.length;saved.hidden=!rows.length;
  saved.replaceChildren(...rows.map(([week])=>{
   const row=doc.createElement('div'),title=doc.createElement('strong'),button=doc.createElement('button');
   title.textContent='Workbench Updates · '+week;button.type='button';button.className='quiet-button';
   button.textContent='Restore';button.addEventListener('click',()=>{delete dismissed[week];persist();});
   row.append(title,button);return row;
  }));
 }
 function draw(){
  drawArchive();
  recap.hidden=!packet||Boolean(dismissed[packet.week_of]);
  if(recap.hidden)return;
  const monthDay=new Intl.DateTimeFormat('en-US',{timeZone:'UTC',month:'short',day:'numeric'});
  const start=new Date(packet.week_of+'T12:00:00Z'),end=new Date(start);
  if(!Number.isFinite(start.valueOf()))return;
  end.setUTCDate(start.getUTCDate()+6);
  recap.querySelector('[data-recap-week]').textContent=monthDay.format(start)+'–'+monthDay.format(end);
  const card=packet.cards[index];
   const article=doc.createElement('article');
   article.className='recap-card';
   const button=doc.createElement('button');
   button.type='button';button.className='recap-thumbnail';button.setAttribute('aria-label','Enlarge '+card.title+' screenshot');
   const img=doc.createElement('img');
   img.src='/workbench-recap/'+encodeURIComponent(card.image)+modeQuery;img.alt=card.alt;img.loading='lazy';
   button.append(img);
   button.addEventListener('click',()=>{
    returnFocus=button;
    dialog.querySelector('h3').textContent=card.title;
    const full=dialog.querySelector('img');full.alt=card.alt;full.src=img.src;
    dialog.showModal();
   });
   const title=doc.createElement('h3');title.textContent=card.title;
   const summary=doc.createElement('p');summary.textContent=card.description;
   article.append(button,title,summary);
  track.replaceChildren(article);
  controls();
 }
 async function refresh(){
  if(panel.hidden||doc.hidden||busy)return;
  busy=true;
  try{
   const result=await root.fetch('/api/workbench-recap'+modeQuery,{cache:'no-store'});
   if(!result.ok)return;
   const nextPacket=await result.json();
   if(!Array.isArray(nextPacket.cards)||!nextPacket.cards.length)return;
   const signature=JSON.stringify(nextPacket);
   if(signature!==loaded){index=packet?.week_of===nextPacket.week_of?Math.min(index,nextPacket.cards.length-1):0;packet=nextPacket;loaded=signature;draw();}
  }catch(_){/* Keep the last recap visible during a local server restart. */}
  finally{busy=false;}
 }
 recap.addEventListener('click',event=>{
  const arrow=event.target.closest('[data-recap-step]');
  if(arrow)step(Number(arrow.dataset.recapStep));
  const disposition=event.target.closest('[data-recap-disposition]');
  if(disposition&&packet){dismissed[packet.week_of]=disposition.dataset.recapDisposition;persist();}
  if(event.target===dialog||event.target.closest('[data-recap-close]'))dialog.close();
 });
 root.addEventListener('storage',event=>{if(event.key===key){dismissed=JSON.parse(event.newValue||'{}');draw();}});
 track.addEventListener('keydown',event=>{
  if(!['ArrowLeft','ArrowRight'].includes(event.key)||event.altKey||event.metaKey)return;
  event.preventDefault();step(event.key==='ArrowRight'?1:-1);
 });
 dialog.addEventListener('close',()=>{if(returnFocus?.isConnected)returnFocus.focus();});
 drawArchive();
 doc.addEventListener('workbench-view-change',event=>{if(event.detail?.lane==='internal'){void refresh();controls();}});
 root.addEventListener('focus',refresh);
 void refresh();
}
root.document?.addEventListener('DOMContentLoaded',()=>install(root.document));
})(globalThis);
