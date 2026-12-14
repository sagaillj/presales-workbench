/* Local owner views. Never put draft text in a URL, browser storage or shared task. */
(() => {
  'use strict';
  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  function line(parent, label, value) {
    if (!value) return;
    const p = el('p');
    if (label) p.append(el('strong',label+' · '));
    p.append(document.createTextNode(value));
    parent.append(p);
  }
  function link(parent, label, url) {
    try {
      const u = new URL(url);
      if (u.protocol !== 'https:' || u.username || u.password) return;
      const a = el('a', label+' ↗');
      a.href = u.href;
      a.rel = 'noopener noreferrer';
      a.target = '_blank';
      parent.append(a);
    } catch { /* No link for an invalid reference. */ }
  }
  function fold(label, cls) {
    const node = el('details', '', cls);
    node.append(el('summary',label));
    return node;
  }
  function card(title) {
    const section = el('section','','owner-card');
    section.append(el('small','Private · Only you'),el('h2',title));
    return section;
  }
  function button(text,fn) {
    const b = el('button',text);
    b.type = 'button';
    b.addEventListener('click',fn);
    return b;
  }
  function personal() {
    const q = new URLSearchParams(location.search);
    return ['person','manager','sample','preview'].every(k=>!q.has(k)) &&
      q.getAll('mode').length<=1 && (!q.has('mode') || q.get('mode')==='personal');
  }
  const edits = new Map();
  let session = '';
  async function request(role,page) {
    if (!personal()) throw Error();
    const response = await fetch('/api/private-review?mode=personal&view='+page,
      {cache:'no-store',headers:{'X-Workbench-View':role}});
    if (!response.ok) throw Error();
    const data = await response.json();
    if (!personal() || !data.binding) throw Error();
    return data;
  }
  function editor(host, label, initial, key) {
    const input = el('textarea');
    const binding = session;
    const previous = edits.get(key);
    input.defaultValue = input.value = previous?.value ?? initial;
    input.rows = key.startsWith('note:') ? 7 : 12;
    input.setAttribute('aria-label',label);
    input.addEventListener('input',()=>{
      if (session===binding) edits.set(key,{value:input.value,original:initial});
    });
    const copy = button('Copy draft',async()=>{
      try { await navigator.clipboard.writeText(input.value); status.textContent='Copied'; }
      catch { input.focus(); input.select(); status.textContent='Selected for manual copy'; }
    });
    const status = el('small','Edits stay in this tab until you reload.');
    status.setAttribute('role','status');
    if (previous && previous.original!==initial) {
      line(host,'Evidence changed','Your edited text is shown. Check the latest source before sharing.');
      host.append(button('View latest evidence draft',()=>{const p=el('p',initial,'owner-latest');host.append(p);}));
    }
    host.append(input,copy,status);
  }
  function qci(host, data, role) {
    if (!data?.has_evidence) return;
    const block = fold('Five-minute performance review','owner-card');
    block.append(el('small','Private · Only you'));
    if (data.recent?.length) {
      const recent=fold('Evidence from the past week');
      for (const row of data.recent) {
        line(recent,row.date,row.text);
        link(recent,'Source',row.source_url);
      }
      block.append(recent);
    }
    for (const row of data.initiatives || []) {
      const item = fold((row.scope==='expanded'?'Beyond my role · ':'')+row.title);
      line(item,row.date,row.action);
      line(item,'For',row.beneficiary);
      line(item,'Beyond my role',row.basis);
      line(item,'Verified outcome',row.outcome);
      link(item,'Evidence',row.source_url);
      if (row.outcome_url!==row.source_url) link(item,'Outcome',row.outcome_url);
      block.append(item);
    }
    const period = el('select');
    period.setAttribute('aria-label','Review period');
    for (const [key,title] of [['quarter','This quarter'],['previous-quarter','Last quarter'],['year','This year'],['previous-year','Last year']]) {
      const opt = el('option',title); opt.value=key; period.append(opt);
    }
    const output = el('div');
    output.setAttribute('aria-live','polite');
    const draft = button('Prepare draft',async()=>{
      const selected=period.value, binding=session;
      draft.disabled=true; period.disabled=true;
      try {
        const response=await request(role,selected);
        if (!output.isConnected || binding!==session) return;
        if (response.binding!==binding) { edits.clear();clear();return; }
        const review=response.qci;
        output.replaceChildren();
        if (!review?.draft) { line(output,'','No verified examples in this period.'); return; }
        editor(output,'Private performance draft',review.draft,'review:'+review.start+':'+selected);
      } catch { if(output.isConnected){edits.clear();clear();} }
      finally { draft.disabled=false; period.disabled=false; }
    });
    period.addEventListener('change',()=>output.replaceChildren());
    block.append(period,draft,output);
    host.append(block);
  }
  function brief(host, b) {
    if (!b?.time || !(Date.parse(b.ends)>Date.now())) return;
    const panel=card('Your manager 1:1 today · '+b.time);
    for (const row of b.deals) {
      const section=el('div','','owner-point');
      link(section,row.name,row.source_url);
      line(section,'Changed',row.change);
      line(section,'Blocked by',row.blocker);
      line(section,'Ask',row.ask);
      panel.append(section);
    }
    for (const row of b.topics) {
      const labels={rep_process:'Rep trend',manager_process:'Manager trend',friction:'Friction',project:'Project'};
      line(panel,labels[row.kind],row.impact);
      line(panel,'Discuss',row.ask);
      row.links.forEach((url,i)=>link(panel,'Source '+(i+1),url));
    }
    for (const row of b.projects) {
      line(panel,row.title,row.action);
      line(panel,'Impact',row.outcome);
      link(panel,'Evidence',row.outcome_url || row.source_url);
    }
    host.append(panel);
    setTimeout(()=>panel.remove(),Math.max(0,Date.parse(b.ends)-Date.now()));
  }
  function coverage(panel, items) {
    for (const row of items) {
      const item=fold('Coverage needed · '+row.when);
      line(item,'At risk',row.risk);
      line(item,'Work so far',row.contribution);
      line(item,'Next step',row.next_step);
      line(item,'Possible backup',row.backup);
      link(item,'Deal',row.deal_url);
      if (row.source_url!==row.deal_url) link(item,'Commitment',row.source_url);
      if (row.draft) {
        const note=fold('Prepare a handoff note');
        editor(note,'Unsent note for '+row.deal_name,row.draft,'note:'+row.id);
        item.append(note);
      }
      panel.append(item);
    }
  }
  function dossiers(deals, links, risks=[]) {
    const root=document.getElementById('external-work');
    const targets=window.WorkbenchDealSignals?.targets && root
      ? window.WorkbenchDealSignals.targets(root,links) : new Map();
    const grouped=new Map();
    for (const risk of risks) {
      if (!grouped.has(risk.deal_url)) grouped.set(risk.deal_url,[]);
      grouped.get(risk.deal_url).push(risk);
    }
    const byUrl=new Map((deals||[]).map(row=>[row.source_url,row]));
    const current=new Set(targets.values());
    for (const old of root?.querySelectorAll('.owner-context')||[]) {
      if (!old.classList?.contains('owner-orphan') && !current.has(old.closest('[data-task-card]'))) old.remove();
    }
    for (const [url,task] of targets) {
      const row=byUrl.get(url);
      const old=task.querySelector('.owner-context');
      if (!row) { old?.remove(); continue; }
      const needs=grouped.get(url)||[];
      grouped.delete(url);
      const stamp=JSON.stringify([session,row,needs]);
      if (old?.stamp===stamp) continue;
      const win=row.precedent;
      const label=(win?'Deal prep · Similar demo available':'Deal prep')+
        (row.technical?' · '+row.technical.accepted+'/'+row.technical.total+' accepted':'');
      const item=fold(needs.length?label+' · Coverage needed':label,'owner-card owner-context');
      item.stamp=stamp;
      item.open=old?.open ?? Boolean(needs.length);
      if (!task.querySelector('.deal-signals')) {
        line(item,'Changed',row.change);
        line(item,'Blocked by',row.blocker);
      }
      line(item,'Our work',row.se_work);
      line(item,'Next step',row.next_step);
      if (row.technical) window.WorkbenchPilot?.technical(item,row.technical);
      if (win) {
        line(item,win.title,win.lesson);
        link(item,'Internal demo',win.artifact_url);
        link(item,'Verified win',win.source_url);
      }
      coverage(item,needs);
      if (old) old.replaceWith(item);
      else {
        const build=task.querySelector('.demo-build-status');
        if (build) build.after(item);
        else (task.querySelector('details.compact-summary')||task).append(item);
      }
    }
    // Only an actual uncovered commitment can introduce a new deal entry.
    const list=root?.querySelector('[data-external-section="dealWork"]');
    if (!list) return;
    const orphanStamp=JSON.stringify([session,[...grouped.values()]]);
    if (list.orphanStamp===orphanStamp && list.querySelectorAll('.owner-orphan').length===grouped.size) return;
    list.orphanStamp=orphanStamp;
    list.querySelectorAll('.owner-orphan').forEach(n=>n.remove());
    for (const needs of grouped.values()) {
      const deal=fold(needs[0].deal_name+' · Coverage needed','owner-card owner-context owner-orphan');
      coverage(deal,needs);
      list.append(deal);
    }
  }
  function managerWork(instance) {
    const {parent,node:host,work}=instance;
    if (!work || !host.isConnected) return;
    const cards=new Map();
    for (const task of parent.querySelectorAll('[data-intervention-url]')) {
      cards.set(task.dataset.interventionUrl,task);
    }
    for (const item of parent.querySelectorAll('.owner-context')) item.remove();
    host.replaceChildren();
    const grouped=new Map();
    for(const item of work.coverage||[]) {
      if(!grouped.has(item.deal_url)) grouped.set(item.deal_url,[]);
      grouped.get(item.deal_url).push(item);
    }
    for (const row of work.deals||[]) {
      const task=cards.get(row.source_url);
      if (!task) continue;
      const win=row.precedent;
      const needs=grouped.get(row.source_url)||[];
      if (!win && !needs.length && !row.technical) continue;
      grouped.delete(row.source_url);
      const part=fold(needs.length?'Coverage needed':win?'Similar demo available':'Technical criteria','owner-card owner-context');
      if (row.technical) window.WorkbenchPilot?.technical(part,row.technical);
      if (win) {
        line(part,win.title,win.lesson);
        link(part,'Internal demo',win.artifact_url);
        link(part,'Verified win',win.source_url);
      }
      coverage(part,needs);
      task.append(part);
    }
    for(const rows of grouped.values()){
      const deal=fold(rows[0].deal_name+' · Coverage needed','owner-card');
      coverage(deal,rows);
      host.append(deal);
    }
  }
  let active, icState, view={lane:'external'};
  function clear() {
    active?.node.remove();
    active=null;
    document.querySelectorAll('.owner-context').forEach(n=>n.remove());
  }
  async function refresh() {
    const instance=active;
    if (!instance || !instance.node.isConnected) return;
    const {node,role,page,links}=instance, attempt=++instance.revision;
    try {
      const data=await request(role,page);
      if (active!==instance || !node.isConnected || attempt!==instance.revision) return;
      if (session!==data.binding) edits.clear();
      session=data.binding;
      if (links) dossiers(data.deals,links,data.coverage);
      const signature=JSON.stringify(data);
      if (signature===instance.signature) return;
      instance.signature=signature;
      node.replaceChildren();
      if (page==='profile') {if (role==='ic') brief(node,data.brief);qci(node,data.qci,role);}
      else if (role==='manager') {instance.work=data;managerWork(instance);}
    } catch {
      if (active===instance && attempt===instance.revision) {
        node.replaceChildren(); instance.signature=''; edits.clear();
        if (links) dossiers([],links);
        if (role==='manager' && page==='work') {instance.work={};managerWork(instance);}
      }
    }
  }
  function mount(role,page,parent,links) {
    if (!personal() || !parent) return clear();
    if (active?.node.isConnected && active.page===page && active.role===role && active.parent===parent) {
      active.links=links;
      return refresh();
    }
    clear();
    const node=el('div','','owner-space');
    if (role==='ic' && page==='profile') parent.after(node);
    else if (page==='work') parent.prepend(node);
    else parent.append(node);
    active={node,role,page,parent,links,revision:0};
    refresh();
  }
  function showIC() {
    if (!icState) return;
    if (view.lane==='insights' || (view.lane==='coaching' && view.section==='meetings'))
      mount('ic','profile',document.querySelector('#coaching-panel > .workspace-profile-banner'));
    else if (view.lane==='external')
      mount('ic','work',document.getElementById('external-panel'),icState.links);
    else clear();
  }
  document.addEventListener('workbench-view-change',e=>{
    const same=view.lane===e.detail.lane && view.section===e.detail.section;
    view=e.detail; if(!same) showIC();
  });
  window.addEventListener('workbench:coverage-change',refresh);
  window.addEventListener('focus',refresh);
  window.WorkbenchPrivate={
    ic(data,links) {
      if (data.workspace_mode!=='personal' || data.profile?.identity?.verified!==true) {
        icState=null; edits.clear(); clear(); return;
      }
      icState={links};showIC();
    },
    manager(parent,page) {mount('manager',page,parent);},
    interventions(parent) {
      if (active?.parent===parent && active.role==='manager' && active.page==='work') managerWork(active);
    }
  };
})();
