'use strict';

const fs = require('node:fs/promises');
const path = require('node:path');
const {createHash, randomUUID} = require('node:crypto');
const {getDealEvidence, cardRefreshEvidence, assignSourceIds, promptFor, referencedSources} = require('./evidence.cjs');
const {refreshSources} = require('./refresh.cjs');
const {startCodex, instructions} = require('./codex.cjs');
const {startClaude, verifyClaude} = require('./claude.cjs');

class DealChat {
  constructor({stateURL, directory, identity, emit}) {
    Object.assign(this, {stateURL, directory, identity, emit});
    this.active = null;
  }

  async context(selection) {
    const refresh=selection?.refresh===true;
    const taskScope=refresh||selection?.scope==='task';
    if (!selection || typeof selection.task !== 'string' || !selection.task || selection.task.length > 240 ||
        (!taskScope&&(typeof selection.deal !== 'string' || !/^\d{1,22}$/.test(selection.deal)))) throw new Error('Select one Workbench card.');
    const response = await fetch(this.stateURL, {signal: AbortSignal.timeout(8000), redirect: 'error'});
    if (!response.ok) throw new Error('Workbench deal evidence is unavailable.');
    const state = await response.json();
    const email = await this.identity();
    if (!email) throw new Error('Finish verifying your Workbench account before asking Codex.');
    const evidence = taskScope?cardRefreshEvidence(state,selection.task):null;
    const packet = evidence?evidence.context:getDealEvidence(state, selection.task, selection.deal);
    const key = createHash('sha256').update(email + ':' + (taskScope?(refresh?'refresh:':'task:')+selection.task:selection.deal) +
      (selection.provider === 'claude' ? ':claude' : '')).digest('hex');
    const file = path.join(this.directory, key + '.json');
    const saved = await fs.readFile(file, 'utf8').then(JSON.parse).catch(error => {
      if (error.code !== 'ENOENT') throw new Error('The local chat could not be read.');
      return {thread: null, messages: []};
    });
    return {packet, card:refresh?evidence:null, email, file, saved};
  }

  async open(selection) {
    const {packet, saved, email} = await this.context(selection);
    const {available, reason} = selection.refresh?{available:false,reason:'Context refresh uses Codex'}:await verifyClaude(email);
    return {deal: packet.deal, title: packet.title, messages: saved.messages, claude: {available, reason}};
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
      let {packet, card, email, file, saved} = await this.context(selection);
      if(card){
        this.emit({deal:null,type:'status',text:'Checking only this card’s linked sources…'});
        packet=await refreshSources(card,email,this.directory);
      }
      if (work.stopped) throw new Error('Question stopped.');
      assignSourceIds(packet, saved);
      if (!card && selection.provider === 'claude') {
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
      phase = card?'Codex is reviewing this card’s evidence…':'Codex is reading the saved deal evidence…';
      this.emit({deal: packet.deal, type: 'status', text: phase});
      const started = work.client.call('turn/start', {threadId: work.thread, effort: card?'low':'high',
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
