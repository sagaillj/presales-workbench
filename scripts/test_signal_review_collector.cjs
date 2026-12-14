'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),crypto=require('node:crypto');
const {execFileSync}=require('node:child_process');
const now=Date.parse('2026-12-14T01:00:00Z');
const submitKey='s'.repeat(40),pullKey='r'.repeat(40),signKey='h'.repeat(40);
const route={route:'signal_review',schema:1};
const week='2026-12-07';
const id=i=>i.toString(16).padStart(32,'0');
const credit={lane:'credit',outcome:'won',matched:false};
const technical={lane:'technical',blocked:1,open:1,demonstrated:0,accepted:1};
const pattern={lane:'patterns',kind:'friction',category:'product',support:3,exception:true,conflict:false};
const row=(i,fields={})=>({id:id(i),role:'ic',version:'0.17.10',week,facts:credit,...fields});
const batch=examples=>({...route,action:'submit',key:submitKey,examples});
const pull=cursor=>({...route,action:'pull',key:pullKey,week,cursor:cursor||null});

function fixture(){
 const rows=[],props={WB_REVIEW_FORM_ID:'private_example_form_1',WB_REVIEW_ENABLED:'true',
   WB_REVIEW_SUBMIT_KEY:submitKey,WB_REVIEW_PULL_KEY:pullKey,WB_REVIEW_SIGNING_KEY:signKey};
 const flags={title:'Workbench signal review v1',opens:0,locked:false};
 class Clock extends Date{constructor(...args){super(...(args.length?args:[now]));}static now(){return now;}}
 const item={getTitle:()=>flags.title,asParagraphTextItem:()=>item,
   createResponse:value=>({getItem:()=>item,getResponse:()=>value})};
 function add(value){
   const record={id:String(rows.length),value,getId(){return this.id;},
     getTimestamp:()=>new Clock(now),getItemResponses(){return [item.createResponse(this.value)]}};
   rows.push(record);
   return record;
 }
 const form={collectsEmail:()=>!!flags.email,isPublishingSummary:()=>!!flags.summary,canEditResponse:()=>!!flags.edit,
   hasLimitOneResponsePerUser:()=>!!flags.limitOne,
   getItems:()=>[item],getResponses:()=>[...rows].reverse(),getResponse:id=>{
     if(flags.loseReadback){flags.loseReadback=false;throw Error('Readback failed');}
     return rows.find(r=>r.getId()===id);
   },
   createResponse:()=>({withItemResponse:answer=>({submit(){
     const record=add(answer.getResponse());
     if(flags.failAfterSave){flags.failAfterSave=false;throw Error('Uncertain save');}
     return record;
   }})})};
 const ctx=vm.createContext({
   Date:Clock,JSON,ContentService:{MimeType:{JSON:'json'},createTextOutput:text=>({setMimeType:()=>JSON.parse(text)})},
   PropertiesService:{getScriptProperties:()=>({getProperty:key=>props[key]??null})},
   FormApp:{openById:value=>{flags.opens++;assert.equal(value,'private_example_form_1');return form;}},
   Utilities:{
     computeHmacSha256Signature:(s,key)=>crypto.createHmac('sha256',key).update(s).digest(),
     base64EncodeWebSafe:bytes=>Buffer.from(bytes).toString('base64url')},
   LockService:{getScriptLock:()=>({tryLock(){if(flags.locked)return false;flags.locked=true;return true;},
                                  releaseLock(){flags.locked=false;}})}
 });
 for(const file of ['Code.gs','SignalReview.gs']){
   vm.runInContext(fs.readFileSync(path.join(__dirname,'feedback-collector',file),'utf8'),ctx);
 }
 const post=p=>ctx.doPost({postData:{contents:JSON.stringify(p)}});
 return {props,rows,flags,post,add,get:()=>ctx.doGet()};
}

test('Signal review stays isolated from feedback and public health, even while enabled',()=>{
 const f=fixture(),examples=[row(3),row(2,{role:'manager',facts:pattern}),row(1,{facts:technical})];
 assert.deepEqual(f.post(batch(examples)),{ok:true,schema:1,ids:examples.map(r=>r.id)});
 assert.equal(f.rows.length,1);
 assert.deepEqual(f.post(pull()),{ok:true,schema:1,examples,next:null});
 assert.deepEqual(f.get(),{service:'workbench-feedback',schema:1,ready:true,metadata:true});
 for(const value of [submitKey,pullKey,signKey])assert.ok(!f.rows[0].value.includes(value));
 assert.equal(f.flags.locked,false);
});

test('Both roles need distinct, valid keys, the correct fixed route and an enabled destination',()=>{
 for(const mismatch of [{WB_REVIEW_ENABLED:undefined},{enabled:'false'},{WB_REVIEW_FORM_ID:''},
    {WB_REVIEW_SUBMIT_KEY:''},{WB_REVIEW_SIGNING_KEY:pullKey},{WB_REVIEW_PULL_KEY:submitKey}]){
   const f=fixture();Object.assign(f.props,mismatch);
   for(const p of [batch([row(1)]),pull()])assert.equal(f.post(p).ok,false);
   assert.equal(f.flags.opens,0);
 }
 const f=fixture();
 for(const request of [{...pull(),key:submitKey},{...batch([row(1)]),key:pullKey},{...pull(),key:signKey},
    {...pull(),week:'2026-11-23'},{...pull(),week:'2026-12-15'},{...pull(),week:['2026-12-07']},
    {...pull(),key:[pullKey]},{...pull(),schema:true},{...pull(),cursor:'anything'},
    {...pull(),key:''},{...pull(),action:'publish'},{...pull(),form_id:'other'}]){
   const result=f.post(request);
   assert.equal(result.ok,false);
   assert.deepEqual(Object.keys(result),['ok']);
 }
 assert.equal(f.flags.opens,0);
});

test('Strict typed fields keep source data, unsupported dates and contradictory facts out of the Form',()=>{
 const f=fixture();
 for(const invalid of [{transcript:'unrelated'},{role:'admin'},{version:'0.17'},{version:['1.2.3']},{version:'1000.1.1'},
     {id:id(1)+' '},{id:1},{week:'2026-11-23'},{week:'2026-12-21'},{week:'2026-12-08'},
     {facts:{...credit,url:'https://example.test'}},{facts:{...credit,matched:1}},
     {facts:{...credit,outcome:'open'}},{facts:{...technical,blocked:-1}},
     {facts:{...technical,accepted:30}},{facts:{...technical,blocked:0,open:0,accepted:0}},
     {facts:{...technical,demonstrated:true}},{facts:pattern},{role:'manager',facts:{...pattern,support:2}},
     {role:'manager',facts:{...pattern,conflict:'true'}},{role:'manager',facts:{...pattern,category:'named rep'}},
     {role:'manager',facts:{...pattern,subject:'PRIVATE'}},{role:'manager',facts:{...pattern,kind:'individual'}}]){
   assert.equal(f.post(batch([row(0),row(1,invalid)])).ok,false,JSON.stringify(invalid));
 }
 for(const request of [batch([]),batch([row(0),row(0)]),batch([1,2,3,4,5,6].map(i=>row(i))),
     {...batch([row(0)]),email:'PRIVATE'},{...batch([row(0)]),key:submitKey+'!'}])assert.equal(f.post(request).ok,false);
 assert.equal(f.flags.opens,0);
 assert.equal(f.rows.length,0);
});

test('Recovery verifies the saved examples and refuses ID collisions, even in a mixed batch',()=>{
 for(const failure of ['failAfterSave','loseReadback']){
   const f=fixture();f.flags[failure]=true;
   assert.equal(f.post(batch([row(1)])).ok,false);
   assert.equal(f.rows.length,1);
   assert.deepEqual(f.post(batch([row(1)])),{ok:true,schema:1,ids:[id(1)]});
   assert.equal(f.rows.length,1);
   assert.equal(f.post(batch([row(4),row(1,{facts:technical})])).ok,false);
   assert.equal(f.rows.length,1);
   assert.equal(f.post(batch([row(1),row(2)])).ok,true);
   assert.deepEqual(f.post(pull()).examples,[row(1),row(2)]);
   assert.equal(f.flags.locked,false);
 }
});

test('Form privacy drift, malformed saved rows and busy locks fail closed',()=>{
 for(const flag of ['email','summary','edit','limitOne','title','locked']){
   const f=fixture();f.flags[flag]=true;
   assert.equal(f.post(batch([row(1)])).ok,false);
   assert.equal(f.post(pull()).ok,false);
   assert.equal(f.rows.length,0);
 }
 const f=fixture();
 f.post(batch([row(1)]));
 f.rows[0].value=f.rows[0].value.replace('"matched":false','"matched":true');
 assert.deepEqual(f.post(pull()),{ok:false});
 assert.deepEqual(f.post(batch([row(1)])),{ok:false});
 assert.equal(f.rows.length,1);
});

test('The maintainer receives one week, with stable pages and no unverified cursor fallback',()=>{
 const f=fixture();
 const examples=Array.from({length:110},(_,i)=>row(i+100));
 for(let i=0;i<examples.length;i+=5)assert.ok(f.post(batch(examples.slice(i,i+5))).ok);
 assert.equal(f.post(batch([row(1,{week:'2026-12-14'})])).ok,true);
 const a=f.post(pull());
 assert.equal(a.examples.length,100);assert.equal(a.next,a.examples[99].id);
 const b=f.post(pull(a.next));assert.equal(b.next,null);
 assert.deepEqual([...a.examples,...b.examples].map(x=>x.id).sort(),examples.map(x=>x.id).sort());
 assert.deepEqual(f.post(pull(id(1))),{ok:false});
 assert.deepEqual(f.post(pull(id(999))),{ok:false});
});

test('Workbench and the collector accept the same examples for each role',()=>{
 const f=fixture();
 const examples=[row(1),row(2,{facts:technical}),row(3,{role:'manager',facts:pattern}),
    row(4,{role:'manager',facts:{...pattern,conflict:true}}),row(5,{role:'manager',facts:{...credit,matched:true}})];
 assert.equal(f.post(batch(examples)).ok,true);
 const received=f.post(pull());
 const cmd=process.platform==='win32'?'python':'python3';
 execFileSync(cmd,['-B','-c',[
   'import json,sys','sys.path.insert(0,"app")','import signal_examples as samples','import weekly_review',
   'rows=json.load(sys.stdin)["examples"]',
   'assert len(rows)==5 and all(weekly_review.valid_row(x,x["week"]) for x in rows)',
   'assert all(not samples.validate(dict(x["facts"],note="private"),x["role"]) for x in rows)'].join('\n')],
    {cwd:path.join(__dirname,'..'),input:JSON.stringify(received)});
});
