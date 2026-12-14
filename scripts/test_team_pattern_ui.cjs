'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const source = readFileSync(require.resolve('../app/signal-pilot.js'), 'utf8');
const deal = 'https://app.hubspot.com/contacts/32/record/0-3/123';
const call = 'https://app.gong.io/call?id=123';
const buyer = {at:'2026-12-09T00:11:00Z', at_local:'2026-12-08', deal_url:deal, source_url:call,
  se_name:'Alex', buyer_verified:true, offset_seconds:123,
  observation:'The buyer asked for an order sync test.'};

class Node {
  constructor(tag) {
    this.tagName=tag.toUpperCase(); this.children=[]; this.dataset={}; this.isConnected=true;
  }
  addEventListener() {}
  setAttribute(key,value) {this[key]=value;}
  querySelector() {return null;}
  append(...items) {this.children.push(...items);}
  prepend(item) {this.children.unshift(item);}
  replaceChildren(...items) {this.children=items;}
  get textContent() {return this.children.map(c=>typeof c==='string'?c:c.textContent).join('');}
  set textContent(value) {this.children=[value];}
  find(type) {
    return [this,...this.children.flatMap(c=>typeof c==='string'?[]:c.find(type))]
      .filter(n=>n.tagName===type || n.className===type);
  }
}

async function render(evidence,{role='manager',mode='preview',search='',verified=true}={}) {
  const host=new Node('main'), window={}, views=[];
  const document={createElement:tag=>new Node(tag), querySelectorAll:()=>[], addEventListener() {}};
  const fetch=async url=>{
    const view=new URL(url,'http://localhost').searchParams.get('view');
    views.push(view);
    const row={title:'Sync tests',kind:'friction',action:'Try a sample file.',count:4,lost_with_issue:4,evidence};
    const data={mode,binding:'local',revision:1,credit:{state:'verified',items:[]},patterns:{
      state:verified?'verified':'partial',rollup:verified?{lost:5,won:5,closed:10}:{},items:[row]}};
    return {ok:true,json:async()=>data};
  };
  vm.runInNewContext(source,{window,document,location:{search},URL,URLSearchParams,fetch});
  window.WorkbenchPilot.init(role);
  window.WorkbenchPilot.metrics(host,'all');
  await new Promise(resolve=>setImmediate(resolve));
  return {host,views};
}

test('Manager preview keeps a buyer sentence readable and both sources accessible',async()=>{
  const {host}=await render([buyer,{...buyer,source_url:deal}]);
  const [example,shared]=host.find('pilot-example');
  assert.match(host.textContent,/Buyers flagged this on 4 of 5 lost deals/);
  assert.equal(example.children[0].textContent,'Alex’s buyer asked for an order sync test.');
  const [record,source]=example.find('A');
  assert.deepEqual([record.textContent,record.href,source.textContent,source.href],['buyer',deal,'asked',call]);
  assert.match(source['aria-label'],/Call 2:03 · 2026-12-08/);
  assert.equal(source.rel,'noopener noreferrer');
  assert.equal(shared.find('A').length,1);
  assert.doesNotMatch(host.textContent,/Evidence ·|independent examples/);
});

test('Exceptions, debriefs and unverified actors stay distinct, incomplete totals stay hidden',async()=>{
  const {host}=await render([{...buyer,buyer_verified:false,observation:'A rep tested <mapping>.'},
    {...buyer,counterexample:true,buyer_verified:false,se_name:'',observation:'Exception — Buyer needed a sandbox.'},
    {...buyer,debrief:true,observation:'Verified post-close debrief — '+buyer.observation}],{verified:false});
  const [rep,exception,debrief]=host.find('pilot-example');
  assert.match(rep.textContent,/On Alex’s deal, a rep tested <mapping>/);
  assert.equal(rep.find('A')[1].textContent,'tested');
  assert.match(exception.textContent,/Exception · This deal — Buyer needed/);
  assert.match(debrief.textContent,/Post-close debrief · Alex’s buyer asked/);
  assert.doesNotMatch(host.textContent,/Buyers flagged/);
});

test('Customer team names are not interpreted as buyer statements, and negatives remain intact',async()=>{
  const {host}=await render([{...buyer,observation:'The customer success team asked for a sandbox.'},
    {...buyer,observation:'The buyer could not verify the receipt.'}]);
  const [team,negative]=host.find('pilot-example');
  assert.match(team.textContent,/On Alex’s deal, the customer success team asked/);
  assert.equal(negative.find('A')[1].textContent,'could not verify');
});

test('Silent mode, ICs and other profile views never request team evidence',async()=>{
  for(const options of [{mode:'silent'},{role:'ic'},{search:'?person=alex'},{search:'?preview=1'}]){
    const {host,views}=await render([buyer],options);
    assert.ok(!views.includes('patterns'));
    assert.equal(host.find('pilot-example').length,0);
  }
});
