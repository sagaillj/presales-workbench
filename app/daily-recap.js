'use strict';
window.WorkbenchDailyRecap = (() => {
  const displayed = new WeakMap();
  const loading = new WeakSet();

  function element(tag, text, css) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (css) node.className = css;
    return node;
  }

  function render(host, recap) {
    if (!recap?.cards?.length) return;
    const date = new Intl.DateTimeFormat('en-US', {month:'long',day:'numeric',timeZone:'UTC'})
      .format(new Date(recap.date + 'T00:00:00Z'));
    const button = element('button', undefined, 'daily-recap-launch');
    button.type = 'button';
    button.setAttribute('aria-haspopup','dialog');
    const label = element('span','Daily recap');
    button.append(label, element('small',date), element('span','›','daily-recap-chevron'));
    button.lastChild.setAttribute('aria-hidden','true');

    const dialog = element('dialog',undefined,'daily-recap-dialog');
    dialog.setAttribute('aria-label','Daily recap for ' + date);
    const header = element('header');
    const heading = element('div');
    heading.append(element('p',date,'daily-recap-date'),element('h2','What Workbench did'));
    const close = element('button','×','daily-recap-close');
    close.type = 'button';
    close.setAttribute('aria-label','Close daily recap');
    close.addEventListener('click',() => dialog.close());
    header.append(heading,close);

    const cards = element('div',undefined,'daily-recap-cards');
    for (const item of recap.cards) {
      const card = element('article',undefined,'daily-recap-card');
      card.append(element('h3',item.title),element('p',item.detail));
      if (item.links?.length) {
        const links = element('div',undefined,'daily-recap-links');
        for (const destination of item.links) {
          const link = element('a',destination.label);
          link.href = destination.url;
          link.rel = 'noreferrer noopener';
          link.target = '_blank';
          links.append(link);
        }
        card.append(links);
      }
      cards.append(card);
    }
    dialog.append(header,cards);
    if (recap.partial) dialog.append(element('p','The review finished with source gaps. These actions were verified.','daily-recap-note'));
    if (recap.sample) dialog.append(element('p','Fictional example','daily-recap-note'));
    button.addEventListener('click',() => dialog.showModal());
    dialog.addEventListener('click',event => {
      if (event.target !== dialog) return;
      const rect = dialog.getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right ||
          event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
    });
    dialog.addEventListener('close',() => button.focus());
    host.replaceChildren(button,dialog);
  }

  async function mount(host, path) {
    if (!host || loading.has(host) || host.querySelector('dialog[open]')) return;
    loading.add(host);
    try {
      const response = await fetch(path,{cache:'no-store'});
      if (!response.ok) return;
      const recap = await response.json();
      const signature = JSON.stringify(recap);
      if (displayed.get(host) === signature || host.querySelector('dialog[open]')) return;
      displayed.set(host,signature);
      if (recap?.cards?.length) render(host,recap);
      else host.replaceChildren();
    } catch (error) {
      console.warn('Could not render daily recap.',error);
    } finally {
      loading.delete(host);
    }
  }
  return {mount};
})();
