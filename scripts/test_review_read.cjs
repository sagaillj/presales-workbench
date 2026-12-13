'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const doc = fs.readFileSync(path.join(__dirname, '../docs/REVIEW-TIMEOUTS.md'), 'utf8');
const source = doc.match(/```js\n([\s\S]*?)\n```/)[1];
const start = Date.UTC(2026, 0, 1);

function harness({permit, receipt} = {}) {
  let now = start;
  const opens = [], finishes = [], waits = [], timers = new Set();
  const tools = {
    async exec_command({cmd}) {
      const command = cmd.replace(/^python3 app\/review_budget\.py /, '');
      let row;
      if (command.startsWith('open ')) {
        const ticket = 70 + opens.push(command);
        row = {admitted:true, ticket, timeout_ms:300000, deadline_epoch:now/1000 + 300,
               ...permit?.(ticket)};
      } else {
        assert.match(command, /^finish /);
        finishes.push(command);
        row = {state:command.match(/--state (\w+)/)[1], ...receipt?.(finishes.length)};
      }
      return {exit_code:0, output:JSON.stringify(row)};
    }
  };
  // Allow settled reads to cancel their timer before advancing the fake clock.
  function setTimeout(fn, ms) {
    const id = setImmediate(() => {
      timers.delete(id);
      waits.push(ms);
      now += ms;
      fn();
    });
    timers.add(id);
    return id;
  }
  function clearTimeout(id) {
    timers.delete(id);
    clearImmediate(id);
  }
  const bounded = vm.runInNewContext(source + '\nboundedRead', {
    tools, setTimeout, clearTimeout, Date:class extends Date {static now(){return now;}}
  });
  async function run(read, runID='run1') {
    const result = await bounded(runID, 'slack', 'connector', 'page', read);
    assert.equal(timers.size, 0);
    return JSON.parse(JSON.stringify(result));
  }
  return {opens, finishes, waits, run};
}

test('retries a failed read using the exact parent ticket and a fresh receipt', async () => {
  const h = harness();
  let count = 0;
  const value = {ok:true, text:'private content'};
  const result = await h.run(() => {
    count++;
    if (count===1) throw Object.assign(Error('private error'), {code:'ECONNRESET'});
    if (count===2) return {status:503};
    return value;
  });
  assert.deepEqual(result, {state:'completed', value});
  const stem = 'open --lane slack --route connector --kind page';
  assert.deepEqual(h.opens, [stem+' --run run1',stem+' --retry-of 71 --run run1',stem+' --retry-of 72 --run run1']);
  assert.deepEqual(h.finishes, [
    'finish --ticket 71 --state failed --reason transient --retry-after 0 --run run1',
    'finish --ticket 72 --state failed --reason transient --retry-after 0 --run run1',
    'finish --ticket 73 --state completed --run run1'
  ]);
  assert.equal(h.waits.length, 2);
  assert.ok(h.waits[0]>=500 && h.waits[0]<=1000 && h.waits[1]>=1000 && h.waits[1]<=2000);
});

test('sign-in, permission and unknown errors stop immediately', async () => {
  for (const [read, reason] of [
    [()=>{throw {status:401}},'sign_in'],
    [()=>({statusCode:401}),'sign_in'],
    [()=>({isError:true,structuredContent:{error:'token_revoked'}}),'sign_in'],
    [()=>({structuredContent:{status:403}}),'permission'],
    [()=>({ok:false,error:'invalid_auth'}),'sign_in'],
    [()=>({status:403}),'permission'],
    [()=>({error:{code:'missing_scope'}}),'permission'],
    [()=>({ok:false}),'unverified'],
    [()=>({isError:true}),'unverified']
  ]) {
    const h = harness();
    assert.deepEqual(await h.run(read), {state:'blocked',reason});
    assert.equal(h.opens.length, 1);
    assert.equal(h.finishes.length, 1);
    assert.match(h.finishes[0], new RegExp('--state blocked --reason '+reason));
    assert.deepEqual(h.waits, []);
  }
});

test('short provider delay is honored and long delays are deferred without another call', async () => {
  const h = harness();
  let calls = 0;
  await h.run(()=>++calls===1 ? {status:429,retry_after:4.5} : {ok:true});
  assert.deepEqual(h.waits, [5000]);
  assert.match(h.finishes[0], /--reason throttled --retry-after 5 /);
  for (const [status, headers, seconds] of [
    [429,{'retry-after':'90'},90],
    [429,{'Retry-After':'99000'},86400],
    [429,{get:()=>new Date(start+120000).toUTCString()},120],
    [503,{'Retry-After':'120'},120]
  ]) {
    const slow = harness();
    assert.deepEqual(await slow.run(()=>({status, headers})),
      {state:'failed',reason:'throttled',deferred_seconds:seconds});
    assert.equal(slow.opens.length, 1);
    assert.deepEqual(slow.waits, []);
    assert.match(slow.finishes[0], new RegExp('--retry-after '+seconds+' '));
  }
});

test('stuck reads obey the earlier permit bound and stop after two retries', async () => {
  const h = harness({permit:ticket=>ticket===71 ? {deadline_epoch:start/1000+5} : {timeout_ms:9000}});
  let calls = 0;
  const result = await h.run(()=>{calls++; return new Promise(()=>{});});
  assert.equal(calls, 3);
  assert.deepEqual(result, {state:'timed_out',reason:'timeout'});
  assert.deepEqual(h.waits.filter((_,i)=>i%2===0), [5000,9000,9000]);
  assert.equal(h.finishes.length, 3);
  for (const line of h.finishes) assert.match(line,/--state timed_out --reason timeout/);
});

test('expired and denied permits never reach the provider', async () => {
  const h = harness({permit:ticket=>ticket===71 ? {deadline_epoch:start/1000} :
    {admitted:false,reason:'deadline_or_terminal'}});
  let calls = 0;
  assert.deepEqual(await h.run(()=>{calls++}), {state:'blocked',reason:'deadline_or_terminal'});
  assert.equal(calls,0);
  assert.equal(h.finishes.length,1);
  assert.match(h.finishes[0],/--state timed_out/);
  assert.match(h.opens[1],/--retry-of 71 /);
});

test('a late result cannot override a closed or timed-out ticket', async () => {
  const closed = harness({receipt:()=>({state:'partial'})});
  assert.deepEqual(await closed.run(()=>({ok:true})), {state:'blocked',reason:'unverified'});
  const late = harness({receipt:()=>({state:'timed_out'})});
  assert.deepEqual(await late.run(()=>({status:401})), {state:'blocked',reason:'sign_in'});
  assert.deepEqual(await late.run(()=>({ok:true})), {state:'timed_out',reason:'timeout'});
  assert.equal(late.opens.length,4);
});

test('accepts a full-length saved run ID and rejects malformed IDs before invoking the CLI', async () => {
  const h = harness();
  await assert.rejects(h.run(()=>true,'bad id'),/Invalid review trace/);
  await assert.rejects(h.run(()=>true,'a'.repeat(141)),/Invalid review trace/);
  assert.equal(h.opens.length, 0);
  assert.deepEqual(await h.run(()=>true,'a'.repeat(140)), {state:'completed',value:true});
});
