/* Private review in Internal Work. No task, analytics or delivery side effects. */
(() => {
  'use strict';
  const endpoint='/api/weekly-review?mode=personal';
  const votes={yes:'Yes',no:'No',unsure:'Can’t tell'};
  const ratings={
    show:{helpful:'Useful',noise:'Correct but noisy',wrong:'Wrong or stale',unknown:'Can’t verify'},
    quiet:{quiet:'Right to stay quiet',miss:'Missed a useful action',unknown:'Can’t verify'}
  };
  const refresh=new WeakMap();
  function el(tag,text,cls){
    const node=document.createElement(tag);
    if(text!=null)node.textContent=text;
    if(cls)node.className=cls;
    return node;
  }
  function button(text,click){
    const node=el('button',text,'quiet-button');
    node.type='button';
    node.addEventListener('click',click);
    return node;
  }
  const roleName=role=>role==='ic'?'IC':'Manager';
  function results(host,rows){
    const count=key=>rows.filter(row=>row.rating===key).length;
    const shown=count('helpful')+count('noise')+count('wrong'),quiet=count('quiet')+count('miss');
    const summary=[shown?count('helpful')+' of '+shown+' suggestions useful':'No verified suggestions',
      quiet?count('miss')+' of '+quiet+' quiet cases missed':'No verified quiet cases',
      count('unknown')+' unverified'];
    const list=el('ul',null,'weekly-results');
    for(const row of rows){
      const item=el('li',roleName(row.role)+' · '+row.category);
      item.append(el('strong',ratings[row.decision][row.rating]));
      list.append(item);
    }
    host.append(el('h3','Review complete'),el('p',summary.join(' · ')),list,
      el('small','These counts describe this sample only. Your ratings stay private and never turn on recommendations.'));
  }
  function review(data,submit){
    const {week,total,reviewed,case:sample}=data;
    const date=new Date(week+'T00:00:00Z').toLocaleDateString('en-US',{timeZone:'UTC',month:'short',day:'numeric',year:'numeric'});
    const card=el('details',null,'weekly-review');
    const head=el('summary'),line=el('span',null,'weekly-line');
    line.append(el('strong',sample?'Review this week’s signals':'Weekly signals reviewed'),el('span','Private','weekly-badge'),
      el('small',reviewed+' of '+total+' reviewed'));
    const track=el('span',null,'weekly-track');
    track.setAttribute('aria-hidden','true');
    for(let i=0;i<total;i++)track.append(el('span',null,i<reviewed?'done':i===reviewed?'current':''));
    head.append(line,track);
    const body=el('div',null,'weekly-body');
    card.append(head,body);
    body.append(el('small','Week of '+date+' · De-identified sample from past checks'));
    if(data.sync_issue)body.append(el('p','Team sync is incomplete. Some examples may be missing.','weekly-warning'));
    if(!sample){
      results(body,data.results);
      return card;
    }
    const {id,role,origin,version,category,facts,evidence,vote}=sample;
    const title=el('h3',category);
    const info=[(reviewed+1)+' of '+total,roleName(role),origin==='team'?'Team sample':'Local sample','v'+version];
    body.append(title,el('small',info.join(' · ')),el('p',facts));
    if(evidence.length){
      const proof=el('details',null,'weekly-proof'),list=el('ul');
      proof.open=true;
      for(const item of evidence)list.append(el('li',item));
      proof.append(el('summary','Check the evidence'),list);
      body.append(proof);
    }
    const actions=el('div',null,'pilot-options');
    const stage=vote?'rating':'vote';
    if(vote){
      body.append(el('small','Your first call · '+votes[vote]),
        el('h4',sample.decision==='show'?'Workbench’s recommendation':'Workbench stayed quiet'),
        el('p',sample.proposal));
    }else{
      body.append(el('h4','Would you want Workbench to flag this?'));
    }
    for(const [key,label] of Object.entries(vote?ratings[sample.decision]:votes)){
      const option=button(label,()=>submit({action:vote?'rate':'vote',week,id,[stage]:key}));
      option.dataset[stage]=key;
      actions.append(option);
    }
    body.append(actions);
    return card;
  }
  function sharing(data,submit){
    const box=el('section',null,'weekly-sharing');
    const label=el('label'),check=el('input'),controls=el('div',null,'pilot-options');
    check.type='checkbox';check.checked=data.enabled;
    label.append(check,el('span','Share de-identified examples for review'));
    const save=button('Save sharing',()=>submit({action:'sharing',enabled:check.checked,consent:data.consent}));
    save.disabled=true;
    check.addEventListener('change',()=>{save.disabled=check.checked===data.enabled;});
    controls.append(label,save);
    box.append(el('strong','Optional weekly review'),el('p',data.disclosure),controls);
    const delivery={ready:'Ready',pending:'Pending delivery',sent:'Sent',paused:'Paused'};
    box.append(el('small',data.enabled?'Sharing on · '+delivery[data.state]:'Sharing off'));
    box.append(el('small','Saving local settings resets sharing. Save those changes first, then choose whether to share.','weekly-reset'));
    return box;
  }

  function allowed(role){
    const q=new URLSearchParams(location.search);
    return ['ic','manager'].includes(role) &&
      !['person','sample','preview','manager','settings'].some(key=>q.has(key)) &&
      (!q.has('mode') || (q.getAll('mode').length===1 && q.get('mode')==='personal'));
  }
  // Each role/lane change removes the slot. An old request cannot update its replacement.
  function mount(host,view,role,binding){
    if(!binding || !['settings','card'].includes(view) || !allowed(role))return;
    const card=view==='card';
    let generation=0,saving=false,previous;
    host.dataset.weeklyView=view;
    function valid(){return host.isConnected && allowed(role);}
    function hide(){
      previous=undefined;
      host.replaceChildren();
    }
    function focus(node){
      if(!node)return;
      node.tabIndex=-1;
      node.focus();
    }
    async function request(action,retry=false){
      if(!valid())return hide();
      if(saving || (action && !previous))return;
      const current=++generation;
      const options={cache:'no-store',headers:{'X-Workbench-View':role}};
      const old=host.querySelector('.weekly-review');
      const isCurrent=()=>current===generation && valid();
      if(action){
        saving=true;
        options.method='POST';
        options.headers['Content-Type']='application/json';
        options.body=JSON.stringify({binding,revision:previous.revision,...action});
        host.querySelectorAll('button,input').forEach(node=>{node.disabled=true;});
      }
      try{
        const response=await fetch(action?endpoint:endpoint+'&view='+view,options);
        if(!isCurrent())return;
        if(response.status===403)return hide();
        if(!response.ok)throw Error();
        const data=await response.json();
        if(!isCurrent())return;
        if(data?.binding!==binding || data.revision==null ||
          (card? !data.total : typeof data.enabled!=='boolean' || !data.consent || !data.disclosure))return hide();
        if(!action && previous && JSON.stringify(data)===JSON.stringify(previous))return;
        const submit=action=>{if(previous===data)return request(action);};
        const content=card?review(data,submit):sharing(data,submit);
        if(card){
          content.open=retry || !!old?.open;
          const proof=content.querySelector('.weekly-proof');
          if(proof && previous?.case?.id===data.case?.id)proof.open=!!old?.querySelector('.weekly-proof')?.open;
        }
        previous=data;
        host.replaceChildren(content);
        if((action || retry) && card && content.open)focus(content.querySelector(data.case?.vote?'h4':'h3'));
        if((action || retry) && !card)content.querySelector('input').focus();
      }catch{
        // Re-read on conflict or a lost response. Never replay a vote or consent.
        if(!isCurrent() || (!previous && !action))return;
        previous=undefined;
        const notice=el('div',null,'weekly-warning pilot-options');
        notice.setAttribute('role','status');
        const reload=button('Refresh',()=>request(null,true));
        notice.append(el('span',card?'Check the latest review before continuing.':'Check the latest sharing settings.'),reload);
        host.replaceChildren(notice);
        if(action)reload.focus();
      }finally{
        if(current===generation)saving=false;
      }
    }
    refresh.set(host,request);
    return request();
  }
  function refreshVisible(){
    document.querySelectorAll('[data-weekly-view]').forEach(host=>{
      if(!host.closest('[hidden]'))refresh.get(host)?.();
    });
  }
  window.addEventListener('focus',refreshVisible);
  window.addEventListener('popstate',refreshVisible);
  window.WorkbenchWeekly={mount};
})();
