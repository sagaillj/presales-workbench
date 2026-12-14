'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = ['deal-signals.js','private-review.js'].map(file=>
  fs.readFileSync(path.join(__dirname,'../app',file),'utf8')).join('\n');
const settle = () => new Promise(resolve => setImmediate(resolve));
const personal = {workspace_mode:'personal', profile:{identity:{verified:true}}};
const deal = 'https://app.hubspot.com/contacts/32/record/0-3/123';
const demo = 'https://docs.google.com/presentation/d/demo123/edit';
const work = {
  deals:[{source_url:deal, change:'New pilot', next_step:'Map bundles',
    precedent:{buyer_response:'liked',lesson:'Verified prior demo',artifact_url:demo,source_url:deal+'4'}}],
};
const profile = {
  qci:{has_evidence:true,initiatives:[{scope:'expanded',title:'Peer coaching',action:'Led a lab',
    source_url:'javascript:unsafe',outcome_url:'https://user:secret@example.test/'}]},
  brief:{time:'10 AM',ends:new Date(Date.now()+3600000).toISOString(),deals:[
    {source_url:deal,name:'Pilot',change:'New pilot',ask:'Discuss specialist hours'}],topics:[],projects:[]}
};

// Keep this small DOM local to each test. No DOM dependencies, browser storage or external requests.
class Element {
  constructor(tag) {
    this.tag=tag; this.events={}; this.children=[]; this.dataset={}; this.attributes={};
  }
  get isConnected() { return this.tag==='document' || !!this.parent?.isConnected; }
  get textContent() { return (this.text || '')+this.children.map(c=>c.textContent).join(''); }
  set textContent(v) { this.text=v; this.replaceChildren(); }
  set innerHTML(_) { throw Error('Unexpected HTML insertion'); }
  setAttribute(k,v) { this.attributes[k]=v; }
  addEventListener(k,fn) { this.events[k]=fn; }
  append(...children) {
    for (const node of children) {
      node.parent=this; this.children.push(node);
      if(this.tag==='select' && this.children.length===1) this.value=node.value;
    }
  }
  prepend(n) { n.parent=this; this.children.unshift(n); }
  after(n) { n.parent=this.parent; this.parent.children.splice(this.parent.children.indexOf(this)+1,0,n); }
  remove() {
    if(this.parent) this.parent.children.splice(this.parent.children.indexOf(this),1);
    this.parent=null;
  }
  replaceWith(n) { this.after(n); this.remove(); }
  replaceChildren(...children) { for(const node of [...this.children]) node.remove(); this.append(...children); }
  hasAttribute(key) {
    if(key==='data-demo-build') return this.dataset.demoBuild!==undefined;
    if(key==='data-task-card') return this.dataset.taskCard!==undefined;
    if(key==='data-external-section') return this.dataset.externalSection!==undefined;
    return this.attributes[key]!==undefined;
  }
  matches(selector) {
    if(selector==='[data-external-section="dealWork"]') return this.dataset.externalSection==='dealWork';
    if(selector.startsWith('[data-')) return this.hasAttribute(selector.slice(1,-1));
    const [tag,cls]=selector.split('.');
    return (!tag || this.tag===tag) && (!cls || this.className?.split(' ').includes(cls));
  }
  closest(selector) { return this.matches(selector)?this:this.parent?.closest(selector); }
  querySelectorAll(selector) {
    return this.children.flatMap(n=>[...(n.matches(selector)?[n]:[]),...n.querySelectorAll(selector)]);
  }
  querySelector(s) { return this.querySelectorAll(s)[0]; }
  button(label) { return this.querySelectorAll('button').find(n=>n.textContent===label); }
  edit(value) { this.value=value; this.events.input(); }
}

function setup(search='?mode=personal') {
  const document=new Element('document'),window=new Element('window');
  const external=new Element('section'),banner=new Element('aside'),manager=new Element('section');
  document.append(external,banner,manager);
  const root=new Element('div'),list=new Element('div');
  list.dataset.externalSection='dealWork';
  root.append(list); external.append(root);
  const tasks=['match','other','ambiguous','none'].map(taskCard=>{
    const node=new Element('article');
    node.dataset.taskCard=taskCard;
    const details=new Element('details'); details.className='compact-summary';
    node.append(details); list.append(node);
    return node;
  });
  const targets={match:[{url:deal}],other:[{url:deal+'0'}],ambiguous:[{url:deal},{url:deal+'1'}],none:[]};
  document.createElement=t=>new Element(t);
  document.createTextNode=v=>{const n=new Element('#text');n.textContent=v;return n;};
  document.getElementById=id=>({'external-panel':external,'external-work':root})[id] || null;
  document.querySelector=s=>s==='#coaching-panel > .workspace-profile-banner'?banner:Element.prototype.querySelector.call(document,s);
  document.querySelectorAll=s=>s==='#external-work [data-task-card]'?tasks:Element.prototype.querySelectorAll.call(document,s);
  const calls=[],copies=[],timers=[],storage=[];
  const data={work,profile,quarter:{qci:{start:'2026-10-01',draft:'Quarterly evidence'}},
    year:{qci:{start:'2026-01-01',draft:'Annual evidence'}}};
  const app={document,window,external,manager,tasks,targets,calls,copies,timers,storage,data,
    role:'ic',binding:'owner-one', location:{search},
    ic:(state=personal)=>window.WorkbenchPrivate.ic(state,({task_id})=>targets[task_id]),
    show:lane=>document.events['workbench-view-change']({detail:{lane}}),
    lead:page=>window.WorkbenchPrivate.manager(manager,page)};
  const fetch=async(url,options)=>{
    const page=new URL(url,'https://localhost').searchParams.get('view');
    const role=options.headers['X-Workbench-View'];
    calls.push({url,page,role,options});
    if(role!==app.role || app.denied) return {ok:false,status:403};
    const response={...data[page],binding:app.binding};
    if(app.delay) await app.delay;
    return {ok:true,json:async()=>response};
  };
  const store={setItem:(...args)=>storage.push(args)};
  vm.runInNewContext(source,{document,window,location:app.location,URL,URLSearchParams,fetch,
    navigator:{clipboard:{writeText:async v=>copies.push(v)}},localStorage:store,sessionStorage:store,
    setTimeout:(fn,ms)=>timers.push({fn,ms})});
  return app;
}

test('demo, unverified identity, preview and ambiguous URLs never request personal evidence',async()=>{
  for(const search of ['?mode=demo','?preview','?sample=1','?manager=1','?person=other','?mode=personal&mode=demo']){
    const a=setup(search); a.ic(); a.lead('profile'); await settle();
    assert.equal(a.calls.length,0,search);
    assert.equal(a.document.textContent,'');
  }
  const a=setup();
  a.ic({...personal,workspace_mode:'demo'}); a.ic({workspace_mode:'personal',profile:{}});
  assert.equal(a.calls.length,0);
  a.ic(); await settle(); assert.ok(a.document.querySelector('.owner-context'));
  a.ic({...personal,workspace_mode:'demo'});
  assert.equal(a.document.textContent,'');
});

test('inline prep requires exactly one matching CRM target and expires on scope changes',async()=>{
  const a=setup(); a.ic(); await settle();
  const [match,...others]=a.tasks;
  const prep=match.querySelector('.owner-context');
  assert.equal(prep.parent,match.querySelector('details.compact-summary'));
  assert.match(prep.textContent,/Verified prior demo/);
  assert.equal(prep.querySelector('a').href,demo);
  assert.equal(prep.querySelector('a').rel,'noopener noreferrer');
  assert.ok(others.every(n=>!n.querySelector('.owner-context')));
  prep.open=true;
  await a.window.events.focus();
  assert.equal(match.querySelectorAll('.owner-context').length,1);
  assert.equal(match.querySelector('.owner-context').open,true);
  a.targets.match=[{url:deal+'1'}];
  await a.window.events.focus();
  assert.equal(a.document.querySelectorAll('.owner-context').length,0);
  a.targets.match=[{url:deal}]; await a.window.events.focus();
  assert.ok(match.querySelector('.owner-context'));
  a.denied=true; await a.window.events.focus();
  assert.equal(a.document.textContent,'');
});

test('one demo card wins over a duplicate and losing or ambiguous cards shed stale content',async()=>{
  const a=setup();
  const [first,specific]=a.tasks;
  specific.dataset.demoBuild='other';
  a.targets.other=[{url:deal}];
  a.ic(); await settle();
  assert.match(specific.textContent,/Verified prior demo/);
  assert.equal(a.document.querySelectorAll('.owner-context').length,1);
  a.targets.other=[];
  await a.window.events.focus();
  assert.doesNotMatch(specific.textContent,/Verified prior demo/);
  assert.match(first.textContent,/Verified prior demo/);
  a.targets.match=[{url:deal},{url:deal+'1'}];
  await a.window.events.focus();
  assert.equal(a.document.querySelectorAll('.owner-context').length,0);
});

test('an identical task link outside the Deal work section cannot display a dossier',async()=>{
  const a=setup();
  a.tasks[0].parent.dataset.externalSection='firstTouchpoints';
  a.ic(); await settle();
  assert.equal(a.document.querySelectorAll('.owner-context').length,0);
});

test('IC profile keeps its time-limited manager conversation and personal review off the work board',async()=>{
  const a=setup(); a.ic(); await settle();
  assert.doesNotMatch(a.document.textContent,/Peer coaching|specialist hours/);
  a.show('insights'); await settle();
  assert.match(a.document.textContent,/Beyond my role · Peer coaching/);
  assert.match(a.document.textContent,/Discuss specialist hours/);
  assert.equal(a.external.textContent,'');
  assert.deepEqual(a.document.querySelectorAll('a').map(n=>n.href),[deal]);
  assert.equal(a.document.querySelector('textarea'),undefined);
  const timer=a.timers.find(t=>t.ms>0);
  timer.fn(); assert.doesNotMatch(a.document.textContent,/Discuss specialist hours/);
  assert.match(a.document.textContent,/Peer coaching/);
  a.show('internal'); assert.equal(a.document.textContent,'');
});

test('no verified data produces no review, expired meeting prompt or automatic draft request',async()=>{
  const a=setup();
  a.data.profile={qci:{has_evidence:false},brief:{...profile.brief,ends:'2020-01-01T10:00:00Z'}};
  a.ic(); await settle(); a.show('insights'); await settle();
  assert.equal(a.document.textContent,'');
  assert.deepEqual(a.calls.map(c=>c.page),['work','profile']);
});

test('manager profile never includes IC content and a cross-role request clears the view',async()=>{
  const a=setup(); a.role='manager';
  a.lead('profile'); await settle();
  assert.match(a.manager.textContent,/Peer coaching/);
  assert.doesNotMatch(a.manager.textContent,/Verified prior demo|specialist hours/);
  assert.deepEqual(a.calls.map(c=>[c.role,c.page]),[['manager','profile']]);
  a.ic(); await settle();
  assert.equal(a.document.textContent,'');
});

test('draft edits stay in this tab and are isolated by period, owner and role',async()=>{
  const a=setup(); a.ic(); await settle();
  a.show('insights'); await settle();
  const prepare=()=>a.document.button('Prepare draft').events.click();
  await prepare();
  a.document.querySelector('textarea').edit('Private quarterly draft');
  a.data.quarter.qci.draft='New quarter evidence';
  await prepare();
  assert.match(a.document.textContent,/Evidence changed/);
  assert.deepEqual(a.copies,[]);
  await a.document.button('Copy draft').events.click();
  assert.deepEqual(a.copies,['Private quarterly draft']);
  const select=a.document.querySelector('select');
  select.value='year'; select.events.change();
  assert.equal(a.document.querySelector('textarea'),undefined);
  await prepare(); assert.equal(a.document.querySelector('textarea').value,'Annual evidence');
  select.value='quarter'; select.events.change(); await prepare();
  assert.equal(a.document.querySelector('textarea').value,'Private quarterly draft');
  a.binding='owner-two'; await a.window.events.focus(); await prepare();
  assert.equal(a.document.querySelector('textarea').value,'New quarter evidence');
  a.document.querySelector('textarea').edit('Other owner');
  a.role='manager'; a.binding='manager-one'; a.lead('profile'); await settle(); await prepare();
  assert.equal(a.manager.querySelector('textarea').value,'New quarter evidence');
  assert.deepEqual(a.storage,[]);
  assert.deepEqual(a.copies,['Private quarterly draft']);
  for(const {url,page,options} of a.calls) {
    assert.equal(url,'/api/private-review?mode=personal&view='+page);
    assert.equal(options.cache,'no-store');
    assert.equal(options.method || 'GET','GET');
    assert.equal(options.body,undefined);
    assert.doesNotMatch(JSON.stringify(options),/Private quarterly draft|Other owner/);
  }
});

test('a changed or denied binding revokes an already-open draft before displaying a new one',async()=>{
  for(const invalidate of [{denied:true},{binding:'another-owner'}]) {
    const a=setup(); a.ic(); a.show('insights'); await settle();
    const prepare=()=>a.document.button('Prepare draft').events.click();
    await prepare();
    a.document.querySelector('textarea').edit('Private current draft');
    Object.assign(a,invalidate);
    await prepare();
    assert.ok(!a.document.querySelector('textarea'));
    assert.ok(!a.document.button('Copy draft'));
  }
});

test('a late IC response cannot wipe newer manager edits or restore personal context',async()=>{
  const a=setup();
  let resolve;
  a.delay=new Promise(done=>{resolve=done;});
  a.ic();
  a.delay=null; a.role='manager'; a.binding='manager-one'; a.lead('profile'); await settle();
  const prepare=()=>a.manager.button('Prepare draft').events.click();
  await prepare();
  a.manager.querySelector('textarea').edit('Manager only');
  resolve(); await settle();
  await a.window.events.focus();
  assert.equal(a.external.textContent,'');
  await prepare();
  assert.equal(a.manager.querySelector('textarea')?.value,'Manager only');
});

test('verified absence and prior demo share one deal card, without copying the handoff automatically',async()=>{
 const a=setup();
 a.data.work={...work,coverage:[{id:'event1',deal_url:deal,deal_name:'Example',when:'Tomorrow',
    draft:'Please cover',risk:'Technical pilot',source_url:deal,backup:'Taylor'}]};
 a.ic(); await settle();
 const task=a.tasks[0];
 assert.match(task.textContent,/Technical pilot/);
 assert.match(task.textContent,/Taylor/);
 assert.match(task.textContent,/Verified prior demo/);
 assert.equal(task.querySelector('textarea').value,'Please cover');
 assert.equal(a.document.querySelectorAll('.owner-context').length,1);
 assert.deepEqual(a.copies,[]);
 a.data.work=work; await a.window.events.focus();
 assert.equal(task.querySelector('textarea'),undefined);
 assert.doesNotMatch(task.textContent,/Taylor/);
});

test('manager interventions never expose private buyer feedback even when loaded second',async()=>{
 const a=setup();a.role='manager';a.lead('work');await settle();
 assert.doesNotMatch(a.manager.textContent,/Verified prior demo/);
 const intervention=new Element('details');
 intervention.setAttribute('data-intervention-url',deal);
 intervention.dataset.interventionUrl=deal;
 a.manager.append(intervention);
 a.window.WorkbenchPrivate.interventions(a.manager);
 assert.doesNotMatch(intervention.textContent,/Verified prior demo/);
 a.denied=true;await a.window.events.focus();
 assert.doesNotMatch(a.manager.textContent,/Verified prior demo/);
});
