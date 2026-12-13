'use strict';
const assert=require('node:assert/strict'),test=require('node:test');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source = fs.readFileSync(path.join(__dirname,'../app/deal-signals.js'),'utf8');
const row={id:'909',revision:'0'.repeat(64),name:'<img onerror="bad">',
           change:'IT added a requirement',blocker:'Migration failed',action:'Test mapping',
           tags:['SE help needed','Build Before You Buy'],quote:'IT needs a migration test.',
           url:'https://app.hubspot.com/contacts/32/record/0-3/909'};
function setup(){
 const saved=new Map(), scope={localStorage:{getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)}};
 vm.runInNewContext(source,scope);
 const doc={createElement:tag=>{
  const node={tag,ownerDocument:doc,children:[],events:{},setAttribute(){},
    set innerHTML(_){assert.fail('Source fields must use textContent');},
    addEventListener(k,fn){this.events[k]=fn;},
    append(...nodes){for(const n of nodes){n.parent=this;this.children.push(n);}},
    prepend(n){n.parent=this;this.children.unshift(n);},
    remove(){this.parent.children=this.parent.children.filter(c=>c!==this);},
    replaceWith(n){this.parent.children[this.parent.children.indexOf(this)]=n;n.parent=this.parent;},
    querySelector(key){
      for (const c of this.children) {
        if(c.tag===key||'.'+c.className===key)return c;
        const nested=c.querySelector(key);if(nested)return nested;
      }
      return null;
    }};
  return node;
 }};
 const host=doc.createElement('section');
 return {host,saved,mount:items=>scope.WorkbenchDealSignals.mount(host,{items})};
}
test('empty and unverified technical recommendations never create a lane',()=>{
 const {host,mount}=setup();
 mount([null,{}, {...row,url:'javascript:alert(0)'},{...row,id:'789'},{...row,blocker:''}]);
 assert.equal(host.children.length,0);
 mount([row]);
 assert.equal(host.querySelector('strong').textContent,row.name);
 assert.match(host.querySelector('p').textContent,/Codex and SwitchSpot/);
 assert.equal(host.querySelector('a').rel,'noopener noreferrer');
 mount([]);
 assert.equal(host.children.length,0);
});
test('repeated refresh preserves the visible card and hide is scoped to one revision',()=>{
 const {host,mount,saved}=setup();
 mount([row]);
 const first=host.children[0];
 mount([row]);
 assert.equal(first,host.children[0]);
 host.querySelector('button').events.click();
 assert.equal(saved.size,1);
 mount([row]);assert.equal(host.children.length,0);
 mount([{...row,revision:'1'.repeat(64)}]);assert.equal(host.children.length,1);
});
