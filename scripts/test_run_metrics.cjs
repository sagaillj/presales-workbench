'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const rt=require('../app/run-metrics.js');
const empty={counts:{completed:0,quiet:0,partial:0,failed:0,blocked:0,cancelled:0,expired:0,
 interrupted:0,unverified:0,active:0,skipped:0},ended:0,verified:0,timed:0,retries:0,
 completion_pct:null,mean_s:null,min_s:null,max_s:null,p50_s:null,p95_s:null,verified_mean_s:null,
 observed_usd:null,unknown_costs:0,observed_usd_per_finish:null};
function fixture(){
 const summary={...empty,counts:{...empty.counts,completed:1,failed:1},ended:2,verified:1,timed:2,completion_pct:50,
 mean_s:80,min_s:60,max_s:100,p50_s:80,p95_s:100,verified_mean_s:100,observed_usd:.5,observed_usd_per_finish:.5};
 const weekly=['2026-11-02','2026-11-09','2026-11-16','2026-11-23','2026-11-30','2026-12-07'].map((week,i)=>({...i===5?summary:empty,week}));
 const lane={summary,weekly,runs:[{start:'private sample',note:'unshared'}],schedule:{message:'private'}};
 return {through:'2026-12-12',lanes:{daily:lane,hourly:lane},warnings:[]};
}
test('summaries export only validated aggregates and render private labels safely',()=>{
 const data=fixture(), file=rt.snapshot(data);
 assert(!JSON.stringify(file).includes('private'));
 assert(!JSON.stringify(file).includes('unshared'));
 const html=rt.comparison([{name:'<test>.json',data:file}],'daily');
 assert(html.includes('&lt;test&gt;'));assert(!html.includes('<test>'));
 assert(html.includes('50.0% (1/2)'));assert(html.includes('$0.500'));assert(html.includes('1m 40s'));
 assert.equal(rt.time(3600),'1h 0m 0s');assert.equal(rt.time(null),'—');
});
test('reject extra fields, incomplete trends, contradictory totals and invalid cost',()=>{
 for(const mutate of [
   f=>f.email='sample',
   f=>f.daily.summary.raw='private',
   f=>f.daily.weekly[1].week='2026-10-09',
   f=>f.daily.summary.completion_pct=100,
   f=>f.daily.summary.max_s=-1,
   f=>f.daily.summary.observed_usd_per_finish=null,
   f=>f.daily.summary.min_s=300,
   f=>f.daily.weekly[1].counts.active=1,
   f=>f.daily.weekly.splice(2,1),
   f=>f.daily.summary.verified='bad'
 ]){
   const f=JSON.parse(JSON.stringify(rt.snapshot(fixture())));
   mutate(f);
   assert.equal(rt.validate(f),false);
 }
 assert.throws(()=>rt.snapshot({...fixture(),warnings:['Missing receipts']}));
});
function named(week='2026-12-07',schema_version=2){
 const work_email='example@example.invalid',installation='example-installation',observed_at=week+'T16:00:00Z';
 const report={work_email,installation,schema_version,observed_at,identity_basis:'user_confirmed_work_email',
  kind:'workbench_named_adoption',usage:{week,installation,observed_at},report_id:week+'-current',
  runs:{completed:1,partial:1,failed:1,blocked:0,cancelled:0,expired:1,active:1}};
 if(schema_version===2)report.detail={runs:[
  {start_at:week+'T10:00:00Z',finished_at:week+'T10:10:00Z',state:'completed'},
  {start_at:week+'T11:00:00Z',finished_at:week+'T11:02:30Z',state:'partial'},
  {start_at:week+'T12:00:00Z',finished_at:null,state:'failed'},
  {start_at:week+'T13:00:00Z',finished_at:week+'T14:00:00Z',state:'expired'},
  {start_at:week+'T15:40:00Z',finished_at:null,state:'active'}
 ]};
 return report;
}
test('selected user aggregates latest weekly counts once and only actual detail clocks',()=>{
 const current=named(),base=named('2026-11-30',1),old=named('2026-12-07',1);
 old.usage.observed_at=old.observed_at='2026-12-07T14:00:00Z';old.report_id='earlier';old.runs.failed=0;
 const data={work_email:current.work_email,reports:[current,base,old,current]};
 const stats=rt.reported(data);
 assert.equal(stats.weekly.length,2);
 assert.equal(stats.weekly[0].timed,0);assert.equal(stats.weekly[0].mean_s,null);
 assert.deepEqual(stats.summary,{ended:8,active:2,completed:2,completion_pct:25,timed:2,
   mean_s:375,min_s:150,max_s:600,p50_s:375,p95_s:600});
 const html=rt.reportedHTML(data);
 assert(html.includes('Weekly details'));assert(html.includes('Nov 30'));
 assert.equal((html.match(/<progress /g)||[]).length,3);
 assert(rt.reportedHTML({...data,reports:[base]}).includes('No durations were reported.'));
 assert(html.includes('6m 15s'));assert(html.includes('25.0% (1/4)'));
 assert(!html.includes(current.installation));assert(!html.includes(current.work_email));
 assert(!html.includes('T10:00:00Z'));assert(!html.includes('Verified'));
});
test('user changes and malformed details cannot display unrelated or stale results',()=>{
 const node={innerHTML:''},host={querySelector:()=>node};
 const r=named();
 rt.mountUser(host,{work_email:r.work_email,reports:[r]});
 assert(node.innerHTML.includes('6m 15s'));
 rt.mountUser(host,{work_email:'someone.else@example.invalid',reports:[r]});
 assert(!node.innerHTML.includes('6m 15s'));
 for(const mutate of [
  r=>r.work_email='someone.else@example.invalid',
  r=>r.kind='unknown',
  r=>r.usage.installation='different',
  r=>r.runs.completed=0,
  r=>r.detail.runs[0].finished_at=r.detail.runs[4].start_at.replace('15:','22:'),
  r=>r.detail.runs[0].finished_at=r.detail.runs[0].start_at.replace('10:','08:'),
  r=>r.detail.runs[4].finished_at=r.observed_at
 ]){
  const modified=named();mutate(modified);
  assert.equal(rt.reported({work_email:r.work_email,reports:[modified]}),null);
 }
 assert.equal(rt.reported(null),null);
});
