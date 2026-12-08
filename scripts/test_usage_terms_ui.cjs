const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function fixture(withNamed) {
    const callbacks = {}, posts = [], nodes = {};
    const disclosure = {terms_version:'2026-12-01.2', usage_schema:2, recipient_binding:'fixed_workbench_maintainer'};
    const named = {accepted:false, configured:true, revision:6, disclosure:{terms_version:'2026-12-02.1'}};
    const state = {accepted:false, configured:true, workspace_mode:'demo', revision:4, disclosure,
        ...(withNamed ? {named_reporting:named} : {})};
    function node(id) {
        return nodes[id] ||= {innerHTML:'', checked:false, disabled:false, children:[], close() {}};
    }
    for(const id of ['usage-reporting-panel','usage-accept-check','usage-accept-button','usage-acceptance-dialog','pilot-work-email'])node(id);
    node('pilot-work-email').value = 'tester@example.test';
    const document = {getElementById:id=>nodes[id]||null, addEventListener:(name,handler)=>callbacks[name]=handler,
        dispatchEvent(){}, body:{}};
    const fetch = async (_, options) => {
        if(options.method==='POST')posts.push(JSON.parse(options.body));
        return {ok:true, json:async()=>options.method==='POST'
            ? {...state, accepted:true, ...(withNamed ? {named_reporting:{...named,accepted:true}} : {})}
            : state};
    };
    vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../app/usage-reporting.js'),'utf8'),
        {document, location:{search:''}, fetch, MutationObserver:class{observe(){}}, Event:class{}});
    return {posts, disclosure, named,
        async load(){callbacks.DOMContentLoaded(); await new Promise(resolve=>setImmediate(resolve));},
        async accept(checked){
            node('usage-accept-check').checked=checked;
            await callbacks.submit({target:{id:'pilot-acceptance-form'},preventDefault(){}});
        }};
}

test('one checked pilot acknowledgement submits the work email and both exact disclosures', async()=>{
    const app=fixture(true);
    await app.load();
    await app.accept(false);
    assert.equal(app.posts.length,0);
    await app.accept(true);
    assert.deepEqual(app.posts,[{action:'accept_pilot', accepted:true, revision:4, disclosure:app.disclosure,
        named_revision:6, named_disclosure:app.named.disclosure, work_email:'tester@example.test'}]);
});

test('legacy aggregate view submits only its own disclosure', async()=>{
    const app=fixture(false);
    await app.load();
    await app.accept(true);
    assert.deepEqual(app.posts,[{action:'accept',accepted:true,revision:4,disclosure:app.disclosure}]);
});
