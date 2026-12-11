'use strict';

const {ipcRenderer} = require('electron');
const DEAL = /^https:\/\/app\.hubspot\.com\/contacts\/53\/record\/0-3\/(\d{1,22})\/?$/;
let current;
let view;
const drafts = new Map();
const draftKey = selection => selection ? (selection.refresh?'refresh:'+selection.task:selection.deal||selection.task) + ':' + (selection.provider || 'codex') : '';
const codexGlyph='<svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true"><path fill="#6e63ee" d="M12 2.5c3.2 0 5.5 1.7 6.4 4.1 2.1.6 3.6 2.5 3.6 4.8 0 2.2-1.2 4-3.2 4.8-.6 2.9-3.1 5.2-6.7 5.2-3.4 0-5.9-1.8-6.8-4.5A5.4 5.4 0 0 1 2 12c0-2.5 1.4-4.6 3.8-5.3 1-2.6 3.1-4.2 6.2-4.2Z"/><path d="m7.2 9.8 2.8 2.5-2.8 2.5m5.3 0h3.9" fill="none" stroke="#fff" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"/></svg>';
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
    // Workbench pauses refreshes for edited textareas in its document.
    // The chat already retains its own draft, so leave no hidden edit behind.
    input.value = '';
    delete document.body.dataset.workbenchAskOpen;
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
  if(!view.sheet.open)view.sheet.show();
  document.body.dataset.workbenchAskOpen='true';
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
  view.title.textContent = selection.refresh?'Refresh card context':'Ask '+label;
  view.send.textContent='Ask '+label;
  view.input.setAttribute('aria-label', 'Question for ' + label);
  view.deal.textContent = 'Saved deal evidence';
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
    view.status.textContent = selection.refresh?'Checks linked sources for this card':'Uses saved Workbench evidence';
    working(false);
    if (view.sheet.open) view.input.focus();
    return true;
  } catch {if (current === selection) view.status.textContent = 'Could not open this chat. Reopen the card to retry.';}
}
async function submit(event) {
  event.preventDefault();
  const prompt = view.input.value.trim();
  if (!prompt || view.send.disabled || !current) return;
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
    refresh.addEventListener('click',async event=>{
      if(!event.isTrusted)return;
      if(await open({...selection(),deal:null,refresh:true})){
        view.input.value='Refresh only this card. State what changed, what still needs my attention, and whether a saved meeting time is still free if you could verify it. Report any source you could not verify. Cite every verified change. Keep it brief.';
        view.input.form.requestSubmit();
      }
    });
    const cluster=element('span',null,'wb-card-codex-tools');cluster.append(refresh,control);
    const context = footer.querySelector(':scope > .work-card-primary');
    footer.insertBefore(cluster, context || null);
    if (deals.size===1&&process.argv.includes('--workbench-luther-preview')) {
      const luther = button('Luther', 'quiet-button wb-luther-card');
      luther.title = 'Open the Luther call window with this deal’s context';
      luther.addEventListener('click', event => {if (event.isTrusted) void showLuther(selection());});
      cluster.prepend(luther);
    }
  }
}

window.addEventListener('DOMContentLoaded', () => {
  if (window !== window.top || location.pathname !== '/' ||
      !/^http:\/\/127\.0\.0\.1:(8771|8781)$/.test(location.origin)) return;
  const sections=['external-work','internal-work'].map(id=>document.getElementById(id)).filter(Boolean);
  if (!sections.length) return;
  window.addEventListener('keydown', event => {
    if (process.argv.includes('--workbench-luther-preview') && event.isTrusted &&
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
