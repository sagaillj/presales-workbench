'use strict';
window.WorkbenchDailyRecap = (() => {
  const icons = {
    calls:'<path d="M6 3h4l2 5-3 2a13 13 0 0 0 5 5l2-3 5 2v4a2 2 0 0 1-2 2A17 17 0 0 1 4 5a2 2 0 0 1 2-2Z"/>',
    feedback:'<path d="M4 4h16v12H8l-4 4V4Z"/><path d="M8 9h8m-8 3h5"/>',
    deal:'<path d="M6 3h9l4 4v14H6V3Zm8 0v5h5M9 12h7m-7 4h7"/>',
    prep:'<rect x="3" y="4" width="18" height="13" rx="2"/><path d="m10 8 5 2.5-5 2.5V8Zm-3 13h10m-5-4v4"/>',
    tasks:'<path d="M8 5h12M8 12h12M8 19h12M3 5l1 1 2-2m-3 8 1 1 2-2m-3 8 1 1 2-2"/>',
    tech_win:'<path d="M8 4h8v5a4 4 0 0 1-8 0V4Zm0 2H4v2a4 4 0 0 0 4 4m8-6h4v2a4 4 0 0 1-4 4m-4 1v6m-4 1h8"/>',
    calendar:'<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M8 3v4m8-4v4m-7 8 2 2 4-4"/>',
    tabs:'<rect x="3" y="6" width="16" height="14" rx="2"/><path d="M7 6V4h14v11m-18-5h16m-11 3 5 5m0-5-5 5"/>',
    tray:'<rect x="2.4" y="3.6" width="19.2" height="16.8" rx="2.4"/><path d="M14.4 3.6v16.8m2.4-12h2.4m-2.4 3.6h2.4"/>',
    time:'<circle cx="12" cy="12" r="8"/><path d="M12 7v5l3 2"/>',
    complete:'<path d="m5 12 4 4L19 6"/>',
    attention:'<path d="M12 7v6m0 4h.01M4 19h16L12 4 4 19Z"/>'
  };
  const statusLabels={complete:'Run complete',partial:'Partially complete',attention:'Run stopped'};
  function statusLabel(run){
    if(run.required_work_pending)return 'Required work unfinished';
    if(run.status==='complete'&&run.partial)return 'Complete with source limits';
    return statusLabels[run.status]||'Run saved';
  }
  const seenKey='workbench-daily-recap-seen-v2';
  const morningKey='workbench-daily-recap-morning';
  const seenNow=new Set();
  let endpoint, history, trayToggle, tray, setTrayOpen, reportDialog, runs=[], busy=false, closing=false, wasActive=false, returnFocus, recapMorning;

  function element(tag,text,css){
    const node=document.createElement(tag);
    if(text)node.textContent=text;
    if(css)node.className=css;
    return node;
  }
  function icon(name){
    const node=element('span',null,'recap-icon');
    node.setAttribute('aria-hidden','true');
    if(name==='email'||name==='deal'){
      const logo=element('img');logo.alt='';logo.src=name==='email'?'/branding/gmail-icon.svg':'/branding/hubspot-sprocket.svg';node.append(logo);
    }else{
      node.innerHTML=`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${icons[name]||icons.tasks}</svg>`;
    }
    return node;
  }
  function dateLabel(run){
    return new Intl.DateTimeFormat('en-US',{month:'long',day:'numeric',timeZone:'UTC'}).format(new Date(run.date+'T00:00:00Z'));
  }
  function finishedLabel(run){
    return new Intl.DateTimeFormat('en-US',{hour:'numeric',minute:'2-digit'}).format(new Date(run.finished_at));
  }
  function timeLabel(minutes){
    if(minutes<60)return `${minutes} min`;
    const hours=Math.floor(minutes/60),rest=minutes%60;
    return rest?`${hours} hr ${rest} min`:`${hours} hr`;
  }
  function statusBadge(run){
    const badge=element('span',null,'recap-status');
    badge.dataset.status=run.status;
    badge.append(icon(run.status==='complete'?'complete':'attention'),element('span',statusLabel(run)));
    return badge;
  }
  function isSeen(id){
    try{return seenNow.has(id)||JSON.parse(localStorage.getItem(seenKey)||'[]').includes(id);}
    catch(_){return seenNow.has(id);}
  }
  function remember(id){
    seenNow.add(id);
    try{
      const ids=JSON.parse(localStorage.getItem(seenKey)||'[]');
      localStorage.setItem(seenKey,JSON.stringify([id,...ids.filter(value=>value!==id)].slice(0,90)));
    }catch(_){}
  }
  function ensureTray(){
    history=document.getElementById('daily-recap-history');
    trayToggle=document.getElementById('sidebar-toggle')||document.getElementById('recap-tray-toggle');
    if(history){
      tray=document.getElementById('day-sidebar');
      setTrayOpen=open=>{
        if(trayToggle&&(trayToggle.getAttribute('aria-expanded')==='true')!==open)trayToggle.click();
        if(open){
          const completed=document.getElementById('timeline-completed');
          if(completed?.getAttribute('aria-selected')!=='true')completed?.click();
        }
      };
      return;
    }
    const tools=document.querySelector('.manager-controls');
    if(!tools)return;
    trayToggle=element('button',null,'sidebar-toggle');
    trayToggle.id='recap-tray-toggle';trayToggle.type='button';trayToggle.title='Completed work';
    trayToggle.setAttribute('aria-label','Completed work');trayToggle.setAttribute('aria-controls','recap-manager-tray');
    trayToggle.setAttribute('aria-expanded','false');trayToggle.append(icon('tray'));tools.append(trayToggle);
    tray=element('aside',null,'recap-manager-tray');tray.id='recap-manager-tray';tray.hidden=true;
    tray.setAttribute('aria-label','Completed work');
    const head=element('header');
    const close=element('button','×','recap-close');close.type='button';close.setAttribute('aria-label','Close Completed work');
    head.append(element('h2','Completed work'),close);tray.append(head);
    history=element('div');history.id='daily-recap-history';tray.append(history);document.body.append(tray);
    const preference='workbench-manager-completed-tray';
    setTrayOpen=open=>{
      tray.hidden=!open;trayToggle.setAttribute('aria-expanded',String(open));
      try{localStorage.setItem(preference,open?'open':'closed');}catch(_){}
    };
    try{setTrayOpen(localStorage.getItem(preference)==='open');}catch(_){}
    trayToggle.addEventListener('click',()=>setTrayOpen(tray.hidden));
    close.addEventListener('click',()=>{setTrayOpen(false);trayToggle.focus();});
    tray.addEventListener('keydown',event=>{if(event.key==='Escape'&&!reportDialog?.open){setTrayOpen(false);trayToggle.focus();}});
  }
  function renderHistory(){
    if(!history)return;
    const earlierWasOpen=history.querySelector('.recap-history-earlier')?.open;
    const group=element('section',null,'recap-history');
    if(runs.length)group.append(element('h3','Workbench runs'));
    const earlier=element('details',null,'recap-history-earlier');
    earlier.open=Boolean(earlierWasOpen);
    earlier.append(element('summary','Earlier runs'));
    for(const [index,run] of runs.entries()){
      const row=element('section',null,'recap-history-run');
      row.dataset.runId=run.run_id;
      const replay=element('button',null,'recap-history-open');replay.type='button';
      replay.setAttribute('aria-label','Open recap for '+dateLabel(run)+' at '+finishedLabel(run));
      replay.append(icon(run.status==='complete'?'complete':'attention'),element('span',dateLabel(run)+' · '+finishedLabel(run)),element('small',statusLabel(run)));
      replay.addEventListener('click',()=>openReport(run,replay));
      const body=element('div',null,'recap-history-body');
      const list=element('ul');
      for(const card of run.cards)list.append(element('li',card.title));
      if(run.cards.length)body.append(list);
      else body.append(element('p',run.status==='complete'?'No verified actions to show.':'Open the run to see what needs attention.'));
      row.append(replay,body);(index<4?group:earlier).append(row);
    }
    if(runs.length>4)group.append(earlier);
    if(!runs.length&&trayToggle?.id==='recap-tray-toggle')group.append(element('p','No Workbench runs yet.'));
    history.replaceChildren(group);
  }
  function actionCard(card){
    const box=element('article',null,'recap-metric');box.dataset.kind=card.kind;
    box.title=card.detail;
    const head=element('div',null,'recap-metric-icon');head.append(icon(card.kind));box.append(head);
    if(Number.isInteger(card.count)){
      box.append(element('strong',String(card.count),'recap-number'),element('h3',card.label));
    }else box.append(element('h3',card.title,'recap-word-metric'));
    const information=element('details',null,'recap-metric-information');
    const summary=element('summary','Details');
    const content=element('div',null,'recap-metric-detail');content.append(element('p',card.detail));
    if(card.estimated_minutes)content.append(element('p',`About ${timeLabel(card.estimated_minutes)} saved on this action group.`));
    if(card.links?.length){
      const links=element('div',null,'daily-recap-links');
      for(const destination of card.links){
        const link=element('a',destination.label);link.href=destination.url;link.rel='noreferrer noopener';link.target='_blank';links.append(link);
      }
      content.append(links);
    }
    information.append(summary,content);box.append(information);return box;
  }
  function detailsFor(run){
    const contents=element('div',null,'recap-run-details');
    const attention=run.attention||[],manual=run.manual||[];
    if(attention.length||manual.length){
      const area=element('section',null,'recap-attention');
      area.append(element('h3','Needs attention'));
      const items=element('ul');
      for(const issue of attention)items.append(element('li',`${issue.label} · ${issue.detail||issue.state}`));
      area.append(items);
      if(manual.length){
        area.append(element('h4','Your next steps'));
        const list=element('ul');for(const action of manual)list.append(element('li',action));area.append(list);
      }
      contents.append(area);
    }else if(run.partial){
      contents.append(element('p','The run finished with some source coverage limits.','recap-coverage'));
    }
    if(run.can_retry_reads===true && run.partial && run.run_id){
      const action=element('button','Do this for me','recap-repair');action.type='button';
      const feedback=element('span','Retry only unfinished reads.','recap-copy-feedback');
      feedback.setAttribute('role','status');
      action.addEventListener('click',async()=>{
        if(action.disabled)return;
        action.disabled=true;
        feedback.textContent='Checking the latest review…';
        const url=new URL('/api/manual-review',endpoint);
        if(new URL(endpoint).searchParams.get('mode')==='personal')url.searchParams.set('mode','personal');
        try{
          const response=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({action:'retry_reads',run:run.run_id})});
          const result=await response.json();
          feedback.textContent=result.message||result.error||'Check Review health for the current status.';
          action.disabled=response.ok && ['starting','active'].includes(result.state);
        }catch{
          feedback.textContent='Could not confirm the retry. Check Review health before trying again.';
          action.disabled=false;
        }
      });
      contents.append(action,feedback);
    }
    if(run.logs?.length||run.coverage_limits?.length||run.new_task_titles?.length){
      const logs=element('details',null,'recap-run-logs');logs.append(element('summary','Run log'));
      if(run.coverage_limits?.length){
        const limits=element('section',null,'recap-source-limits');
        limits.append(element('h3','Source coverage limits'));
        const list=element('ul');for(const limit of run.coverage_limits)list.append(element('li',limit));
        limits.append(list);logs.append(limits);
      }
      if(run.new_task_titles?.length){
        const additions=element('section',null,'recap-new-tasks');
        additions.append(element('h3','Added to your to-do list'));
        const list=element('ul');for(const title of run.new_task_titles)list.append(element('li',title));
        additions.append(list);logs.append(additions);
      }
      const list=element('ul');
      for(const row of run.logs||[]){
        const item=element('li');item.append(element('strong',row.label),element('span',row.state.replaceAll('_',' ')));
        if(row.detail)item.append(element('p',row.detail));list.append(item);
      }
      logs.append(list);contents.append(logs);
    }
    if(run.historical?.length){
      const history=element('details',null,'recap-run-logs');
      history.append(element('summary','Unverified history'));
      history.append(element('p','These saved descriptions lack matching evidence. They do not count toward results or time saved.'));
      for(const item of run.historical)history.append(element('p',item.title+' · '+item.detail));
      contents.append(history);
    }
    return contents;
  }
  function highlightTray(){
    if(!trayToggle?.isConnected)return;
    trayToggle.classList.remove('recap-tray-glow');
    requestAnimationFrame(()=>requestAnimationFrame(()=>{
      trayToggle.classList.add('recap-tray-glow');setTimeout(()=>trayToggle.classList.remove('recap-tray-glow'),1300);
    }));
  }
  async function dismiss(){
    if(!reportDialog?.open||closing)return;
    closing=true;
    const panel=reportDialog.querySelector('.daily-recap-report');
    const wasOpen=trayToggle?.getAttribute('aria-expanded')==='true';
    const reduce=matchMedia('(prefers-reduced-motion: reduce)').matches;
    setTrayOpen?.(true);
    const row=[...history?.querySelectorAll('[data-run-id]')||[]]
      .find(item=>item.dataset.runId===reportDialog.dataset.runId);
    const target=row?.querySelector('button')||tray;
    const destination=target?.getBoundingClientRect();
    const hit=destination?.width&&destination.height&&destination.bottom>0&&destination.top<innerHeight?
      destination:trayToggle?.getBoundingClientRect();
    if(panel&&hit?.width&&!reduce){
      const rect=panel.getBoundingClientRect();
      const x=hit.x+hit.width/2-rect.x-rect.width/2;
      const y=Math.max(25,Math.min(innerHeight-25,hit.y+hit.height/2))-rect.y-rect.height/2;
      reportDialog.classList.add('recap-leaving');
      await panel.animate([{transform:'none',opacity:1},
        {transform:`translate(${x}px,${y+4}px) scale(.13)`,opacity:.92,offset:.68},
        {transform:`translate(${x}px,${y-6}px) scale(.17)`,opacity:.72,offset:.83},
        {transform:`translate(${x}px,${y}px) scale(.10)`,opacity:0}],
        {duration:405,easing:'cubic-bezier(.22,.63,.36,1)',fill:'forwards'}).finished.catch(()=>{});
    }
    reportDialog.close();reportDialog.remove();reportDialog=null;
    if(!reduce&&row?.getBoundingClientRect().width){
      await row.animate([{transform:'none'},{transform:'translateY(3px) scale(.97)',offset:.37},{transform:'none'}],
        {duration:155,easing:'ease-out'}).finished.catch(()=>{});
    }
    if(wasOpen&&tray){
      if(!reduce){
        const slide=tray.animate([{transform:'none',opacity:1},{transform:'translateX(24px)',opacity:0}],
          {duration:170,easing:'ease-in',fill:'forwards'});
        await slide.finished.catch(()=>{});
        slide.cancel();
      }
      setTrayOpen?.(false);
    }
    closing=false;
    (!wasOpen&&returnFocus?.isConnected?returnFocus:trayToggle)?.focus({preventScroll:true});
    highlightTray();
  }
  function openReport(run,trigger){
    if(document.querySelector('dialog[open]'))return false;
    returnFocus=trigger;
    reportDialog=element('dialog',null,'daily-recap-dialog');
    reportDialog.dataset.runId=run.run_id;
    reportDialog.setAttribute('aria-label','Daily recap for '+dateLabel(run));
    const panel=element('section',null,'daily-recap-report');
    const head=element('header',null,'recap-head');
    const date=element('p',[run.scope_label||'Daily recap',dateLabel(run)].join(' · '),'recap-date');
    const close=element('button','×','recap-close');close.type='button';close.setAttribute('aria-label','Close daily recap');
    close.addEventListener('click',dismiss);head.append(date,close);
    const hero=element('div',null,'recap-hero');
    const title=element('h2','What Workbench did while you were away');
    hero.append(title,statusBadge(run));
    if(Number.isInteger(run.estimated_minutes)){
      const time=element('div',null,'recap-time');time.append(icon('time'),element('strong',`≈ ${timeLabel(run.estimated_minutes)} saved`));
      time.title='Estimated using the saved effort assumptions for the actions with estimates. Other actions are excluded.';
      hero.append(time);
    }
    if(run.tasks_added>0){
      const signal=element('div',null,'recap-time recap-tasks-added');
      signal.append(icon('tasks'),element('strong',`${run.tasks_added} ${run.tasks_added===1?'to-do':'to-dos'} added`));
      if(run.new_task_titles?.length)signal.title=run.new_task_titles.join('\n');
      hero.append(signal);
    }
    panel.append(head,hero);
    if(run.cards.length){
      const grid=element('div',null,'recap-metrics');for(const card of run.cards)grid.append(actionCard(card));panel.append(grid);
    }else if(run.status==='complete')panel.append(element('p','There are no verified actions for this run.','recap-coverage'));
    panel.append(detailsFor(run));reportDialog.append(panel);
    reportDialog.addEventListener('cancel',event=>{event.preventDefault();void dismiss();});
    reportDialog.addEventListener('click',event=>{if(event.target===reportDialog)void dismiss();});
    document.body.append(reportDialog);reportDialog.showModal();close.focus({preventScroll:true});remember(run.run_id);
    return true;
  }
  function openMorningReport(){
    const now=new Date();
    if(document.hidden||now.getHours()>=12||document.activeElement?.matches('textarea,input,[contenteditable="true"]'))return;
    const localDate=date=>[date.getFullYear(),String(date.getMonth()+1).padStart(2,'0'),String(date.getDate()).padStart(2,'0')].join('-');
    const morning=localDate(now);
    let stored;
    try{stored=localStorage.getItem(morningKey);}catch(_){}
    if(recapMorning===morning||stored===morning)return;
    now.setDate(now.getDate()-1);
    const yesterday=localDate(now);
    const latest=runs.find(run=>run.date===yesterday);
    if(!latest||!(latest.cards.length||latest.tasks_added>0||latest.status!=='complete')||isSeen(latest.run_id))return;
    if(openReport(latest)){
      recapMorning=morning;
      try{localStorage.setItem(morningKey,morning);}catch(_){}
    }
  }
  async function refresh(){
    if(!endpoint||busy||document.hidden)return;
    busy=true;
    try{
      const response=await fetch(endpoint,{cache:'no-store'});
      if(!response.ok)return;
      const next=(await response.json()).runs||[];
      if(JSON.stringify(runs)!==JSON.stringify(next)){runs=next;renderHistory();}
      if(navigator.locks)await navigator.locks.request(morningKey,openMorningReport);
      else openMorningReport();
    }catch(error){console.warn('Could not load the Workbench recap.',error);}
    finally{busy=false;}
  }
  function install(path){
    if(endpoint)return;
    const url=new URL(path,location.href);url.searchParams.set('history','1');endpoint=url.toString();
    ensureTray();void refresh();
  }
  document.addEventListener('workbench-live-activity',event=>{
    const active=event.detail?.active===true;
    if(wasActive&&!active)void refresh();
    wasActive=active;
  });
  document.addEventListener('visibilitychange',refresh);
  window.addEventListener('focus',refresh);
  return {install,refresh};
})();
