(function(root){
'use strict';

function install(doc){
 const sprocket=doc.querySelector('.header-brand .workbench-sprocket');
 if(!sprocket||typeof sprocket.animate!=='function')return;
 const brand=sprocket.closest('.header-brand');
 const bounds=sprocket.getBBox();
 const hit=doc.createElementNS('http://www.w3.org/2000/svg','rect');
 for(const key of ['x','y','width','height'])hit.setAttribute(key,bounds[key]);
 hit.setAttribute('fill','transparent');
 hit.setAttribute('aria-hidden','true');
 hit.classList.add('sprocket-hover-target');
 sprocket.after(hit);
 sprocket.style.transformBox='view-box';
 sprocket.style.transformOrigin='1252.33370681px -265.40700869px';

 const reduced=root.matchMedia('(prefers-reduced-motion: reduce)');
 const active=()=>Boolean(brand.querySelector('[data-live-showing]'));
 let turn;
 function spin(){
  if(doc.hidden||reduced.matches||active()||turn?.playState==='running')return;
  turn=sprocket.animate([{transform:'rotate(0turn)'},{transform:'rotate(1turn)'}],
      {duration:780,easing:'cubic-bezier(.24,.63,.37,1)',iterations:1});
 }
 hit.addEventListener('pointerenter',spin);
 const observer=new root.MutationObserver(()=>{if(active())turn?.cancel();});
 observer.observe(brand,{attributes:true,subtree:true,attributeFilter:['data-live-showing']});
 function welcome(){
  if(doc.hidden)return;
  doc.removeEventListener('visibilitychange',welcome);
  root.requestAnimationFrame(()=>root.setTimeout(spin,2000));
 }
 if(doc.hidden)doc.addEventListener('visibilitychange',welcome);
 else welcome();
}
root.document?.addEventListener('DOMContentLoaded',()=>install(root.document));
})(globalThis);
