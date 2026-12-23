const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const scope={module:{exports:{}},URL};vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../app/demo-preparation.js'),'utf8'),scope);const ui=scope.module.exports;
const card={id:'demo-build:123',deal_name:'Example customer',deal_url:'https://example.test/deal/123',flow:['Outcome first','Customer proof'],flow_basis:'Your standard flow',source:{url:'https://example.test/source',author:'Rep',at:'2026-12-02T10:00:00Z',excerpt:'Please prepare this demo.'}};
test('the card exposes its actual flow, source and one build action',()=>{const html=ui.bodyHTML(card);assert.ok(html.includes('Outcome first\nCustomer proof')&&html.includes('data-demo-agenda='));assert.ok(html.includes('Please prepare this demo.'));assert.equal((html.match(/data-build-demo=/g)||[]).length,1);assert.ok(!html.includes('type="checkbox"'));assert.match(html, /<li>Outcome first<\/li>/);assert.match(html, /More context/);assert.doesNotMatch(html,/Save agenda|Open deal/);});
test('source and user-supplied flow cannot create executable markup',()=>{const html=ui.bodyHTML({...card,deal_name:'<img src=x onerror=bad()>',flow:['<script>bad()</script>'],source:{...card.source,excerpt:'</blockquote><script>bad()</script>'}});assert.ok(!html.includes('<script>'));assert.ok(!html.includes('<img'));assert.ok(html.includes('&lt;script&gt;'));});
test('unsafe schemes and embedded credentials do not become action links',()=>{for(const value of ['javascript:alert(1)','http://example.test','https://user:password@example.test','not a URL'])assert.equal(ui.safeUrl(value),'');assert.ok(!ui.bodyHTML({...card,deal_url:'javascript:bad',source:{...card.source,url:'javascript:bad'}}).includes('href="javascript:'));});

test('portable demo rows render with the common ordering and completion controls',()=>{
 const html=fs.readFileSync(path.join(__dirname,'../app/index.html'),'utf8');
 const names=['createdDate','compactHeading','compactSummary','compactControls','demoTaskCard'];
 const code=names.map(name=>html.match(new RegExp('^function '+name+'\\([^]*?^}', 'm'))?.[0]).join('\n');
 const ctx={WorkbenchDemoPreparation:ui,data:{},esc:s=>String(s??''),prose:s=>String(s??''),dealRecordLinks:()=>[],dealMetadata:()=>'',orderHandle:()=>'<button data-order-handle></button>',taskDates:()=>'',doneButton:()=>'<button data-done></button>'};
 vm.runInNewContext(code,ctx);
 const row=ctx.demoTaskCard({task_id:card.id,title:'Example customer · Prepare for a demo',demo_build:card},4);
 assert.doesNotMatch(row,/data-task-handoff|Do this for me/);assert.match(row,/data-task-card="demo-build:123"/);assert.match(row,/data-order-handle/);assert.match(row,/data-done/);assert.match(row,/>04</);assert.match(row,/Example customer/);
});

test('the build action explains scope and provides hover and keyboard help',()=>{const html=ui.bodyHTML(card);assert.match(html,/>Build this for me<\/button>/);assert.doesNotMatch(html,/paste|prompt|copy/i);assert.ok(html.includes('aria-label="How demo preparation works"'));assert.ok(html.includes('aria-describedby="demo-build:123-help"'));assert.ok(html.includes('role="tooltip" id="demo-build:123-help"'));assert.ok(html.includes('existing DDG account or job'));assert.match(html,/No messages or invitations are sent/);const css=fs.readFileSync(path.join(__dirname,'../app/demo-preparation.css'),'utf8');assert.ok(css.includes('.demo-agenda-editor'));assert.ok(css.includes('.demo-build-help:hover'));assert.ok(css.includes('.demo-build-help:focus-within'));});

function clickFixture({demo=true,ready=true,slack=false}={}){
 const task=demo?{task_id:card.id,demo_build:{...card,build_attempt:'attempt-1'}}:{task_id:'general-task'};
 if(slack)task.external_view='first-touchpoints';
 const requests=[],messages=[],listeners={},nodes=[];
 const element=()=>({dataset:{},classList:{add(){}},addEventListener(){},setAttribute(){},append(){},
  querySelector:()=>({}),before(){},hasAttribute:()=>false});
 const primary={...element(),disabled:true};
 const agenda={dataset:{demoAgenda:card.id,agendaRevision:'3',buildRevision:'scope-1'},value:'Edited step\n Second step '};
 const container={dataset:{taskCard:task.task_id},querySelector(selector){
  if(selector===(demo?'[data-build-demo]':'[data-task-handoff]'))return primary;
  if(selector==='[data-demo-agenda]'&&demo)return agenda;
  if(slack&&selector.includes('[data-reply-slack]'))return {};
  if(slack&&selector.includes('[role="tabpanel"]'))return {querySelector:()=>({value:'Edited draft'})};
  if(selector==='[data-delegate-id]'&&primary.dataset.delegateId)return primary;
  return null;
 }};
 primary.closest=selector=>selector==='[data-task-card]'?container:primary;
 const document={body:{append(){}},dispatchEvent(){},addEventListener:(name,fn)=>{listeners[name]=fn;},
  querySelectorAll:selector=>selector==='[data-task-card]'?[container]:[],
  createElement:()=>{const node=element();nodes.push(node);return node;}};
 const data={morning_plan:{priorities:[task],internal:[]},delegation_queue:{items:[],dispatch:{ready}}};
 const api={document,WorkbenchReplies:{slackMarkup:value=>value},Event:class{},fetch:async(url,opts)=>{
  requests.push({url,body:JSON.parse(opts.body)});
  return {ok:true,json:async()=>({status:'queued'})};
 }};
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../app/workbench-schedule.js'),'utf8'),api);
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../app/delegation.js'),'utf8'),api);
 const mount=()=>api.WorkbenchDelegation.mount({data,api:path=>path,load:async()=>{},toast:message=>messages.push(message)});
 mount();mount();
 return {primary,requests,messages,nodes,click:()=>listeners.click({target:primary,preventDefault(){},stopImmediatePropagation(){}})};
}
test('one click queues the visible agenda once, with scope and no second generic action',async()=>{
 const f=clickFixture();
 assert.equal(f.primary.textContent,'Build this for me');
 assert.equal(f.nodes.filter(node=>node.dataset.delegateContext).length,1);
 await Promise.all([f.click(),f.click()]);
 assert.deepEqual(f.requests,[{url:'/api/do-for-me',body:{action:'queue',task_id:card.id,build_revision:'scope-1',
  build_attempt:'attempt-1',agenda_revision:3,flow:['Edited step','Second step']}}]);
 assert.match(f.messages[0],/queued/i);
 assert.doesNotMatch(f.messages[0],/started|complete/);
});
test('a missing runner never downgrades a demo to a scheduled or copied request',async()=>{
 const f=clickFixture({ready:false});
 assert.equal(f.primary.disabled,true);
 assert.match(f.primary.title,/verified local runner/);
 await f.click();
 assert.deepEqual(f.requests,[]);
});
test('ordinary delegated work uses the direct action without a demo payload',async()=>{
 const f=clickFixture({demo:false});
 assert.equal(f.primary.textContent,'Do this for me');
 assert.match(f.primary.title,/Draft-only requests stay drafts/);
 await f.click();
 assert.deepEqual(f.requests,[{url:'/api/do-for-me',body:{action:'queue',task_id:'general-task'}}]);
});
test('approved outreach explains the send before a single click and preserves the edit',async()=>{
 const f=clickFixture({demo:false,slack:true});
 assert.equal(f.primary.textContent,'Send Slack draft');
 await Promise.all([f.click(),f.click()]);
 assert.deepEqual(f.requests,[{url:'/api/do-for-me',body:{action:'queue',task_id:'general-task',slack_text:'Edited draft'}}]);
});
