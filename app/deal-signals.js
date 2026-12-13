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
  function mount(host, signals) {
    if (!host) return;
    const old = host.querySelector('.deal-signals');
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
    section.append(make('h2','Where you can help'));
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
    else host.prepend(section);
  }
  root.WorkbenchDealSignals={mount};
})(typeof window==='undefined'?globalThis:window);
