'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const source = readFileSync(require.resolve('../app/pilot-usage.js'), 'utf8');

function events() {
  const listeners = new Map();
  return {
    addEventListener(name, callback) {
      if (!listeners.has(name)) listeners.set(name, new Set());
      listeners.get(name).add(callback);
    },
    removeEventListener(name, callback) { listeners.get(name).delete(callback); },
    fire(name, isTrusted = true) {
      for (const callback of listeners.get(name) || []) callback({isTrusted});
    },
    count() {return [...listeners.values()].reduce((n, group) => n + group.size, 0);}
  };
}
class Node {
  constructor(tag) {this.tag = tag; this.children = []; this.textContent = '';}
  replaceChildren() {this.children = [];}
  appendChild(el) {this.children.push(el);}
  set innerHTML(value) {throw new Error('Markup insertion forbidden');}
  text() {return this.textContent + ' ' + this.children.map(c => c.text()).join(' ');}
}
function fixture() {
  const document = {...events(), focused: true, visibilityState: 'visible',
    hasFocus() {return this.focused;}, createElement(tag) {return new Node(tag);}};
  const timers = new Map();
  let now = 0, id = 0;
  const window = {...events(),
    setTimeout(cb, wait) { timers.set(++id, {cb, at: now + wait}); return id; },
    clearTimeout(key) { timers.delete(key); }};
  vm.runInNewContext(source, {window, document, performance: {now: () => now}});
  function tick(seconds) {
    const until = now + seconds * 1000;
    for (const [key, {cb, at}] of timers) {
      if (at <= until) {
        timers.delete(key);
        now = at;
        cb();
      }
    }
    now = until;
  }
  return {window, document, timers, tick, ...window.PilotUsage};
}

test('inactive tabs, page loads, synthetic events and passive focus yield no activity', () => {
  const {window, document, timers, start, tick} = fixture();
  const calls = [];
  const stop = start(async n => calls.push(n));
  assert.equal(start(async () => assert.fail('duplicate callback')), stop);
  window.fire('focus');
  document.fire('pointerdown', false);
  document.focused = false;
  document.fire('keydown');
  document.focused = true;
  document.visibilityState = 'hidden';
  document.fire('wheel');
  tick(120);
  assert.deepEqual(calls, []);
  assert.equal(timers.size, 0);
  stop();
  stop();
  assert.equal(document.count() + window.count(), 0);
});

test('foreground time batches each minute and caps idle time after the last input', () => {
  const {window, document, timers, start, tick} = fixture();
  const calls = [];
  const stop = start(async n => calls.push(n));
  for (const name of ['pointerdown', 'wheel', 'keydown', 'touchstart']) {
    document.fire(name);
    tick(15);
  }
  assert.deepEqual(calls, [60]);
  tick(180);
  assert.deepEqual(calls, [60, 15]);
  assert.equal(timers.size, 0);
  document.fire('pointerdown');
  tick(4);
  document.visibilityState = 'hidden';
  document.fire('visibilitychange');
  window.fire('blur');
  window.fire('pagehide');
  tick(70);
  assert.deepEqual(calls, [60, 15, 4]);
  document.visibilityState = 'visible';
  document.fire('keydown');
  tick(1);
  window.fire('blur');
  assert.deepEqual(calls, [60, 15, 4, 1]);
  document.fire('keydown');
  stop();
  tick(120);
  assert.equal(calls.length, 4);
});

test('a rejected measurement stops listeners and late callbacks cannot cancel a new opt-in', async () => {
  const {window, document, timers, start, tick} = fixture();
  start(async () => false);
  document.fire('wheel');
  tick(60);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(timers.size + window.count() + document.count(), 0);
  let finish;
  const stop = start(() => new Promise(resolve => {finish = resolve;}));
  document.fire('keydown');
  tick(60);
  stop();
  const calls = [];
  start(async n => calls.push(n));
  finish(false);
  await new Promise(resolve => setImmediate(resolve));
  document.fire('pointerdown');
  window.fire('blur');
  assert.deepEqual(calls, [0]);
});

test('render uses text, keeps activity optional and shows only supplied local aggregates', () => {
  const {render} = fixture();
  const div = new Node('div');
  const week = {week:'2026-12-07', active_days:2, sessions:3, minutes:5.4,
    workdays:4, active_workdays:2, ooo_days:1, daily:{ended:2, verified:1, completion_pct:50},
    hourly:{ended:0,verified:0,completion_pct:null}};
  const usage = {activity_enabled:true, weeks:[week], days:[{date:'2026-12-08',sessions:2,minutes:3.7}],
    zone:'America/New_York', trend:{daily_completion_pp:10,sessions_pct:-20},
    warnings:['<b>example</b>'], private:'hidden', decline:{state:'steady',reason:'Steady'}};
  render(div, usage);
  assert.equal(div.children[0].tag, 'details');
  for (const text of ['<b>example</b>', '2026-12-08', '1/2 · 50%', '2/4', '3 sessions',
                      'Daily completion +10 pp', 'Sessions -20%', 'Steady']) {
    assert.ok(div.text().includes(text), text);
  }
  assert.doesNotMatch(div.text(), /hidden|undefined|null|NaN/);
  render(div, {...usage, activity_enabled:false});
  assert.match(div.text(), /1\/2 · 50%/);
  assert.doesNotMatch(div.text(), /Steady|sessions|2026-12-08/i);
  render(div, null);
  assert.match(div.text(), /unavailable/);
  assert.equal(div.children.length, 1);
});
