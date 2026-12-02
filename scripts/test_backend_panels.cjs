const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
test('absent or hidden private panels never poll the maintainer endpoint',()=>{
 for(const hidden of [undefined,true]){
  const events={},timers=[],calls=[];
  const context={URLSearchParams,Intl,location:{search:''},document:{getElementById:id=>id==='teamusage-panel'&&hidden!==undefined?{hidden,innerHTML:''}:null,addEventListener:(name,fn)=>events[name]=fn},setInterval:fn=>timers.push(fn),fetch:url=>{calls.push(url);return Promise.resolve({ok:true,json:async()=>({})})}};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../app/operations.js'),'utf8'),context);
  events.DOMContentLoaded();timers.forEach(fn=>fn());assert.deepEqual(calls,[]);
 }
});
