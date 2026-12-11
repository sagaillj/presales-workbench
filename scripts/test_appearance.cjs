const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');const ctx=vm.createContext({module:{exports:{}}});vm.runInContext(fs.readFileSync(require('node:path').join(__dirname,'../app/appearance.js'),'utf8'),ctx);const a=ctx.module.exports;
test('five usable presets meet normal text contrast',()=>{assert.equal(Object.keys(a.presets).length,5);for(const p of Object.values(a.presets)){assert.ok(a.contrast(p.paper,p.ink)>=4.5,p.name);assert.ok(a.contrast(p.surface,p.ink)>=4.5,p.name)}});
test('custom settings allow only supported fonts and hex colors',()=>{assert.equal(JSON.stringify(a.clean({preset:'evil',font:'url(evil)',paper:'red;display:none',ink:'#123456',teal:'#aabbcc'})),JSON.stringify({preset:'classic',font:'system',ink:'#123456',teal:'#aabbcc'}));assert.equal(a.clean(null),null)});
test('General first-setup guide matches canonical model prelude without a model selector',()=>{const prompt=fs.readFileSync(require('node:path').join(__dirname,'../SETUP-PROMPT.txt'),'utf8'),prelude=prompt.split('\n\n').slice(0,2).join('\n\n');assert.equal(a.setupModelPrelude,prelude);const guide=a.setupGuide(),paragraphs=[...guide.matchAll(/<p>([\s\S]*?)<\/p>/g)].map(match=>match[1].replace(/&amp;/g,'&').replace(/&lt;/g,'<').replace(/&gt;/g,'>'));assert.equal(paragraphs.join('\n\n'),prelude);assert.match(guide,/<summary>First setup · Latest GPT Sol · High reasoning<\/summary>/);assert.ok(!/<(?:input|select)|onclick|fetch\(/.test(guide));});

test('opening setup help cannot select the document colorway or rerender settings',()=>{
 const handlers={},writes=[],values=new Map();let renders=0,focuses=0;
 const html={dataset:{theme:'dark'},style:{setProperty(){}}};
 const target={addEventListener(name,fn){handlers[name]=fn},set innerHTML(value){renders++},querySelector(){return {focus(){focuses++}}}};
 const doc={getElementById(id){return id==='appearance-settings'?target:null},documentElement:html};
 const storage={getItem(key){return values.get(key)||null},setItem(key,value){writes.push({key,value});values.set(key,value)}};
 a.mount(doc,storage);const initial=renders;
 const summary={closest(selector){if(selector==='[data-colorway]')return html;return null}};
 handlers.click({target:summary});assert.equal(renders,initial);assert.equal(writes.length,0);assert.equal(focuses,0);
 const button={dataset:{colorway:'daylight'}};
 handlers.click({target:{closest(selector){return selector.includes('data-colorway')?button:null}}});
 assert.equal(renders,initial+1);assert.equal(writes.length,1);assert.equal(JSON.parse(writes[0].value).preset,'daylight');assert.equal(focuses,1);
});
