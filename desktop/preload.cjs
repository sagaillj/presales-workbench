'use strict';

const {ipcRenderer} = require('electron');
const DEAL = /^https:\/\/app\.hubspot\.com\/contacts\/53\/record\/0-3\/(\d{1,22})\/?$/;
let current;
let dockToggle;
let view;
const drafts = new Map();
const currentWorkspace = () => ({
  scope:'workspace',
  route:location.pathname === '/manager' ? location.pathname + location.search : '/'
});
const draftKey = selection => selection ? (selection.route||selection.deal||selection.task) + ':' + (selection.provider || 'codex') : '';
const codexGlyph='<svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true"><path fill="#6e63ee" d="M12 2.5c3.2 0 5.5 1.7 6.4 4.1 2.1.6 3.6 2.5 3.6 4.8 0 2.2-1.2 4-3.2 4.8-.6 2.9-3.1 5.2-6.7 5.2-3.4 0-5.9-1.8-6.8-4.5A5.4 5.4 0 0 1 2 12c0-2.5 1.4-4.6 3.8-5.3 1-2.6 3.1-4.2 6.2-4.2Z"/><path d="m7.2 9.8 2.8 2.5-2.8 2.5m5.3 0h3.9" fill="none" stroke="#fff" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const trayGlyph = '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><rect x="2" y="3" width="16" height="14" rx="2"/><path d="M12 3v14M14 7h2M14 10h2"/></svg>';
let dismissNarrowDay;
const refreshGlyph='<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15.5 6.4a6.3 6.3 0 1 0 .6 6m.2-9v4.3h-4.3"/></svg>';
const starterQuestions = [
  ['What’s next?', 'What’s the next action on this deal, who owns it, and what saved evidence supports it?'],
  ['Draft a reply', 'Draft a short reply I can review and send about the next step on this deal. Use only the saved evidence and preserve who owns each commitment.'],
];

const element = (tag, text, classes) => {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (classes) node.className = classes;
  return node;
};
function button(label, classes) {
  const control = element('button', label, classes);
  control.type = 'button';
  return control;
}
function invoke(method, ...args) {
  return ipcRenderer.invoke('workbench:chat:' + method, ...args);
}
async function showLuther(selection) {
  const reply = await ipcRenderer.invoke('workbench:luther:show', selection, document.documentElement.dataset.theme);
  if (reply.error) {
    const notice = element('p', reply.error, 'wb-luther-toast');
    notice.setAttribute('role', 'status');
    document.body.append(notice);
    setTimeout(() => notice.remove(), 5500);
  }
}
function message(role, initial, sources = [], provider = 'codex') {
  const entry = element('article', null, 'wb-ask-message');
  entry.dataset.role = role;
  const owner = element('strong', role === 'assistant' ? (provider === 'claude' ? 'Claude Code' : 'Codex') : 'You');
  const text = element('p', initial);
  const heading = element('div', null, 'wb-ask-message-heading');
  heading.append(owner);
  if (role === 'assistant' && initial) {
    const copy = button('Copy', 'quiet-button wb-ask-copy');
    copy.setAttribute('aria-label', 'Copy answer');
    copy.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(initial);
        copy.textContent = 'Copied';
      } catch {
        copy.textContent = 'Select to copy';
      }
    });
    heading.append(copy);
  }
  entry.append(heading, text);
  if (sources.length) {
    const links = element('ul', null, 'wb-ask-sources');
    links.setAttribute('aria-label', 'Sources cited');
    for (const source of sources) {
      const item = element('li');
      const link = element('a', '[' + source.id + '] ' + source.label + ' ↗');
      link.href = source.url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      item.append(link);
      if (source.asOf) item.append(element('small', source.asOf));
      links.append(item);
    }
    entry.append(links);
  }
  return {entry, text};
}
function renderHistory(messages) {
  view.history.replaceChildren(...messages.map(row => message(row.role, row.text, row.sources, row.provider).entry));
  view.history.scrollTop = view.history.scrollHeight;
}
function mountDialog() {
  const sheet = element('dialog', null, 'wb-ask-sheet');
  sheet.id = 'workbench-ask-sidebar';
  sheet.setAttribute('aria-labelledby', 'wb-ask-title');
  const title = element('h2', 'Ask Codex');
  title.id = 'wb-ask-title';
  const deal = element('p', null, 'wb-ask-subtitle');
  const close = button('×', 'quiet-button wb-ask-close');
  close.setAttribute('aria-label', 'Close Ask Codex');
  close.addEventListener('click', () => sheet.close());
  const intro = element('div');
  const provider = element('select', null, 'wb-ask-provider');
  provider.setAttribute('aria-label', 'Assistant for this chat');
  const defaultOption = element('option', 'Codex');
  defaultOption.value = 'codex';
  const claude = element('option', 'Claude Code · Sign-in needed');
  claude.value = 'claude';
  claude.disabled = true;
  provider.append(defaultOption, claude);
  provider.addEventListener('change', event => {
    if (event.isTrusted && current && !view.pending) void open({...current, provider: provider.value});
  });
  intro.append(title, deal, provider);
  const header = element('header');
  header.append(intro, close);
  const history = element('section', null, 'wb-ask-history');
  history.setAttribute('aria-label', 'Conversation');
  const status = element('p', null, 'wb-ask-status');
  status.setAttribute('role', 'status');
  const input = element('textarea');
  input.placeholder = 'What changed on this deal?';
  input.setAttribute('aria-label', 'Question for Codex');
  input.rows = 2;
  input.maxLength = 1200;
  input.required = true;
  input.addEventListener('input', () => drafts.set(draftKey(current), input.value));
  const suggestions = element('div', null, 'wb-ask-starters');
  suggestions.setAttribute('aria-label', 'Suggested questions');
  for (const [label, question] of starterQuestions) {
    const control = button(label, 'quiet-button');
    control.addEventListener('click', () => {
      input.value = question;
      drafts.set(draftKey(current), question);
      updateSuggestions();
      input.focus();
    });
    suggestions.append(control);
  }
  input.addEventListener('input', updateSuggestions);
  const send = element('button', 'Ask Codex', 'wb-ask-send');
  send.type = 'submit';
  const stop = button('Stop', 'quiet-button');
  stop.hidden = true;
  stop.addEventListener('click', event => {if (event.isTrusted) void invoke('stop');});
  const actions = element('div', null, 'wb-ask-actions');
  actions.append(status, stop, send);
  const composer = element('form', null, 'wb-ask-composer');
  composer.append(suggestions, input, actions);
  composer.addEventListener('submit', submit);
  input.addEventListener('keydown', event => {
    if (event.key === 'Enter' && (event.metaKey || event.ctrlKey) && !send.disabled) {
      event.preventDefault();
      composer.requestSubmit();
    }
  });
  sheet.append(header, history, composer);
  sheet.addEventListener('close', () => {
    if (sheet.open) return;
    // Workbench pauses refreshes for edited textareas in its document.
    // The chat already retains its own draft, so leave no hidden edit behind.
    input.value = '';
    delete document.body.dataset.workbenchAskOpen;
    syncDockToggle();
  });
  sheet.addEventListener('keydown',event=>{if(event.key==='Escape'){event.stopPropagation();sheet.close();}});
  document.body.append(sheet);
  return {sheet, title, deal, provider, claude, history, status, suggestions, input, send, stop, pending: null};
}
function updateSuggestions() {
  view.suggestions.hidden = Boolean(view.input.value.trim()) || view.input.disabled;
}
function working(busy) {
  view.send.disabled = busy;
  view.input.disabled = busy;
  view.stop.hidden = !busy;
  view.provider.disabled = busy;
  updateSuggestions();
}
function showPanel(){
  dismissNarrowDay?.();
  if(!view.sheet.open)view.sheet.show();
  if (getComputedStyle(view.sheet).position === 'absolute') view.sheet.scrollIntoView({block:'nearest'});
  document.body.dataset.workbenchAskOpen='true';
  syncDockToggle();
}
function syncDockToggle() {
  const open = view?.sheet.open === true;
  dockToggle?.setAttribute('aria-expanded', String(open));
  dockToggle?.setAttribute('aria-label', (open ? 'Close' : 'Open') + ' Codex sidebar');
}
function mountSidebarControls() {
  const workspace = document.querySelector('.workspace');
  const daySidebar = document.getElementById('day-sidebar');
  const managerSchedule = document.getElementById('manager-schedule');
  const header = document.querySelector('.compact-header');
  const dayToggle = document.getElementById('sidebar-toggle');
  const utility = dayToggle?.closest('.screen-utility');
  if (!header || !dayToggle || !utility) return;
  document.body.classList.add('wb-desktop-dock');
  utility.classList.add('wb-desktop-utility');
  const left = element('nav', null, 'screen-utility wb-sidebar-controls');
  left.setAttribute('aria-label', 'Left tray');
  const right = element('nav', null, 'screen-utility wb-sidebar-controls wb-sidebar-controls-right');
  right.setAttribute('aria-label', 'Right tray');
  dayToggle.innerHTML = trayGlyph;
  dockToggle = button('', 'sidebar-toggle');
  dockToggle.innerHTML = trayGlyph;
  dockToggle.title = 'Codex sidebar';
  dockToggle.setAttribute('aria-controls', 'workbench-ask-sidebar');
  view ||= mountDialog();
  working(true);
  view.stop.hidden = true;
  syncDockToggle();
  dockToggle.addEventListener('click', () => {
    if (view.sheet.open) {
      view.sheet.close();
      return;
    }
    const workspace = currentWorkspace();
    if (!current || (current.scope === 'workspace' && workspace.route !== current.route)) {
      void open(workspace);
      return;
    }
    view.input.value = drafts.get(draftKey(current)) || '';
    updateSuggestions();
    showPanel();
  });
  left.append(dockToggle);
  right.append(dayToggle);
  document.body.append(left, right);
  const trays = element('div', null, 'wb-desktop-trays');
  trays.append(view.sheet);
  if (daySidebar) trays.append(daySidebar);
  if (managerSchedule) trays.append(managerSchedule);
  const reviewNotice = document.getElementById('nightly-review-notice');
  const trayAnchor = reviewNotice && reviewNotice.parentElement === header.parentElement ? reviewNotice : header;
  trayAnchor.after(trays);
  const fitLeft = () => document.body.style.setProperty('--wb-workbench-left', header.getBoundingClientRect().left + 'px');
  fitLeft();
  new ResizeObserver(fitLeft).observe(header);
  window.addEventListener('resize', fitLeft);
  const narrow = matchMedia('(max-width:1100px)');
  const inlineDay = matchMedia('(width < 2000px)');
  dismissNarrowDay = () => {
    if (narrow.matches && workspace?.dataset.sidebar === 'open') dayToggle.click();
    if (narrow.matches && managerSchedule?.open) managerSchedule.close();
  };
  narrow.addEventListener('change', () => { if (view.sheet.open) dismissNarrowDay(); });
  if (workspace) new MutationObserver(() => {
    if (workspace.dataset.sidebar !== 'open') return;
    if (narrow.matches && view.sheet.open) view.sheet.close();
    if (inlineDay.matches) daySidebar?.scrollIntoView({block:'nearest'});
  }).observe(workspace, {attributes:true, attributeFilter:['data-sidebar']});
  if (managerSchedule) new MutationObserver(() => {
    if (!managerSchedule.open) return;
    if (narrow.matches && view.sheet.open) view.sheet.close();
    if (inlineDay.matches) managerSchedule.scrollIntoView({block:'nearest'});
  }).observe(managerSchedule,{attributes:true,attributeFilter:['open']});
}
async function open(selection) {
  view ||= mountDialog();
  if (view.pending) {
    showPanel();
    return false;
  }
  current = selection;
  const label = selection.provider === 'claude' ? 'Claude' : 'Codex';
  view.provider.value = selection.provider === 'claude' ? 'claude' : 'codex';
  view.title.textContent = 'Ask '+label;
  view.send.textContent='Ask '+label;
  view.input.setAttribute('aria-label', 'Question for ' + label);
  view.deal.textContent = 'Saved Workbench evidence';
  view.input.placeholder = selection.scope === 'workspace' ? 'What needs my attention?' : 'What changed on this card?';
  view.suggestions.toggleAttribute('data-workspace', selection.scope === 'workspace');
  view.status.textContent = 'Opening conversation…';
  view.input.value = drafts.get(draftKey(selection)) || '';
  view.history.replaceChildren();
  working(true);
  view.stop.hidden = true;
  showPanel();
  try {
    const result = await invoke('open', selection);
    if (current !== selection) return;
    if (result.error) {
      view.status.textContent = result.error;
      return false;
    }
    renderHistory(result.value.messages);
    view.claude.disabled = !result.value.claude.available;
    view.claude.textContent = result.value.claude.available ? 'Claude Code' : 'Claude Code · Sign-in needed';
    view.provider.title = result.value.claude.reason || '';
    view.deal.textContent = result.value.title;
    view.status.textContent = 'Uses saved Workbench evidence';
    working(false);
    if (view.sheet.open) view.input.focus();
    return true;
  } catch {if (current === selection) view.status.textContent = 'Could not open this chat. Reopen the card to retry.';}
}
async function submit(event) {
  event.preventDefault();
  const prompt = view.input.value.trim();
  if (!prompt || view.send.disabled || !current) return;
  if (current.scope === 'workspace' && currentWorkspace().route !== current.route) {
    void open(currentWorkspace());
    return;
  }
  const label = current.provider === 'claude' ? 'Claude' : 'Codex';
  const selected = current;
  const userMessage = message('user', prompt).entry;
  view.pending = message('assistant', '', [], selected.provider);
  view.history.append(userMessage, view.pending.entry);
  view.history.scrollTop = view.history.scrollHeight;
  view.status.textContent = 'Connecting to ' + label + '…';
  view.input.value = '';
  working(true);
  try {
    const result = await invoke('send', selected, prompt);
    if (result.error) {
      userMessage.remove();
      view.pending.entry.remove();
      view.status.textContent = result.error;
      if (view.sheet.open) view.input.value = prompt;
    } else {
      drafts.delete(draftKey(selected));
      renderHistory(result.value.messages);
      view.status.textContent = result.value.messages.at(-1).sourced ? 'Answer saved' : 'Answer saved · No source cited';
    }
  } catch {
    userMessage.remove();
    view.pending.entry.remove();
    view.status.textContent = 'Could not send the question. Try again.';
    if (view.sheet.open) view.input.value = prompt;
  } finally {
    view.pending = null;
    working(false);
    if (view.sheet.open) view.input.focus();
  }
}

function addCardActions() {
  for (const card of document.querySelectorAll('#external-work [data-task-card],#internal-work [data-task-card]')) {
    if (card.querySelector('.wb-card-codex-tools')) continue;
    const deals = new Set([...card.querySelectorAll('a[href]')]
      .map(link => link.href.match(DEAL)?.[1]).filter(Boolean));
    const footer = card.querySelector(':scope > .work-card-footer,:scope > .card-footer-actions');
    if (!footer) continue;
    const control = button('', 'quiet-button wb-ask-card');
    control.innerHTML=codexGlyph;control.title='Ask Codex';control.setAttribute('aria-label','Ask Codex');
    const selection = () => ({task:card.dataset.taskCard,deal:deals.size===1?[...deals][0]:null,scope:deals.size===1?'deal':'task'});
    control.setAttribute('aria-haspopup', 'dialog');
    control.addEventListener('click', event => {
      if (!event.isTrusted) return;
      void open(selection());
    });
    const refresh=button('','quiet-button wb-refresh-card');
    refresh.innerHTML=refreshGlyph;refresh.title='Refresh this card';refresh.setAttribute('aria-label','Refresh this card');
    const cluster=element('span',null,'wb-card-codex-tools');cluster.append(refresh,control);
    const context = footer.querySelector(':scope > .work-card-primary');
    footer.insertBefore(cluster, context || null);
    const feedback = element('div',null,'wb-card-refresh-status');
    feedback.setAttribute('role','status');
    feedback.hidden = true;
    footer.before(feedback);
    refresh.addEventListener('click',async event=>{
      if(!event.isTrusted || refresh.disabled)return;
      refresh.disabled = true;
      refresh.setAttribute('aria-label','Refreshing this card');
      card.dataset.cardRefreshing = 'true';
      feedback.hidden = false;
      feedback.textContent = 'Checking this card…';
      try {
        const result = await invoke('refresh', card.dataset.taskCard);
        if(result.error)throw new Error(result.error);
        const {form,message,sources} = result.value;
        if(form)card.dispatchEvent(new CustomEvent('workbench-introduction-refreshed',{
          bubbles:true,detail:JSON.stringify(form)
        }));
        feedback.textContent = message;
        if(sources?.length){
          const details = element('details',null,'wb-card-refresh-sources');
          details.append(element('summary','Checked sources'));
          for(const source of sources){
            const link = element('a',source.label);
            link.href = source.url;
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            details.append(link,element('p',source.excerpt));
          }
          feedback.append(details);
        }
      } catch(problem) {
        feedback.textContent = problem.message || 'This card could not be refreshed.';
      } finally {
        delete card.dataset.cardRefreshing;
        refresh.setAttribute('aria-label','Refresh this card');
        refresh.disabled = false;
      }
    });
    if (deals.size===1&&process.argv.includes('--workbench-luther-preview')) {
      const luther = button('Luther', 'quiet-button wb-luther-card');
      luther.title = 'Open the Luther call window with this deal’s context';
      luther.addEventListener('click', event => {if (event.isTrusted) void showLuther(selection());});
      cluster.prepend(luther);
    }
  }
}

window.addEventListener('DOMContentLoaded', () => {
  if (window !== window.top || !['/','/manager'].includes(location.pathname) ||
      !/^http:\/\/127\.0\.0\.1:(8771|8781)$/.test(location.origin)) return;
  const sections=['external-work','internal-work'].map(id=>document.getElementById(id)).filter(Boolean);
  mountSidebarControls();
  window.addEventListener('keydown', event => {
    if (location.pathname === '/' && process.argv.includes('--workbench-luther-preview') && event.isTrusted &&
        !event.repeat && event.shiftKey && (event.metaKey || event.ctrlKey) && event.code === 'KeyL') {
      event.preventDefault();
      void showLuther(null);
    }
  });
  const observer=new MutationObserver(addCardActions);
  for(const section of sections)observer.observe(section, {childList: true, subtree: true});
  addCardActions();
  ipcRenderer.on('workbench:chat:event', (_event, data) => {
    if (!view?.pending || (current?.deal||null) !== data.deal) return;
    if (data.type === 'delta') {
      view.pending.text.textContent = data.text;
      view.pending.entry.dataset.streaming = 'true';
      view.history.scrollTop = view.history.scrollHeight;
      view.status.textContent = (current.provider === 'claude' ? 'Claude' : 'Codex') + ' is answering…';
    } else if (data.type === 'status') view.status.textContent = data.text;
  });
}, {once: true});
