/* Keep the same controls when an active card expands or collapses. */
globalThis.WorkbenchCardActions=(()=>{
 const footerFor=card=>card.querySelector(':scope > .card-footer-actions');
 const primaryFor=card=>card.querySelector('.task-row-controls');
 function place(card){
  const primary=primaryFor(card),footer=footerFor(card);
  if(!primary||!footer)return;
  const collapsed=card.querySelector(':scope > details.compact-summary:not([open])');
  if(collapsed){
   if(primary.parentElement!==card)card.insertBefore(primary,footer);
  }else if(primary.parentElement!==footer)footer.append(primary);
 }
 function mount(data){
  WorkbenchOrder.decorateSkipControls(document);
  WorkbenchArchive.decorate(document);
  for(const card of document.querySelectorAll('#external-work [data-task-card],#internal-work [data-task-card]')){
   const footer=footerFor(card),primary=primaryFor(card);
   if(!footer||!primary)continue;
   footer.classList.add('work-card-footer');
   if(primary.dataset.layoutReady!=='true'){
    primary.dataset.layoutReady='true';
    const done=primary.querySelector('[data-done]');
    if(done)done.type='button';
    const demo=card.querySelector('.demo-build-actions');
    if(demo)primary.insertBefore(demo,done);
    const code=data.task_references?.[card.dataset.taskCard];
    let context=card.querySelector('.first-touch-context,.decision-brief > details.more-context,.decision-body > details.more-context,.demo-build-body > details:last-child');
    if(context){
     const summary=context.querySelector(':scope > summary');
     if(context.matches('.first-touch-context')){
      for(const warning of summary.querySelectorAll('small')){
       summary.title=warning.textContent;
       summary.after(warning);
      }
      summary.textContent='More context';
     }
     if(!context.id)context.id='context-'+card.dataset.taskCard;
     context.classList.add('card-context');
     footer.prepend(context);
    }
    if(code){
     const reference=document.createElement('button');
     reference.type='button';reference.className='work-task-reference';reference.dataset.taskReference=code;
     reference.textContent=code;reference.title='Copy task reference for Codex';
     footer.insertBefore(reference,footer.querySelector('[data-archive-card]'));
    }
   }
   place(card);
  }
 }
 document.addEventListener('toggle',event=>{
  if(event.target.matches?.('details.compact-summary'))place(event.target.parentElement);
 },true);
 return {mount};
})();
