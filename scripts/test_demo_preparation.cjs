const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const scope={module:{exports:{}},URL};vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../app/demo-preparation.js'),'utf8'),scope);const ui=scope.module.exports;
const card={id:'demo-build:123',deal_name:'Example customer',deal_url:'https://example.test/deal/123',flow:['Outcome first','Customer proof'],flow_basis:'Your standard flow',source:{url:'https://example.test/source',author:'Rep',at:'2026-12-02T10:00:00Z',excerpt:'Please prepare this demo.'}};
test('the card exposes its actual flow, source and one copy action',()=>{const html=ui.bodyHTML(card);assert.ok(html.includes('Outcome first\nCustomer proof')&&html.includes('data-demo-agenda='));assert.ok(html.includes('Please prepare this demo.'));assert.equal((html.match(/data-copy-demo-prep=/g)||[]).length,1);assert.ok(!html.includes('type="checkbox"'));assert.match(html, /<li>Outcome first<\/li>/);assert.match(html, /More context/);assert.doesNotMatch(html,/Save agenda|Open deal/);});
test('source and user-supplied flow cannot create executable markup',()=>{const html=ui.bodyHTML({...card,deal_name:'<img src=x onerror=bad()>',flow:['<script>bad()</script>'],source:{...card.source,excerpt:'</blockquote><script>bad()</script>'}});assert.ok(!html.includes('<script>'));assert.ok(!html.includes('<img'));assert.ok(html.includes('&lt;script&gt;'));});
test('unsafe schemes and embedded credentials do not become action links',()=>{for(const value of ['javascript:alert(1)','http://example.test','https://user:password@example.test','not a URL'])assert.equal(ui.safeUrl(value),'');assert.ok(!ui.bodyHTML({...card,deal_url:'javascript:bad',source:{...card.source,url:'javascript:bad'}}).includes('href="javascript:'));});

test('portable demo rows render with the common ordering and completion controls',()=>{
 const html=fs.readFileSync(path.join(__dirname,'../app/index.html'),'utf8');
 const names=['createdDate','compactHeading','compactSummary','compactControls','demoTaskCard'];
 const code=names.map(name=>html.match(new RegExp('^function '+name+'\\([^]*?^}', 'm'))?.[0]).join('\n');
 const ctx={WorkbenchDemoPreparation:ui,data:{},esc:s=>String(s??''),prose:s=>String(s??''),dealRecordLinks:()=>[],dealMetadata:()=>'',orderHandle:()=>'<button data-order-handle></button>',taskDates:()=>'',doneButton:()=>'<button data-done></button>'};
 vm.runInNewContext(code,ctx);
 const row=ctx.demoTaskCard({task_id:card.id,title:'Example customer · Prepare for a demo',demo_build:card},4);
 assert.match(row,/data-task-card="demo-build:123"/);assert.match(row,/data-order-handle/);assert.match(row,/data-done/);assert.match(row,/>04</);assert.match(row,/Example customer/);
});

test('the build handoff explains copying and provides hover and keyboard help',()=>{const html=ui.bodyHTML(card);assert.ok(html.includes('Copy Codex demo build prompt'));assert.ok(html.includes('aria-label="How demo preparation works"'));assert.ok(html.includes('aria-describedby="demo-build:123-help"'));assert.ok(html.includes('role="tooltip" id="demo-build:123-help"'));assert.ok(html.includes('Copies this agenda into a Codex prompt.'));assert.ok(html.includes('existing DDG account or job'));assert.ok(html.includes('Breeze'));const css=fs.readFileSync(path.join(__dirname,'../app/demo-preparation.css'),'utf8');assert.ok(css.includes('.demo-agenda-editor'));assert.ok(css.includes('.demo-build-help:hover'));assert.ok(css.includes('.demo-build-help:focus-within'));});
