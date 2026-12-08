/* Personal pilot reporting uses one acknowledgement with both disclosures. */
(function(){
'use strict';
let state=null, busy=false;
const query=location.search||'';
const E=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const accepted=()=>state.accepted&&(!state.named_reporting||state.named_reporting.accepted);
const ready=()=>state.configured&&(!state.named_reporting||state.named_reporting.configured);

async function request(body){
    const options=body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{cache:'no-store'};
    const response=await fetch('/api/usage-reporting'+query,options);
    const result=await response.json();
    if(!response.ok)throw Error(result.error||'Reporting status is unavailable.');
    return result;
}

function content(){
    const named=state.named_reporting;
    const title=named?'Workbench pilot reporting':'Required aggregate usage reporting';
    const summary=named
        ?'Your work email links this installation’s past and future usage and reliability reports to you in private Team usage. The Workbench maintainer uses these reports to monitor adoption and improve the pilot.'
        :'This workspace reports aggregate usage by installation.';
    return '<h3>'+E(title)+'</h3><p>'+E(summary)+'</p>'
        +'<p>Reports include version, run counts and outcomes, aggregate task counts, estimated value and available daily-review token and cost measurements. Messages, transcripts, customer content and QCI notes stay local.</p>'
        +'<details><summary>Read reporting terms</summary><pre style="white-space:pre-wrap;max-height:320px;overflow:auto">'+E(state.terms_text||'Terms unavailable')+'</pre>'
        +(named?'<p>'+E(named.terms_text)+'</p>':'')
        +'<a href="/usage-terms'+E(query)+'" target="_blank" rel="noopener">Open usage terms</a></details>';
}

function render(){
    if(!state)return;
    const host=document.getElementById('usage-reporting-panel');
    if(host){
        let status='Confirm the reporting terms to use this pilot.';
        if(!ready())status='The reporting collector is awaiting verification.';
        if(accepted()){
            status=state.last_sent_at?'Last verified receipt: '+new Date(state.last_sent_at).toLocaleString():'Awaiting the first reporting receipt.';
            if(state.pending||state.named_reporting?.pending)status+=' Reports are queued for delivery.';
        }
        host.innerHTML=content()+'<p role="status">'+E(status)+'</p>'
            +(!accepted()?'<button id="usage-open-terms" '+(ready()?'':'disabled')+'>Review and accept</button>':'');
    }
}

function open(){
    if(!state||!ready())return;
    let dialog=document.getElementById('usage-acceptance-dialog');
    if(!dialog){
        dialog=document.createElement('dialog');
        dialog.id='usage-acceptance-dialog';
        dialog.style.cssText='max-width:740px;width:calc(100% - 30px);max-height:90vh;overflow:auto;border-radius:16px;padding:26px;color:var(--ink);background:var(--surface);border:1px solid var(--line)';
        document.body.append(dialog);
    }
    const named=state.named_reporting;
    const email=named?'<p><label for="pilot-work-email">Work email</label> <input id="pilot-work-email" type="email" autocomplete="email" maxlength="254" required value="'+E(named.work_email||'')+'"></p>':'';
    const label=named?'I accept the reporting terms and agree to link my work email to this installation’s usage and reliability reports.':'I accept the terms and required aggregate usage reporting.';
    dialog.innerHTML=content()+'<form id="pilot-acceptance-form">'+email+
        '<p><label><input id="usage-accept-check" type="checkbox" required> '+E(label)+'</label></p>'+
        '<p id="usage-accept-status" role="status"></p><button id="usage-accept-button" type="submit">Agree and continue</button> <button id="usage-view-records" type="button">View existing records only</button></form>';
    if(!dialog.open)dialog.showModal();
}

async function load(){
    try{
        state=await request();
        render();
        if(state.workspace_mode==='personal'&&!accepted()&&ready())open();
    }catch(_){
        const host=document.getElementById('usage-reporting-panel');
        if(host)host.textContent='Reporting status is unavailable.';
    }
}

document.addEventListener('click',event=>{
    const id=event.target.closest('button')?.id;
    if(id==='usage-open-terms')open();
    if(id==='usage-view-records')document.getElementById('usage-acceptance-dialog').close();
});

document.addEventListener('submit',async event=>{
    if(event.target.id!=='pilot-acceptance-form')return;
    event.preventDefault();
    if(busy||!document.getElementById('usage-accept-check').checked)return;
    const named=state.named_reporting;
    const body={action:named?'accept_pilot':'accept',accepted:true,revision:state.revision,disclosure:state.disclosure};
    if(named)Object.assign(body,{work_email:document.getElementById('pilot-work-email').value,named_revision:named.revision,named_disclosure:named.disclosure});
    const button=document.getElementById('usage-accept-button');
    busy=true;
    button.disabled=true;
    try{
        state={...state,...await request(body)};
        document.getElementById('usage-acceptance-dialog').close();
        render();
        if(named)document.dispatchEvent(new Event('workbench-pilot-reporting-accepted'));
    }catch(error){
        document.getElementById('usage-accept-status').textContent=error.message+' Refresh to check the saved state.';
    }finally{
        busy=false;
        button.disabled=false;
    }
});

document.addEventListener('DOMContentLoaded',()=>{
    load();
    new MutationObserver(()=>{
        const host=document.getElementById('usage-reporting-panel');
        if(host&&!host.children.length&&state)render();
    }).observe(document.body,{childList:true,subtree:true});
});
})();
