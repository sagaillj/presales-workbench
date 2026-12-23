'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source=name=>fs.readFileSync(path.join(__dirname,'../app',name),'utf8');
const flush=()=>new Promise(resolve=>setImmediate(resolve));
function fixture(){
 const events={},elements={},timers=new Map(),requests=[];
 let next=1;
 const on=(name,fn)=>{events[name]=fn;};
 const element=()=>({dataset:{},hidden:false,addEventListener:on,querySelector:()=>element(),contains:()=>false,
  before(){},append(){},setAttribute(){},toggleAttribute(){},replaceChildren(){},getScreenCTM:()=>null});
 const doc={createElement:element,createElementNS:element,querySelector:()=>null,getElementById:id=>elements[id],
  addEventListener:on,dispatchEvent(){},hidden:false};
 const set=(fn,ms)=>{timers.set(++next,{fn,ms});return next;};
 const scope={document:doc,location:{search:'?mode=personal'},URLSearchParams,queueMicrotask,addEventListener:on,
  setTimeout:set,setInterval:set,clearTimeout:id=>timers.delete(id),clearInterval:id=>timers.delete(id),
  MutationObserver:class{constructor(fn){events.mutation=fn;}observe(){}},ResizeObserver:class{observe(){}},
  CustomEvent:class{},fetch:async(url,options)=>{requests.push({url,options});return {ok:true,json:async()=>scope.reply};}};
 const run=name=>vm.runInNewContext(source(name),scope);
 const delays=()=>[...timers.values()].map(t=>t.ms).sort((a,b)=>a-b);
 const fire=ms=>[...timers.values()].find(t=>t.ms===ms).fn();
 return {scope,run,events,elements,doc,delays,requests,fire,element};
}

test('live activity sleeps while hidden, reads once on resume and tracks active/manual work promptly',async()=>{
 const f=fixture(),{scope,events,doc,requests,delays,fire}=f;
 const button=f.elements['manual-review-run']=f.element();
 doc.querySelector=f.element;scope.reply={active:false};
 f.run('live-activity.js');events.DOMContentLoaded();await flush();
 assert.equal(requests.length,1);assert.deepEqual(delays(),[30000]);
 button.dataset.running='true';events.click();await flush();assert.deepEqual(delays(),[2500]);
 button.dataset.running='false';
 scope.reply={active:true,started_at:'2026-12-01T00:00:00Z'};
 await fire(2500);assert.deepEqual(delays(),[1000,2500]);
 doc.hidden=true;events.visibilitychange();events.focus();assert.deepEqual(delays(),[]);
 doc.hidden=false;events.visibilitychange();events.focus();assert.deepEqual(delays(),[100]);
 scope.reply={active:false,manual_review:{active:true}};
 await fire(100);assert.equal(requests.length,3);assert.deepEqual(delays(),[2500]);
 scope.reply={active:false};await fire(2500);assert.deepEqual(delays(),[30000]);
 let finish;scope.reply=new Promise(resolve=>{finish=resolve;});
 const pending=fire(30000);events.focus();doc.hidden=true;events.visibilitychange();
 finish({active:true});await pending;assert.deepEqual(delays(),[]);assert.equal(requests.length,5);
});

test('demo settings only fetch in a visible general tab and keep the revision being edited',async()=>{
 const f=fixture(),{scope,doc,elements,events,requests,delays}=f;
 const dialog=elements['settings-dialog']={open:false};
 const panel=elements['settings-panel-general']={hidden:false};
 const host=elements['demo-flow-settings']=f.element();
 f.run('demo-preparation.js');events.DOMContentLoaded();events.focus();
 assert.equal(requests.length,0);assert.deepEqual(delays(),[]);
 scope.reply={preferences:{revision:1,flow:['First'],notes:''}};
 dialog.open=true;events.mutation();events.focus();await flush();
 assert.equal(requests.length,1);assert.match(host.innerHTML,/First/);assert.deepEqual(delays(),[60000]);
 panel.hidden=true;events.mutation();events.focus();assert.deepEqual(delays(),[]);assert.equal(requests.length,1);
 panel.hidden=false;let finish;scope.reply=new Promise(resolve=>{finish=resolve;});
 events.mutation();
 const flow=elements['demo-standard-flow']={value:'Draft',defaultValue:'First'};
 elements['demo-preferences-notes']={value:'',defaultValue:''};
 finish({preferences:{revision:2,flow:['Changed elsewhere']}});await flush();
 assert.doesNotMatch(host.innerHTML,/Changed elsewhere/);
 events.focus();assert.equal(requests.length,2);
 scope.reply={revision:3,flow:['Draft']};
 const save=events.submit({target:{id:'demo-flow-form'},preventDefault(){}});
 flow.value='Typing during save';await save;
 assert.equal(JSON.parse(requests[2].options.body).revision,1);
 assert.equal(flow.defaultValue,'Draft');assert.equal(flow.value,'Typing during save');
 doc.hidden=true;events.visibilitychange();assert.deepEqual(delays(),[]);
});

test('job tracker skips an open batch or focused timeline and drops stale responses',async()=>{
 const f=fixture(),{scope,events,doc,requests,delays}=f;
 let queue={activity:[{task_id:'a',status:'running'}]},blocked=true,renders=0,refreshes=0;
 doc.querySelector=()=>blocked;
 f.run('workbench-schedule.js');
 scope.WorkbenchSchedule.trackJobs({getQueue:()=>queue,setQueue:q=>{queue=q;},redraw:()=>renders++,refresh:()=>refreshes++});
 assert.equal(requests.length,0);
 blocked=false;let finish;scope.reply=new Promise(resolve=>{finish=resolve;});
 events.close();events.focus();assert.equal(requests.length,1);
 blocked=true;finish({activity:[{task_id:'a',status:'complete'}]});await flush();
 assert.equal(renders,0);assert.equal(queue.activity[0].status,'running');
 doc.hidden=true;events.visibilitychange();assert.deepEqual(delays(),[]);
 blocked=false;doc.hidden=false;events.visibilitychange();await flush();
 assert.equal(renders,1);assert.equal(refreshes,1);events.focus();assert.equal(requests.length,2);
});

test('fingerprint excludes only the calendar check timestamp and does not mutate the payload',()=>{
 const html=source('index.html'),fingerprint=vm.runInNewContext(html.match(/^function viewFingerprint\(next\)\{[^]*?^\}/m)[0]+';viewFingerprint');
 const current={checked_at:1,snapshot:{calendar_refresh:{checked_at:2,status:'fresh'},schedule:[{checked_at:3}]}};
 const next=structuredClone(current);next.snapshot.calendar_refresh.checked_at=8;
 assert.equal(fingerprint(next),fingerprint(current));assert.equal(next.snapshot.calendar_refresh.checked_at,8);
 next.snapshot.calendar_refresh.status='stale';assert.notEqual(fingerprint(next),fingerprint(current));
 next.snapshot.calendar_refresh.status='fresh';next.snapshot.schedule[0].checked_at=4;
 assert.notEqual(fingerprint(next),fingerprint(current));
 assert.notEqual(fingerprint({...current,checked_at:2}),fingerprint(current));
});

test('IC scripts install once per page',()=>{
 const scripts=Array.from(source('index.html').matchAll(/<script [^>]*src="([^"]+)"/g),m=>m[1]);
 assert.ok(scripts.includes('/workbench-updates.js'));assert.equal(new Set(scripts).size,scripts.length);
});

test('Activity notices dispatch progress even before Codex claims the exact task',async()=>{
 const f=fixture(),{scope}=f;
 f.run('workbench-schedule.js');
 const jobs=scope.WorkbenchSchedule;
 const first={task_id:'first',status:'queued'},second={task_id:'second',status:'queued'};
 let queue={activity:[first,second],dispatch:{ready:true}},renders=0;
 scope.reply={activity:queue.activity,dispatch:{ready:true,running:true,starting_ids:['first']}};
 jobs.trackJobs({getQueue:()=>queue,setQueue:q=>{queue=q;},redraw:()=>renders++,refresh:()=>assert.fail('No settlement yet')});
 await flush();
 assert.equal(renders,1);assert.equal(jobs.jobLabel(queue,first),'Starting Codex');
 assert.equal(jobs.jobLabel(queue,second),'Waiting for another task');
 const held={items:[{status:'running',return_pending:true}],dispatch:{ready:true,review_required:true}};
 assert.ok(jobs.batchBusy(held));assert.match(jobs.jobLabel(held,second),/previous outcome/);
 assert.match(jobs.jobLabel({dispatch:{ready:false}},first),/unavailable/);
});
