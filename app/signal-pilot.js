/* Existing profile, pipeline and work surfaces only. Owner-only, inert in samples. */
(() => {
  'use strict';
  const el = (tag,text,cls='') => {
    const node=document.createElement(tag);
    if(text!=null) node.textContent=text;
    if(cls) node.className=cls;
    return node;
  };
  function fold(title,cls='pilot-card'){
    const node=el('details',null,cls);
    node.append(el('summary',title));
    return node;
  }
  function ref(url,label){
    try {
      const u=new URL(url);
      if(u.protocol==='https:' && !u.username && !u.password){
        const link=el('a',label+' ↗');
        link.href=u.href; link.target='_blank'; link.rel='noopener noreferrer';
        return link;
      }
    } catch {}
    return el('span','Source unavailable');
  }
  const endpoint='/api/signal-pilot?mode=personal';
  let role,ready,stop,owner,epoch=0,currentView={};
  function allowed(who,member=null){
    const q=new URLSearchParams(location.search);
    return who && ['manager','preview','sample','settings'].every(k=>!q.has(k)) &&
      (!q.has('mode') || (q.getAll('mode').length===1 && q.get('mode')==='personal')) &&
      (!q.has('person') || (who==='manager' && q.getAll('person').length===1 &&
        member && q.get('person')===member));
  }
  async function request(view,params={},body){
    const generation=epoch,who=role;
    const member=view==='pipeline'?params.member:
      view==='settings'?new URLSearchParams(location.search).get('person'):null;
    if(!allowed(who,member)) throw Error();
    const options={cache:'no-store',headers:{'X-Workbench-View':who}};
    if(body){
      options.method='POST';options.body=JSON.stringify(body);
      options.headers['Content-Type']='application/json';
      options.keepalive=Object.hasOwn(body,'seconds');
    }
    const url=body?endpoint:endpoint+'&'+new URLSearchParams({view,...params});
    const response=await fetch(url,options);
    if(!response.ok) throw Error();
    const data=await response.json();
    if(generation!==epoch || !allowed(who,member)) throw Error();
    return data;
  }
  function clear(){
    epoch++; stop?.(); stop=ready=undefined;
    document.querySelectorAll('[data-pilot-slot],.pilot-technical').forEach(n=>n.remove());
  }
  function init(who){
    const member=new URLSearchParams(location.search).get('person');
    if(!allowed(who,member)) who=null;
    if(role===who && (ready || !who)) return;
    clear(); role=who;
    if(!role) return;
    ready=request('settings').then(startActivity).catch(()=>null);
  }
  function startActivity(state){
    if(allowed(role) && state?.activity && state.mode!=='off'){
      const {binding,revision}=state;
      stop=window.PilotUsage?.start(async seconds=>{
        try { await request(null,{}, {binding,revision,seconds}); return true; }
        catch { return false; }
      });
    }
    return state;
  }
  function place(host,id,prepend=false){
    const node=el('div',null,'pilot-stack');
    node.dataset.pilotSlot=id;
    const old=host.querySelector('[data-pilot-slot="'+id+'"]');
    if(old)old.replaceWith(node);
    else if(prepend)host.prepend(node);
    else host.append(node);
    return node;
  }
  async function load(view,params={}){
    const state=await ready;
    if(state?.mode!=='preview')return;
    const data=await request(view,params);
    if(data.binding===state.binding && data.revision===state.revision)return data[view];
  }
  async function usage(host){
    if(!role || !host || !allowed(role))return;
    const node=place(host,'usage',role==='ic');
    const state=await ready;
    if(!state || !node.isConnected)return;
    const controls=fold('Local signal pilot · '+({off:'Off',silent:'Collect silently',preview:'Preview'})[state.mode]);
    controls.append(el('p','Use verified evidence from existing reviews on this device. Silent mode saves evidence without showing cards. Preview shows it privately. Turning off stops collection and keeps local history.'));
    const line=el('div',null,'pilot-options'), mode=el('select');
    mode.setAttribute('aria-label','Local signal pilot');
    for(const [value,label] of [['off','Off'],['silent','Collect silently'],['preview','Show local preview']]){
      const option=el('option',label);option.value=value;mode.append(option);
    }
    mode.value=state.mode;
    const label=el('label'),check=el('input');
    check.type='checkbox';check.checked=state.activity;
    label.append(check,' Estimate my active minutes and sessions locally');
    const save=el('button','Save local settings'),notice=el('p');
    notice.setAttribute('role','status');save.type='button';
    line.append(mode,label,save);
    controls.append(line,el('p','Optional activity uses focused interactions and approved workday or absence status. Only time and counts are measured. No message content or individual activity is shared.'),notice);
    node.append(controls);
    const sharing=el('div');
    const sync=()=>{
      check.disabled=mode.value==='off';
      if(check.disabled)check.checked=false;
      save.disabled=mode.value===state.mode && check.checked===state.activity;
      sharing.classList.toggle('pilot-unsaved',!save.disabled);
    };
    sync();mode.addEventListener('change',sync);check.addEventListener('change',sync);
    if(state.mode!=='off' && window.WorkbenchWeekly){
      controls.append(sharing);
      window.WorkbenchWeekly.mount(sharing,'settings',role,state.binding);
    }
    save.addEventListener('click',async()=>{
      save.disabled=mode.disabled=check.disabled=true;
      try {
        await request(null,{}, {binding:state.binding,revision:state.revision,mode:mode.value,activity:check.checked});
        change?.postMessage('refresh');
        reset();
      }catch{notice.textContent='Could not save. Refresh and check your verified profile and time zone.';mode.disabled=false;sync();}
    });
    try{
      const data=await load('usage');
      if(node.isConnected && data){
        const trends=el('div');
        node.append(trends);window.PilotUsage?.render(trends,data);
      }
    }catch{notice.textContent='Local trends unavailable.';}
  }
  function technical(host,deal){
    if(!deal?.total || !deal.criteria?.length)return;
    const first=deal.criteria.find(c=>c.state!=='accepted');
    const summary=deal.accepted+'/'+deal.total+' buyer criteria accepted';
    const title=first?(host.classList.contains('owner-context')?'Open criterion':summary)+' · '+first.requirement:
      'All recorded criteria met · '+deal.total+' accepted';
    const box=fold(title,'pilot-technical');
    if(first?.next_test)box.append(el('p','Next test · '+first.next_test));
    for(const c of deal.criteria){
      const item=el('div',null,'pilot-proof');
      const state=c.state[0].toUpperCase()+c.state.slice(1);
      item.append(el('strong',c===first?state:state+' · '+c.requirement),el('p',c.evidence));
      if(c!==first && c.next_test)item.append(el('p','Next test · '+c.next_test));
      item.append(ref(c.source_url,'Evidence · '+c.at.slice(0,10)));
      box.append(item);
    }
    host.append(box);
  }
  async function pipeline(grid,profile){
    if(!role || profile.preview)return;
    const member=role==='manager'?profile.person?.id:null;
    if(role==='manager' && (!member || !allowed(role,member)))return;
    try {
      const rows=await load('pipeline',member?{member}:{});
      if(!rows?.length || !grid.isConnected)return;
      const byUrl=new Map([...grid.querySelectorAll('[data-pipeline-url]')].map(n=>[n.dataset.pipelineUrl,n]));
      let extra;
      for(const item of rows){
        const card=byUrl.get(item.url);
        if(card)technical(card,item);
        else {
          if(!extra) {
            extra=place(grid,'criteria',true);
            extra.append(el('h3','Technical criteria · current deal prep'));
          }
          const row=el('article',null,'pilot-card');
          row.append(ref(item.url,item.name));technical(row,item);extra.append(row);
        }
      }
    } catch {}
  }
  async function credit(host,selected){
    try{
      const data=await load('credit');
      if(!data || !host.isConnected)return;
      for(const item of data.items){
        if(selected && selected!=='all' && selected!==item.member)continue;
        const card=fold('Check Hex credit · '+item.deal_name+' · '+item.period);
        card.append(el('p',item.subject+' · Closed '+item.outcome+'. Eligible deal ID missing from the verified report through '+item.through.slice(0,10)+'. Check assignment and report filters before requesting a correction.'),
          ref(item.deal_url,'HubSpot'),ref(item.hex_url,'Hex detail'));
        host.append(card);
      }
      if(data.state!=='verified')host.append(el('small','Hex credit check incomplete · Verify eligible deal detail and reporting cutoff.'));
    }catch{}
  }
  function inlineRef(url,text,context){
    const link=ref(url,text);
    link.textContent=text;
    if(link.tagName==='A'){
      link.title=context;
      link.setAttribute('aria-label',text+' · '+context);
    }
    return link;
  }
  function example(proof){
    const item=el('li',null,'pilot-example'),line=el('span');
    const {source_url:source,deal_url:deal,se_name:name,offset_seconds:offset}=proof;
    const same=source===deal;
    const date=proof.at_local || proof.at.slice(0,10);
    const via=same?'HubSpot':Number.isInteger(offset)?
      'Call '+Math.floor(offset/60)+':'+String(offset%60).padStart(2,'0'):'Slack';
    const origin=via+' · '+date;
    const record='HubSpot deal '+deal.split('/').pop();
    const link=text=>inlineRef(deal,text,record+(same?' · '+date:''));
    const cite=text=>inlineRef(source,text,origin+' · '+record);
    let text=proof.observation;
    if(proof.counterexample){
      line.append(el('strong','Exception · '));
      text=text.replace(/^Exception — /,'');
    }
    if(proof.debrief){
      line.append(el('strong','Post-close debrief · '));
      text=text.replace(/^Verified post-close debrief — /,'');
    }
    // The owner identifies a deal. Do not turn that person into the speaker.
    const verb=/\b(?:asked|needed|required|requested|rejected|confirmed|reported|said|held up|blocked|tested|could not [a-z]+)\b/.exec(text);
    const buyer=name && proof.buyer_verified===true && verb &&
      /^(?:The|A) (buyer|customer) $/.exec(text.slice(0,verb.index));
    if(buyer){
      line.append(name+'’s ');
      if(same)line.append(link(buyer[1]+' '+verb[0]));
      else line.append(link(buyer[1]),' ',cite(verb[0]));
      line.append(text.slice(verb.index+verb[0].length));
    }else{
      const subject=name?name+'’s deal':'this deal';
      if(/^(The|A|An) /.test(text)){
        line.append('On ',link(subject),', ');
        text=text[0].toLowerCase()+text.slice(1);
      }else line.append(link(name?subject:'This deal'),' — ');
      if(same)line.append(text);
      else if(verb)line.append(text.slice(0,verb.index),cite(verb[0]),text.slice(verb.index+verb[0].length));
      else line.append(cite(text));
    }
    item.append(line,el('small',origin,'pilot-origin'));
    return item;
  }
  function theme(row,rollup){
    const kind={strength:'Strength',friction:'Friction',stop:'Consider stopping'}[row.kind];
    const facts=[];
    let count=row.count+' deals';
    if(Number.isInteger(row.lost_with_issue) && row.lost_with_issue>=3 && rollup?.lost>=row.lost_with_issue){
      const losses='Buyers flagged this on '+row.lost_with_issue+' of '+rollup.lost+' lost deals';
      if(row.count===row.lost_with_issue)count=losses;
      else facts.push(losses+'.');
    }
    const card=fold(kind+' · '+row.title+' · '+count);
    if(row.exception_count>1)facts.push(row.exception_count+' exceptions, one shown.');
    if(row.debrief_count>row.evidence.filter(p=>p.debrief).length)
      facts.push('Includes '+row.debrief_count+' post-close debrief'+(row.debrief_count===1?'.':'s.'));
    if(facts.length)card.append(el('p',facts.join(' ')));
    const list=el('ul',null,'pilot-examples');
    for(const proof of row.evidence)list.append(example(proof));
    card.append(el('p',row.action,'pilot-action'),list);
    return card;
  }
  async function patterns(node,member){
    const state=await ready;
    if(!node.isConnected || state?.mode!=='preview')return;
    const toolbar=el('div',null,'pilot-options'),period=el('select');
    period.setAttribute('aria-label','Evidence period');
    for(const value of ['month','quarter','year','previous-month','previous-quarter','previous-year']){
      const option=el('option',value.includes('-')?value.replace('previous-','Previous '):'This '+value);
      option.value=value;period.append(option);
    }
    toolbar.append(el('strong',member?'Coaching evidence':'Team strengths and friction'),period);
    const list=el('div',null,'pilot-stack');
    node.append(toolbar,list);
    let attempt=0;
    async function show(){
      const ticket=++attempt;
      list.replaceChildren();
      try {
        const data=await load(member?'coaching':'patterns',member?{member,period:period.value}:{period:period.value});
        if(!data || ticket!==attempt || !node.isConnected)return;
        if(data.state==='unavailable'){list.append(el('small','No current evidence for this review.'));return;}
        const r=data.rollup;
        if(r && r.closed!=null){
          list.append(el('p',data.start+' – '+data.end+' · '+r.closed+' closed · '+r.won+' won · '+r.lost+' lost'));
          if(r.closed)list.append(el('small',r.accepted+' with buyer acceptance · '+r.accepted_then_lost+' later lost · '+r.unknown_technical+' with unknown technical outcome'));
        }else if(!member)list.append(el('small','Incomplete close history. Period totals withheld.'));
        for(const row of data.items)list.append(theme(row,r));
        if(!data.items.length)list.append(el('small','No pattern with three independent examples in this period.'));
      }catch{if(ticket===attempt)list.replaceChildren(el('small','Evidence unavailable.'));}
    }
    period.addEventListener('change',show);
    show();
  }
  function metrics(host,selected){
    if(!host || !role || !allowed(role))return;
    const node=place(host,'metrics',role==='ic');
    credit(node,selected);
    if(role==='manager' && selected==='all')patterns(node);
  }
  function coaching(host,selected){
    if(role==='manager' && allowed(role))patterns(place(host,'coaching'),selected==='all'?null:selected);
  }
  async function weekly(host){
    if(!window.WorkbenchWeekly || !host || !allowed(role))return;
    const slot=place(host,'weekly',true);
    const state=await ready;
    if(slot.isConnected && state?.mode!=='off' && state?.binding && allowed(role))
      window.WorkbenchWeekly.mount(slot,'card',role,state.binding);
  }
  function showIC(){
    if(role!=='ic')return;
    if(currentView.lane==='internal')weekly(document.getElementById('internal-panel'));
    else document.querySelector('[data-pilot-slot="weekly"]')?.remove();
    if(currentView.lane==='teamusage')usage(document.getElementById('teamusage-panel'));
    if(currentView.lane==='insights')metrics(document.getElementById('metrics-main-content'));
  }
  function ic(data){
    const who=data.workspace_mode==='personal' && data.profile?.identity?.verified===true?'ic':null;
    if(owner!==data.profile?.identity?.email){clear();owner=data.profile?.identity?.email;}
    const initialized=role===who && ready;
    init(who);
    if(!initialized)showIC();
  }
  function reset(){
    const parent=document.querySelector('[data-pilot-slot="usage"]')?.parentElement;
    const internal=document.querySelector('[data-pilot-slot="weekly"]')?.parentElement;
    clear();init(role);
    if(parent)usage(parent);
    document.querySelectorAll('.owner-context').forEach(n=>n.remove());
    if(role==='ic' && !parent)showIC();
    else if(internal)weekly(internal);
    window.dispatchEvent(new Event('workbench:coverage-change'));
  }
  const change=typeof BroadcastChannel!=='undefined'?new BroadcastChannel('workbench-local-pilot'):null;
  change?.addEventListener('message',reset);
  document.addEventListener('workbench-view-change',e=>{
    const old=currentView.lane;
    currentView=e.detail;
    if(old!==currentView.lane)showIC();
  });
  window.WorkbenchPilot={init,usage,coaching,metrics,technical,pipeline,ic,weekly};
})();
