/* Verified, local, read-only suggestions shared by Customer work and Teamwork. */
(function(root) {
  'use strict';
  function valid(item) {
    return item && typeof item.url === 'string' && typeof item.id === 'string'
      && /^https:\/\/app\.hubspot\.com\/contacts\/[1-9]\d*\/record\/0-3\/[1-9]\d*$/.test(item.url)
      && item.url.split('/').pop() === item.id && /^[a-f0-9]{64}$/.test(item.revision)
      && Array.isArray(item.tags) && item.tags.length > 0
      && ['name','quote','change','blocker','action'].every(k => typeof item[k] === 'string' && item[k].trim());
  }
  function hidden(item) {
    try { return root.localStorage?.getItem('workbench-skip-'+item.revision) === '1'; }
    catch (_) { return false; }
  }
  function mount(host, signals, inside=false) {
    if (!host) return;
    const old = host.querySelector(inside?':scope > .deal-signals':'.deal-signals');
    const rows = Array.isArray(signals?.items) ? signals.items.filter(valid).filter(x=>!hidden(x)).slice(0,3) : [];
    if (!rows.length) { old?.remove(); return; }
    const stamp = JSON.stringify(rows);
    if (old?.signalStamp === stamp) return;
    const make = (tag, copy, cls) => {
      const node = host.ownerDocument.createElement(tag);
      if (copy) node.textContent = copy;
      if (cls) node.className = cls;
      return node;
    };
    const section = make('section',null,'deal-signals');
    section.signalStamp = stamp;
    section.setAttribute('aria-label','Technical opportunities');
    if (!inside) section.append(make('h2','Where you can help'));
    for (const item of rows) {
      const card = make('details'), label = make('summary');
      label.append(make('strong',item.name), make('span',item.tags.join(' · '),'deal-signal-tags'));
      card.append(label);
      const list = make('dl');
      for (const [question,key] of [['What changed?','change'],['What’s in the way?','blocker'],
                                    ['How can I move it forward?','action']]) {
        list.append(make('dt',question),make('dd',item[key]));
      }
      card.append(list);
      if (item.tags.includes('Build Before You Buy')) {
        card.append(make('p','Consider a Codex and SwitchSpot proof using synthetic records. Agree on the acceptance test with the buyer first.','deal-signal-proof'));
      }
      const proof = make('blockquote','“'+item.quote+'”');
      const link = make('a','Open verified deal ↗');
      link.href = item.url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      const hide = make('button','Hide until this changes');
      hide.type = 'button';
      hide.addEventListener('click',()=>{
        try { root.localStorage?.setItem('workbench-skip-'+item.revision,'1'); }
        catch (_) { /* With browser storage off, hide this copy only. */ }
        const next = card.nextElementSibling || card.previousElementSibling;
        card.remove();
        if (!section.querySelector('details')) { section.remove(); host.focus?.(); }
        else next?.querySelector('summary')?.focus();
      });
      const foot = make('div',null,'deal-signal-footer');
      foot.append(link,hide);
      if (item.forecast) card.append(make('small','Forecast · '+item.forecast));
      card.append(proof,foot);
      section.append(card);
    }
    if (old) old.replaceWith(section);
    else if (inside) host.append(section);
    else host.prepend(section);
  }
  function targets(host, links) {
    const map=new Map();
    for(const task of host.querySelectorAll('[data-task-card]')) {
      if (task.closest('[data-external-section]')?.dataset.externalSection!=='dealWork') continue;
      const matches=links({task_id:task.dataset.taskCard});
      if(matches.length!==1) continue;
      const key=matches[0].url;
      if(!map.has(key) || task.hasAttribute('data-demo-build')) map.set(key,task);
    }
    return map;
  }
  function attach(host, signals, links) {
    if (!host || !Array.isArray(signals?.items)) return;
    const rows=signals.items.filter(valid).filter(item=>!hidden(item)).slice(0,3);
    if (!rows.length) return;
    const byDeal=targets(host,links);
    const remaining=[];
    for (const row of rows) {
      const task=byDeal.get(row.url);
      if(task) mount(task.querySelector('.compact-summary')||task,{items:[row]},true);
      else remaining.push(row);
    }
    // Unassigned opportunities have no existing card. Keep them within Deal work.
    if(remaining.length) mount(host.querySelector('[data-external-section="dealWork"]'),{items:remaining},true);
  }
  root.WorkbenchDealSignals={mount,attach,targets};
})(typeof window==='undefined'?globalThis:window);
