'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const source = ['signal-pilot','weekly-review'].map(file=>readFileSync(require.resolve('../app/'+file+'.js'),'utf8')).join('\n');
const settle = () => new Promise(resolve=>setImmediate(resolve));
const owner = {workspace_mode:'personal',profile:{identity:{email:'user@example.test',verified:true}}};
const base = {binding:'verified',revision:5};
const sample = {id:'case',role:'ic',version:'0.17.10',origin:'team',category:'Credit',
  facts:'Closed won',evidence:['<img> is just text.'],vote:null};
const first = {...base,total:1,reviewed:0,week:'2026-12-07',case:sample,results:[]};
const reveal = {...first,revision:6,case:{...sample,vote:'yes',decision:'show',proposal:'Check the assignment.'}};
const settings = {...base,consent:'latest',disclosure:'Specific disclosure for this collector.',enabled:false,state:'ready'};
const response = (data,status=200)=>({ok:status===200,status,json:async()=>data});

// Minimal connected DOM. No browser storage, credentials or collector calls.
class Node {
  constructor(tag){
    this.tag=tag;this.events={};this.dataset={};this.children=[];
    this.classList={toggle:(cls,on)=>{this.className=on?cls:'';}};
  }
  get isConnected(){return this.tag==='document' || !!this.parentElement?.isConnected;}
  set textContent(value){this.text=value;this.replaceChildren();}
  get textContent(){return (this.text||'')+this.children.map(n=>n.textContent).join(' ');}
  set innerHTML(_){throw Error('Unexpected HTML insertion');}
  append(...items){
    for(let item of items){
      if(typeof item==='string')item=Object.assign(new Node('text'),{text:item});
      item.parentElement=this;this.children.push(item);
    }
  }
  prepend(item){item.parentElement=this;this.children.unshift(item);}
  remove(){
    if(this.parentElement)this.parentElement.children=this.parentElement.children.filter(n=>n!==this);
    this.parentElement=null;
  }
  replaceWith(item){this.parentElement.append(item);this.remove();}
  replaceChildren(...items){for(const child of this.children)child.remove();this.append(...items);}
  setAttribute(key,value){this[key]=value;}
  addEventListener(key,cb){this.events[key]=cb;}
  focus(){this.focused=true;}
  matches(selector){
    if(selector==='[hidden]')return this.hidden;
    if(selector==='[data-weekly-view]')return !!this.dataset.weeklyView;
    if(selector==='[data-pilot-slot]')return !!this.dataset.pilotSlot;
    if(selector.startsWith('[data-pilot-slot='))return selector==='[data-pilot-slot="'+this.dataset.pilotSlot+'"]';
    return selector===this.tag || this.className?.split(' ').includes(selector.slice(1)) && selector.startsWith('.');
  }
  closest(s){return this.matches(s)?this:this.parentElement?.closest(s);}
  querySelectorAll(s){
    return this.children.flatMap(n=>[...(s.split(',').some(x=>n.matches(x))?[n]:[]),...n.querySelectorAll(s)]);
  }
  querySelector(s){return this.querySelectorAll(s)[0];}
  button(label){return this.querySelectorAll('button').find(node=>node.textContent===label);}
}

function setup({role='ic',mode='silent',search='?mode=personal',verified=true}={}){
  const document=new Node('document'),window=new Node('window'),host=new Node('section');
  document.append(host);
  document.createElement=tag=>new Node(tag);
  document.getElementById=()=>host;
  const location={search};
  const app={calls:[],host,window,document,location,next:()=>response(first)};
  const fetch=async (url,options)=>{
    if(url.startsWith('/api/signal-pilot?'))return response({...base,mode,activity:false});
    const body=options.body && JSON.parse(options.body);
    app.calls.push({url,headers:options.headers,method:options.method,cache:options.cache,body});
    return app.next();
  };
  vm.runInNewContext(source,{window,document,location,fetch,URLSearchParams});
  const pilot=window.WorkbenchPilot;
  app.open=(lane='internal')=>{
    if(role==='ic'){
      document.events['workbench-view-change']({detail:{lane}});
      pilot.ic(verified?owner:{workspace_mode:'sample'});
    }else{
      pilot.init(verified?'manager':null);
      if(lane==='internal')pilot.weekly(host);
      if(lane==='teamusage')pilot.usage(host);
    }
  };
  return app;
}

test('IC and manager see only eligible private samples in Internal work',async()=>{
  for(const role of ['ic','manager']){
    for(const options of [{verified:false},{mode:'off'},{search:'?sample=1'},{search:'?person=alex'},
      {search:'?preview'},{search:'?mode=personal&mode=personal'},{search:'?settings'},{search:'?manager=1'}]){
      const app=setup({role,...options});
      app.open();await settle();app.open('teamusage');await settle();
      assert.deepEqual(app.calls,[]);
      assert.equal(app.host.querySelector('.weekly-review'),undefined);
      assert.equal(app.host.querySelector('.weekly-sharing'),undefined);
    }
    const app=setup({role});
    app.next=()=>response({});
    app.open();await settle();
    assert.equal(app.host.textContent,'');
    assert.equal(app.calls[0].headers['X-Workbench-View'],role);
    assert.equal(app.calls[0].cache,'no-store');
    assert.equal(app.calls[0].url,'/api/weekly-review?mode=personal&view=card');
  }
});

test('One blind vote reveals the proposal, then one rating finishes with a private summary',async()=>{
  const app=setup(),{host,calls}=app;
  app.open();await settle();
  assert.match(host.textContent,/Dec 7, 2026/);
  assert.match(host.textContent,/<img> is just text/);
  assert.doesNotMatch(host.textContent,/recommendation|Workbench stayed|assignment/);
  assert.equal(host.querySelector('.weekly-proof').open,true);
  host.querySelector('.weekly-review').open=true;
  host.querySelector('.weekly-proof').open=false;
  const yes=host.button('Yes');
  app.next=()=>response(reveal);
  yes.events.click();yes.events.click();await settle();
  assert.equal(calls.length,2);
  assert.equal(calls[1].url,'/api/weekly-review?mode=personal');
  assert.equal(calls[1].method,'POST');
  assert.deepEqual(calls[1].body,{...base,action:'vote',week:first.week,id:'case',vote:'yes'});
  assert.equal(host.querySelector('.weekly-review').open,true);
  assert.equal(host.querySelector('.weekly-proof').open,false);
  assert.equal(host.querySelector('h4').focused,true);
  assert.match(host.textContent,/Check the assignment/);
  assert.equal(host.button('Yes'),undefined);
  app.next=()=>response({...first,case:null,reviewed:1,revision:7,results:[{...reveal.case,rating:'helpful'}]});
  yes.events.click();
  await host.button('Useful').events.click();
  assert.deepEqual(calls[2].body,{...base,revision:6,action:'rate',week:first.week,id:'case',rating:'helpful'});
  assert.match(host.textContent,/1 of 1 suggestions useful/);
  assert.match(host.textContent,/No verified quiet cases/);
  assert.equal(host.querySelector('button'),undefined);
  assert.equal(host.querySelector('h3').focused,true);
});

test('Quiet and unverified outcomes use different options and denominators',async()=>{
  const app=setup({role:'manager'}),{host}=app;
  const quiet={...reveal.case,decision:'quiet',vote:'unsure',proposal:'Skip alert.',role:'manager',origin:'local'};
  app.next=()=>response({...reveal,case:quiet,sync_issue:true});
  app.open();await settle();
  assert.match(host.textContent,/Team sync is incomplete/);
  assert.match(host.textContent,/Manager · Local sample/);
  assert.ok(host.button('Missed a useful action'));
  assert.equal(host.button('Useful'),undefined);
  app.next=()=>response({...first,case:null,total:3,reviewed:3,results:[
    {...quiet,rating:'miss'},{...quiet,rating:'quiet'},{...reveal.case,rating:'unknown'}]});
  await host.button('Can’t verify').events.click();
  assert.equal(app.calls[1].body.rating,'unknown');
  assert.match(host.textContent,/No verified suggestions · 1 of 2 quiet cases missed · 1 unverified/);
});

test('A detached or late request cannot restore private data, including after role and route changes',async()=>{
  const app=setup(),{host,window}=app;
  let finish;
  app.next=()=>new Promise(resolve=>{finish=resolve;});
  app.open();await settle();
  app.open('external');finish(response(first));await settle();
  assert.equal(host.textContent,'');
  app.next=()=>response(first);
  app.open();await settle();
  app.next=()=>new Promise(resolve=>{finish=resolve;});
  window.events.focus();
  app.next=()=>response(reveal);
  await host.button('Yes').events.click();
  finish(response(first));await settle();
  assert.match(host.textContent,/Check the assignment/);
  app.location.search='?person=alex';window.events.popstate();
  assert.equal(host.textContent,'');
});

test('A conflict offers a read-only refresh, then a mismatched binding clears the view',async()=>{
  const app=setup(),{host}=app;
  app.open();await settle();
  app.next=()=>response({error:'conflict'},409);
  await host.button('Yes').events.click();
  assert.equal(host.button('Refresh').focused,true);
  assert.doesNotMatch(host.textContent,/Closed won/);
  app.next=()=>response(reveal);
  await host.button('Refresh').events.click();
  assert.equal(app.calls.filter(item=>item.method==='POST').length,1);
  assert.equal(host.querySelector('.weekly-review').open,true);
  app.next=()=>response({...first,binding:'new-account'});
  app.window.events.focus();await settle();
  assert.equal(host.textContent,'');
});

test('Sharing has separate explicit consent, current disclosure, revocation and denial',async()=>{
  for(const role of ['ic','manager']){
    const app=setup({role}),{host,calls}=app;
    app.next=()=>response(settings);
    app.open('teamusage');await settle();
    assert.equal(calls[0].url,'/api/weekly-review?mode=personal&view=settings');
    const box=host.querySelector('.weekly-sharing'),toggle=box.querySelector('input');
    assert.match(box.textContent,/Specific disclosure/);
    const local=host.button('Save local settings'),mode=host.querySelector('select');
    assert.equal(local.disabled,true);
    mode.value='off';mode.events.change();
    assert.equal(local.disabled,false);
    assert.ok(box.closest('.pilot-unsaved'));
    mode.value='silent';mode.events.change();
    assert.equal(local.disabled,true);
    assert.ok(!box.closest('.pilot-unsaved'));
    assert.equal(toggle.checked,false);
    assert.equal(box.button('Save sharing').disabled,true);
    toggle.checked=true;toggle.events.change();
    assert.equal(calls.length,1);
    assert.equal(box.button('Save sharing').disabled,false);
    app.next=()=>response({...settings,revision:6,enabled:true,state:'pending'});
    await box.button('Save sharing').events.click();
    assert.deepEqual(calls[1].body,{...base,action:'sharing',enabled:true,consent:'latest'});
    const updated=host.querySelector('.weekly-sharing');
    assert.match(updated.textContent,/Pending delivery/);
    const uncheck=updated.querySelector('input');
    assert.equal(uncheck.checked,true);
    uncheck.checked=false;uncheck.events.change();
    app.next=()=>response({},403);
    await updated.button('Save sharing').events.click();
    assert.deepEqual(calls[2].body,{...base,revision:6,action:'sharing',enabled:false,consent:'latest'});
    assert.equal(host.querySelector('.weekly-sharing'),undefined);
  }
});
