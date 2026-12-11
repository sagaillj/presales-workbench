const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const app=fs.existsSync(path.join(__dirname,'workbench-navigation.js'))?__dirname:path.join(__dirname,'../app');
function api(file,extra={}){const context={module:{exports:{}},URL,...extra};vm.runInNewContext(fs.readFileSync(path.join(app,file),'utf8'),context);return context.module.exports;}
// Small DOM fixture keeps these regressions offline and independent of a browser package.
function fixture(){
 const elements=[],listeners={},doc={activeElement:null,createElement:tag=>new Element(tag),getElementById:id=>elements.find(el=>el.id===id),querySelector:selector=>selector==='.work-navigation .tabs'?primary:doc.querySelectorAll(selector)[0],querySelectorAll:selector=>elements.filter(el=>el.matches(selector)),addEventListener:(name,fn)=>(listeners[name]??=[]).push(fn)};
 class Element{
  constructor(tag){this.tagName=tag;this.children=[];this.attrs={};this.dataset={};this.handlers={};this.hidden=false;this.textContent='';this.classList={add:()=>{},remove:()=>{}};elements.push(this);}
  get id(){return this.attrs.id;}set id(value){this.attrs.id=value;}
  setAttribute(key,value){this.attrs[key]=String(value);if(key.startsWith('data-'))this.dataset[key.slice(5).replace(/-([a-z])/g,(_,c)=>c.toUpperCase())]=String(value);}
  getAttribute(key){return this.attrs[key]??null;}removeAttribute(key){delete this.attrs[key];}
  matches(selector){const match=selector.match(/^\[([^=\]]+)(?:="([^"]*)")?\]$/);return Boolean(match&&match[1] in this.attrs&&(match[2]===undefined||this.attrs[match[1]]===match[2]));}
  closest(selector){return this.matches(selector)?this:this.parentElement?.closest(selector);}
  detach(node){if(node.parentElement){const siblings=node.parentElement.children;siblings.splice(siblings.indexOf(node),1);}node.parentElement=this;}
  append(...nodes){for(const node of nodes){this.detach(node);this.children.push(node);}}
  prepend(...nodes){for(const node of [...nodes].reverse()){this.detach(node);this.children.unshift(node);}}
  insertBefore(node,before){this.detach(node);this.children.splice(this.children.indexOf(before),0,node);}
  before(node){this.parentElement.insertBefore(node,this);}
  get firstChild(){return this.children[0];}get lastElementChild(){return this.children.at(-1);}
  addEventListener(name,fn){this.handlers[name]=fn;}focus(){doc.activeElement=this;}
 }
 const element=(id,parent)=>{const el=doc.createElement('div');el.id=id;parent?.append(el);return el;};
 const primary=element('primary');const lanes=['external','internal','archive','coaching','insights','career','teamusage'];
 for(const lane of lanes){const tab=element('tab-'+lane,primary);tab.setAttribute('role','tab');tab.setAttribute('data-lane',lane);element(lane+'-panel');}
 element('metrics-overview',doc.getElementById('insights-panel'));element('internal-work',doc.getElementById('internal-panel'));
 const emit=target=>{for(const fn of listeners.click||[])fn({target});};return {doc,primary,emit};
}
test('My profile groups coaching, metrics and usage; Diagnostics lives under Settings',()=>{
 const nav=api('workbench-navigation.js'),{doc,primary}=fixture();let selected;const installed=nav.install({document:doc,select:value=>{selected=value;installed.sync(value);}});
 assert.deepEqual(primary.children.map(el=>el.id),['tab-external','tab-internal','tab-coaching']);
 assert.equal(installed.resolve('operations'),'insights');installed.sync('operations');
 assert.equal(doc.getElementById('insights-panel').hidden,false);assert.equal(doc.getElementById('metrics-main-content').hidden,false);
 assert.equal(doc.getElementById('tab-coaching').getAttribute('aria-selected'),'true');
 assert.equal(doc.getElementById('tab-insights').getAttribute('aria-pressed'),'true');
 installed.sync('teamusage');
 assert.equal(doc.getElementById('coaching-panel').hidden,false);
 assert.equal(doc.getElementById('profile-coaching-content').hidden,true);
 assert.equal(doc.getElementById('tab-teamusage').getAttribute('aria-pressed'),'true');
 const html=fs.readFileSync(path.join(app,'index.html'),'utf8');
 assert.match(html,/<dialog id="settings-dialog"[^]*?id="settings-panel-diagnostics"[^>]*><div id="operations-panel"><\/div>/);
 assert.doesNotMatch(html,/id="tab-operations"/);
 let prevented=false;primary.handlers.keydown({key:'ArrowRight',target:doc.getElementById('tab-internal'),preventDefault(){prevented=true;},stopImmediatePropagation(){}});
 assert.equal(selected,'insights');assert.equal(doc.activeElement.id,'tab-coaching');assert.equal(prevented,true);
 const banner=doc.getElementById('workspace-profile-header').parentElement;
 assert.equal(doc.getElementById('tab-insights').parentElement.parentElement,banner);
 doc.getElementById('profile-meetings-tab').handlers.click();
 assert.equal(selected,'coaching');
 doc.getElementById('tab-coaching').handlers.click({stopImmediatePropagation(){}});
 assert.equal(selected,'insights');
 assert.deepEqual([...Object.keys(nav.contributorTabs)],['metrics','pipeline','highlights','meetings']);
 assert.equal(installed.resolve('career'),'internal');installed.sync('internal');assert.equal(doc.getElementById('career-panel').parentElement.id,'internal-panel');assert.equal(doc.getElementById('tab-career').hidden,true);
});
test('Archive opens from either lane when populated and hides its footer link when empty',()=>{
 const nav=api('workbench-navigation.js'),{doc,emit}=fixture();let selected;const installed=nav.install({document:doc,select:value=>{selected=value;installed.sync(value);}});
 const launchers=doc.querySelectorAll('[data-open-archive]');assert.equal(launchers.length,2);
 assert.ok(launchers.every(button=>button.hidden));
 installed.updateArchive({items:2,deleted:1});
 for(const button of launchers){emit(button);assert.equal(selected,'archive');assert.equal(doc.activeElement.getAttribute('data-archive-back'),'');emit(doc.activeElement);assert.equal(selected,button.dataset.openArchive);assert.equal(doc.activeElement,button);}
 assert.equal(launchers[0].textContent,'Open Archive · 2');assert.equal(doc.getElementById('tab-archive').hidden,false);
 installed.updateArchive({items:0,deleted:1});assert.equal(launchers[0].textContent,'Recently deleted · 1');assert.equal(launchers[0].hidden,false);
 installed.updateArchive({items:0,deleted:0});assert.ok(launchers.every(button=>button.hidden));
 assert.equal(doc.getElementById('tab-archive').hidden,false);
});
test('career cards retain source proof and private choices without task or savings controls',()=>{
 const career=api('career-opportunities.js');const html=career.roleHTML({id:'one',employer:'HubSpot',title:'<Solutions Architect>',decision:'saved',source:{author:'Example manager',at:'2026-12-01T10:00:00Z',url:'https://example.invalid/source',excerpt:'An exact example excerpt'},fit_evidence:[{author:'User',at:'2026-12-01T09:00:00Z',url:'https://example.invalid/goal',excerpt:'My stated career direction'}],fit_reasons:['Matches your explicit goal'],locations:['Remote'],url:'javascript:bad()',requirements_to_check:['Confirm location'],eligibility_note:'Eligibility has not been assessed.'});
 for(const value of ['&lt;Solutions Architect&gt;','An exact example excerpt','My stated career direction','data-career-decision="saved"','aria-pressed="true"'])assert.ok(html.includes(value),value);
 for(const value of ['data-done','data-task-card','javascript:','data-archive-card'])assert.ok(!html.includes(value),value);
});
