const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../app/product-feedback.js'),'utf8');

for(const status of ['submitted_verified','submitted_user_reported','sent_user_reported','skipped']){
 test('a finished feedback card clears after reload: '+status,async()=>{
  let mount;
  const card={hidden:false,innerHTML:'<article>old confirmation</article>',
   replaceChildren(){this.innerHTML=''},scrollIntoView(){}};
  vm.runInNewContext(source,{
   document:{querySelector:selector=>selector==='#product-feedback'?card:null,addEventListener:(_event,fn)=>{mount=fn}},
   window:{addEventListener(){}},location:{search:'',hash:status==='skipped'?'':'#feedback'},
   URLSearchParams,fetch:async()=>({ok:true,json:async()=>({
    eligible:true,due:false,record:{status},
   })})
  });
  await mount();
  assert.equal(card.hidden,true);
  assert.equal(card.innerHTML,'');
 });
}
