(function(root){
'use strict';
const levels=['all','quick','medium','extended'];
const descriptions={all:'All tasks · priority order',quick:'Simple · under 5 minutes',
 medium:'Medium · 5–30 minutes',extended:'Hard · over 30 minutes',unestimated:'No time estimate'};
const selection={external:'all',internal:'all'};
let context, filter, tooltip, anchor;
function effort(task){
 const minutes=task.effort_minutes??task.effort?.minutes;
 const estimate=typeof minutes==='number'&&minutes>0?minutes:null;
 const level=estimate?(estimate<5?'quick':estimate<=30?'medium':'extended'):
  levels.slice(1).includes(task.effort_level)?task.effort_level:
   task.demo_build?'extended':task.external_view==='first-touchpoints'?'quick':'unestimated';
 return {level,label:estimate?'Estimated '+estimate+' min':descriptions[level]};
}
function hide(){tooltip.hidden=true;anchor=null}
function show(element){
 if(!element?.dataset.estimate)return;
 anchor=element;tooltip.textContent=element.dataset.estimate;tooltip.hidden=false;
 const r=element.getBoundingClientRect(),t=tooltip.getBoundingClientRect();
 tooltip.style.left=Math.max(8,Math.min(root.innerWidth-t.width-8,r.right-t.width))+'px';
 tooltip.style.top=(r.top+29+t.height<=root.innerHeight-8?r.top+29:Math.max(8,r.top-t.height-7))+'px';
}
function apply(){
 if(!context)return;
 const level=selection[context.lane];
 filter.hidden=!level;
 if(level){
  filter.dataset.effort=level;
  filter.dataset.estimate='Complexity filter · '+descriptions[level];
  filter.setAttribute('aria-label',filter.dataset.estimate);
 }
 for(const card of document.querySelectorAll('[data-task-card]')){
  const task=context.task(card.dataset.taskCard);
  if(!task)continue;
  const {level:kind,label}=effort(task);
  let cap=card.querySelector(':scope > .work-effort-cap');
  if(!cap){
   cap=document.createElement('span');cap.className='work-effort-cap';
   cap.tabIndex=0;card.append(cap);
  }
  cap.dataset.effort=kind;cap.dataset.estimate=label;
  cap.setAttribute('aria-label',label);
  card.toggleAttribute('data-effort-hidden',Boolean(level&&level!=='all'&&kind!==level));
 }
 const panel=document.getElementById(context.lane+'-panel');
 if(panel&&level){
  let empty=panel.querySelector('[data-effort-empty]');
  if(!empty){empty=document.createElement('p');empty.dataset.effortEmpty='';empty.textContent='No tasks at this complexity.';panel.append(empty);}
  empty.hidden=level==='all'||Boolean(panel.querySelector('[data-task-card]:not([hidden],[data-effort-hidden])'));
 }
}
async function copy(text,notice){
 try{await root.navigator.clipboard.writeText(text);context.notify(notice);return true}
 catch(_){context.notify('Clipboard unavailable.');return false}
}
function install(){
 filter=document.createElement('button');filter.type='button';filter.className='work-effort-filter';filter.hidden=true;
 document.querySelector('.compact-header').append(filter);
 tooltip=document.createElement('span');tooltip.className='work-effort-tooltip';tooltip.hidden=true;tooltip.setAttribute('aria-hidden','true');document.body.append(tooltip);
 filter.addEventListener('click',()=>{const lane=context.lane;selection[lane]=levels[(levels.indexOf(selection[lane])+1)%levels.length];apply();show(filter)});
 document.addEventListener('pointerover',event=>show(event.target.closest('.work-effort-cap,.work-effort-filter')));
 document.addEventListener('pointerout',event=>{if(anchor?.contains(event.target)&&!anchor.contains(event.relatedTarget))hide()});
 document.addEventListener('focusin',event=>show(event.target.closest('.work-effort-cap,.work-effort-filter')));
 document.addEventListener('focusout',event=>{if(event.target===anchor)hide()});
 root.addEventListener('resize',hide);root.addEventListener('scroll',hide,true);
 document.addEventListener('click',event=>{
  const task=event.target.closest('[data-task-reference]');
  if(task){event.preventDefault();void copy(task.dataset.taskReference,'Task reference copied');}
 });
}
root.WorkbenchCompact={mount(value){if(!filter)install();context=value;apply()},refresh:apply};
})(globalThis);
