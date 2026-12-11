'use strict';

const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const {execFile, spawn} = require('node:child_process');
const {promisify} = require('node:util');
const {createInterface} = require('node:readline');

const exec = promisify(execFile);
async function binary() {
  const folder = path.join(os.homedir(), 'Library/Application Support/Claude/claude-code');
  const releases = await fs.readdir(folder).catch(() => []);
  releases.sort((a, b) => b.localeCompare(a, 'en', {numeric: true}));
  for (const release of releases.filter(name => /^\d+\.\d+\.\d+$/.test(name))) {
    for (const build of await fs.readdir(path.join(folder, release)).catch(() => [])) {
      const candidate = path.join(folder, release, build, 'claude.app/Contents/MacOS/claude');
      if (await fs.access(candidate, fs.constants.X_OK).then(() => true, () => false)) return candidate;
    }
  }
  return 'claude';
}

async function verifyClaude(email) {
  const cli = await binary();
  try {
    const {stdout} = await exec(cli, ['auth', 'status', '--json'], {timeout: 4000});
    const account = JSON.parse(stdout);
    if (account.loggedIn === true && account.email?.toLowerCase() === email &&
        account.apiProvider === 'firstParty' && account.orgId) return {cli, available: true};
    if (account.loggedIn === true) return {available: false, reason: 'Claude Code needs the matching managed work account.'};
  } catch (error) {
    if (error.code === 'ENOENT') return {available: false, reason: 'Claude Code was not found.'};
  }
  return {available: false, reason: 'Claude Code needs a separate work sign-in.'};
}

function readClaudeEvent(row) {
  if (row.type === 'stream_event' && row.event?.type === 'content_block_delta' &&
      row.event.delta?.type === 'text_delta') return {delta: row.event.delta.text};
  if (row.type === 'result') return {done: true, failed: row.is_error || row.subtype !== 'success', text: row.result};
  return {};
}

function startClaude(cli, {cwd, session, resume, prompt, instructions, onDelta}) {
  const child = spawn(cli, ['--print', '--output-format', 'stream-json', '--verbose', '--include-partial-messages',
    '--restricted', '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}', '--tools', '',
    '--no-chrome', '--disable-slash-commands', '--system-prompt', instructions,
    resume ? '--resume' : '--session-id', session],
  {cwd, stdio: ['pipe', 'pipe', 'ignore']});
  const result = new Promise((resolve, reject) => {
    let terminal;
    createInterface({input: child.stdout}).on('line', line => {
      let row;
      try { row = JSON.parse(line); } catch { return; }
      const event = readClaudeEvent(row);
      if (event.delta) onDelta(event.delta);
      if (event.done) terminal = event;
    });
    child.once('close', code => {
      if (code === 0 && terminal?.done && !terminal.failed && typeof terminal.text === 'string') resolve(terminal.text);
      else reject(new Error('Claude Code did not finish. Verify the work sign-in or switch to Codex.'));
    });
    child.on('error', reject);
    child.stdin.on('error', reject);
    child.stdin.end(prompt);
  });
  return {result, close() {child.kill('SIGTERM');}};
}

module.exports = {verifyClaude, startClaude, readClaudeEvent};
