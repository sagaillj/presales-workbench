'use strict';

const fs = require('node:fs/promises');
const path = require('node:path');
const {createHash, randomUUID} = require('node:crypto');
const {getDealEvidence, cardRefreshEvidence, workspaceEvidence, assignSourceIds, promptFor, referencedSources} = require('./evidence.cjs');
const {refreshSources, refreshIntroduction} = require('./refresh.cjs');
const {startCodex, instructions} = require('./codex.cjs');
const {startClaude, verifyClaude} = require('./claude.cjs');

class DealChat {
  constructor({stateURL, directory, identity, emit}) {
    Object.assign(this, {stateURL, directory, identity, emit});
    this.active = null;
  }

  async context(selection) {
    const workspace = selection?.scope === 'workspace';
    const taskScope = selection?.scope === 'task';
    if (!workspace && (typeof selection?.task !== 'string' || !selection.task || selection.task.length > 240 ||
        (!taskScope && (typeof selection.deal !== 'string' || !/^\d{1,22}$/.test(selection.deal))))) {
      throw new Error('Select one Workbench card.');
    }
    const email = await this.identity();
    if (!email) throw new Error('Finish verifying your Workbench account before asking Codex.');
    let url = new URL(this.stateURL);
    let kind = 'personal';
    let scopeKey = workspace ? 'workspace' : taskScope ? 'task:' + selection.task : selection.deal;
    if (workspace && selection.managerView) {
      kind = selection.person ? 'contributor' : 'manager';
      url = new URL(kind === 'contributor' ? '/api/leadership/contributor' : '/api/leadership', url);
      if (selection.manager) url.searchParams.set('manager', selection.manager);
      if (selection.person) url.searchParams.set('person', selection.person);
      scopeKey = JSON.stringify([kind, selection.manager || 'default', selection.person]);
    }
    const response = await fetch(url, {signal: AbortSignal.timeout(8000), redirect: 'error'});
    if (!response.ok) throw new Error('Workbench evidence is unavailable for this view.');
    const state = await response.json();
    const packet = workspace ? workspaceEvidence(state, kind) :
      taskScope ? cardRefreshEvidence(state, selection.task).context : getDealEvidence(state, selection.task, selection.deal);
    const key = createHash('sha256').update(email + ':' + scopeKey +
      (selection.provider === 'claude' ? ':claude' : '')).digest('hex');
    const file = path.join(this.directory, key + '.json');
    const saved = await fs.readFile(file, 'utf8').then(JSON.parse).catch(error => {
      if (error.code !== 'ENOENT') throw new Error('The local chat could not be read.');
      return {thread: null, messages: []};
    });
    return {packet, email, file, saved};
  }

  async open(selection) {
    const {packet, saved, email} = await this.context(selection);
    const {available, reason} = await verifyClaude(email);
    return {deal: packet.deal, title: packet.title, messages: saved.messages, claude: {available, reason}};
  }

  async refreshCard(task) {
    if (typeof task !== 'string' || !task || task.length > 240) throw new Error('Select one Workbench card.');
    const email = await this.identity();
    if (!email) throw new Error('Verify your Workbench account to refresh linked sources.');
    const url = new URL(this.stateURL);
    const response = await fetch(url, {signal: AbortSignal.timeout(8000), redirect:'error'});
    if (!response.ok) throw new Error('The saved card is unavailable.');
    const card = cardRefreshEvidence(await response.json(), task);
    if (!card.introductionRevision) {
      const result = await refreshSources(card, email, this.directory);
      return {message:result.coverage.join(' · '), sources:result.sources.filter(source => source.label?.startsWith('Live '))};
    }
    const availability = await refreshIntroduction(card, email, this.directory);
    const writeURL = new URL('/api/intro-refresh', url);
    writeURL.search = url.search;
    const updated = await fetch(writeURL, {
      method:'POST', redirect:'error', signal:AbortSignal.timeout(8000),
      headers:{'Content-Type':'application/json', Origin:url.origin},
      body:JSON.stringify({task_id:task, revision:card.introductionRevision, availability})
    });
    const result = await updated.json();
    if (!updated.ok) throw new Error(result.error || 'Calendar options could not be saved.');
    return {form:result.form, message:result.form.blocker || 'Both calendars checked. Meeting times are up to date.'};
  }

  async save(file, saved) {
    const pending = file + '.' + randomUUID() + '.tmp';
    await fs.writeFile(pending, JSON.stringify(saved), {mode: 0o600, flag: 'wx'});
    try { await fs.rename(pending, file); } finally { await fs.rm(pending, {force: true}); }
  }

  async saveAnswer(file, saved, packet, question, answer, provider = 'codex') {
    const sources = referencedSources(answer, packet);
    saved.messages.push({role: 'user', text: question},
      {role: 'assistant', text: answer, sources, sourced: sources.length > 0, provider});
    await this.save(file, saved);
    return {deal: packet.deal, title: packet.title, messages: saved.messages};
  }

  async send(selection, input) {
    if (this.active) throw new Error('One question is still running. Wait for it or stop it first.');
    const question = typeof input === 'string' && input.trim();
    if (!question || question.length > 1200) throw new Error('Enter a question of up to 1,200 characters.');
    const work = {stopped: false, client: null, thread: null, turn: null};
    this.active = work;
    let timer, resolveTurn, rejectTurn;
    let text = '';
    let finalText = '';
    let phase = 'Connecting to Codex…';
    try {
      const {packet, email, file, saved} = await this.context(selection);
      if (work.stopped) throw new Error('Question stopped.');
      assignSourceIds(packet, saved);
      if (selection.provider === 'claude') {
        const auth = await verifyClaude(email);
        if (!auth.available) throw new Error(auth.reason);
        if (work.stopped) throw new Error('Question stopped.');
        const session = saved.thread || randomUUID();
        if (saved.thread) await this.save(file, saved);
        work.client = startClaude(auth.cli, {cwd: this.directory, session, resume: Boolean(saved.thread),
          prompt: promptFor(question, packet), instructions, onDelta: delta => {
            text += delta;
            this.emit({deal: packet.deal, type: 'delta', text});
          }});
        const deadline = new Promise((_, reject) => {
          timer = setTimeout(() => reject(new Error('Claude Code took too long. Try a narrower question.')), 120000);
        });
        const answer = (await Promise.race([work.client.result, deadline])).trim();
        if (work.stopped || !answer) throw new Error('Claude Code did not finish the answer.');
        saved.thread = session;
        return await this.saveAnswer(file, saved, packet, question, answer, 'claude');
      }
      const terminal = new Promise((resolve, reject) => {resolveTurn = resolve; rejectTurn = reject;});
      terminal.catch(() => {});
      work.client = startCodex(this.directory, event => {
        const params = event.params || {};
        if (event.method === 'workbench/disconnected') {
          rejectTurn(new Error(work.stopped ? 'Question stopped.' : 'Codex disconnected. Try the question again.'));
          return;
        }
        if (event.method === 'workbench/approval') {
          work.client.close();
          rejectTurn(new Error('Codex stopped at a tool approval. This chat only reads saved deal evidence.'));
          return;
        }
        if (!work.thread || params.threadId !== work.thread) return;
        if (event.method === 'item/agentMessage/delta') {
          text += params.delta;
          this.emit({deal: packet.deal, type: 'delta', text});
        } else if (event.method === 'item/completed' && params.item?.type === 'agentMessage') {
          finalText = params.item.text || finalText;
        } else if (event.method === 'turn/completed') {
          resolveTurn(params.turn);
        }
      });
      work.thread = await work.client.prepare(email, saved.thread);
      if (work.stopped) throw new Error('Question stopped.');
      saved.thread = work.thread;
      await this.save(file, saved);
      phase = 'Codex is reading the saved Workbench evidence…';
      this.emit({deal: packet.deal, type: 'status', text: phase});
      const started = work.client.call('turn/start', {threadId: work.thread, effort:'high',
        input: [{type: 'text', text: promptFor(question, packet), text_elements: []}]});
      work.turn = (await started).turn.id;
      timer = setTimeout(() => rejectTurn(new Error('Codex took too long. Try a narrower question.')), 120000);
      const result = await terminal;
      if (work.stopped || result.status === 'interrupted') throw new Error('Question stopped.');
      if (result.status !== 'completed' || !(finalText || text).trim()) {
        throw new Error('Codex did not finish this answer. Try again.');
      }
      const answer = (finalText || text).trim();
      return await this.saveAnswer(file, saved, packet, question, answer);
    } catch (error) {
      if (work.stopped) throw new Error('Question stopped.');
      throw error;
    } finally {
      clearTimeout(timer);
      work.client?.close();
      this.active = null;
    }
  }

  async stop() {
    const work = this.active;
    if (!work) return;
    work.stopped = true;
    if (work.turn) await work.client.call('turn/interrupt', {threadId: work.thread, turnId: work.turn}).catch(() => {});
    work.client?.close();
  }
}
module.exports = {DealChat};
