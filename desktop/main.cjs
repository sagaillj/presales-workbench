'use strict';

const {app, BrowserWindow, dialog, ipcMain, nativeTheme, Notification, protocol, shell} = require('electron');
const {existsSync, mkdirSync} = require('node:fs');
const fs = require('node:fs/promises');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {createHmac, randomBytes} = require('node:crypto');
const {DealChat} = require('./chat.cjs');

const root = path.resolve(__dirname, '../../..');
const packagedStarter = existsSync(path.join(__dirname, '../workbench.py'));
const starter = packagedStarter || process.argv.includes('--starter');
const demo = process.argv.includes('--demo');
const preview = !starter && !demo && process.argv.includes('--luther');
const workspace = starter ? path.resolve(process.env.WORKBENCH_DESKTOP_STARTER_ROOT ||
  (packagedStarter ? path.join(__dirname, '..') : path.join(root, 'distribution/workbench-starter'))) : root;
const mode = demo ? 'demo' : 'personal';
const origin = 'http://127.0.0.1:' + (starter ? '8781' : '8771');
const homeURL = origin + (starter ? '/?mode=' + mode : '/');
const data = starter ? path.join(workspace, 'workspace') : path.join(root, 'data/deal-workbench');
const desktop = process.env.WORKBENCH_DESKTOP_DATA || path.join(data, 'desktop-app');
const profile = path.join(desktop, 'electron');
// Chromium's instance lock uses userData, independent of the workspace and its saved UI state.
const instance = process.env.WORKBENCH_DESKTOP_TEST_INSTANCE_DIR || path.join(app.getPath('appData'), 'Workbench Desktop');
app.setName('Workbench');
mkdirSync(instance, {recursive: true, mode: 0o700});
app.setPath('userData', instance);

let window;
let windowOpening;
let chat;
let luther;
let reminderTimer;
function localPage(url) {
  try { return new URL(url).origin === origin; } catch { return false; }
}
function verifySender(event, managerAllowed) {
  const address = event.senderFrame?.url;
  if (event.sender !== window?.webContents || event.senderFrame !== event.sender.mainFrame ||
      !localPage(address)) throw new Error('Open Workbench to use this action.');
  const url = new URL(address);
  if (url.pathname !== '/' && !(managerAllowed && url.pathname === '/manager')) {
    throw new Error('This action is available from your personal Workbench.');
  }
  return url;
}
function guarded(action, {manager = false} = {}) {
  return async (event, ...args) => {
    try {return {value: await action(verifySender(event, manager), ...args)};}
    catch (error) {return {error: error instanceof Error ? error.message : 'Workbench chat is unavailable.'};}
  };
}
function chatSelection(url, selection) {
  const provider = selection?.provider === 'claude' ? 'claude' : 'codex';
  if (url.pathname === '/') {
    const {task, deal, scope} = selection || {};
    return {task, deal, scope, provider};
  }
  if (url.searchParams.has('sample')) throw new Error('Ask Codex is available for verified manager workspaces.');
  const manager = url.searchParams.get('manager') || '';
  const person = url.searchParams.get('person') || '';
  if (url.searchParams.getAll('manager').length > 1 || url.searchParams.getAll('person').length > 1 ||
      (manager && !/^[a-z0-9-]{1,60}$/.test(manager)) || (person && !/^[\w@.+-]{1,150}$/.test(person))) {
    throw new Error('The selected manager workspace is unavailable.');
  }
  return {scope:'workspace', managerView:true, manager, person, provider};
}
function openLink(url) {
  try {
    const link = new URL(url);
    if (['https:', 'http:', 'mailto:', 'slack:'].includes(link.protocol)) void shell.openExternal(url).catch(() => {});
  } catch {}
}
function configureContents(contents) {
  contents.session.setPermissionRequestHandler((sender, permission, done, details) =>
    done(localPage(sender.getURL()) && details.isMainFrame &&
      permission === 'clipboard-sanitized-write'));
  contents.on('will-navigate', (event, url) => {
    if (localPage(url)) return;
    event.preventDefault();
    openLink(url);
  });
  contents.on('will-redirect', (event, url) => {if (!localPage(url)) event.preventDefault();});
  contents.setWindowOpenHandler(({url}) => {
    if (localPage(url)) {
      return {action: 'allow', overrideBrowserWindowOptions: {
        webPreferences: {preload: undefined, sandbox: true, contextIsolation: true, nodeIntegration: false},
      }};
    }
    openLink(url);
    return {action: 'deny'};
  });
  contents.on('did-create-window', child => configureContents(child.webContents));
}
async function ready() {
  try {
    const challenge = randomBytes(16).toString('hex');
    const response = await fetch(origin + '/api/edition', {
      headers: packagedStarter ? {'X-Workbench-Probe': challenge} : {},
      redirect: 'error', signal: AbortSignal.timeout(1500),
    });
    if (!response.ok) return false;
    const edition = await response.json();
    if (packagedStarter) {
      const key = JSON.parse(await fs.readFile(path.join(data, '.app-instance.json'), 'utf8'));
      if (typeof key !== 'string' || !/^[0-9a-f]{64}$/.test(key)) return false;
      const message = [challenge, new URL(origin).port, mode, await fs.realpath(workspace)].join(':');
      if (createHmac('sha256', key).update(message).digest('hex') !== edition.launch_proof) return false;
    }
    return typeof edition.verified === 'boolean' && Object.hasOwn(edition, 'edition');
  } catch { return false; }
}
async function localServer() {
  if (await ready()) return;
  const args = starter ? ['workbench.py', 'serve', '--mode', mode] : ['tools/deal-workbench/server.py'];
  const log = await fs.open(path.join(desktop, 'startup.log'), 'a', 0o600);
  try {
    const server = spawn('python3', args, {cwd: workspace, detached: true,
      stdio: ['ignore', log.fd, log.fd], env: {...process.env, DEAL_WORKBENCH_PORT: '8771'}});
    server.on('error', () => {});
    server.unref();
  } finally {await log.close();}
  for (let attempt = 0; attempt < 24; attempt++) {
    await new Promise(resolve => setTimeout(resolve, 250));
    if (await ready()) return;
  }
  throw new Error('Workbench could not start. Check the local Workbench server and try again.');
}
async function identity() {
  const file = path.join(data, starter ? 'profile.json' : 'edition.json');
  const stored = await fs.readFile(file, 'utf8').then(JSON.parse).catch(error => {
    if (error.code === 'ENOENT') return {};
    throw error;
  });
  const account = starter ? stored.identity : stored;
  return account?.verified === true && typeof account.email === 'string' ? account.email.trim().toLowerCase() : null;
}
async function createWindow() {
  window = new BrowserWindow({width: 1370, height: 950, minWidth: 390, minHeight: 480, show: false,
    webPreferences: {preload: path.join(__dirname, 'preload.cjs'), sandbox: true,
      contextIsolation: true, nodeIntegration: false, spellcheck: false,
      additionalArguments: preview ? ['--workbench-luther-preview'] : []}});
  const contents = window.webContents;
  configureContents(contents);
  contents.on('dom-ready', () => {
    void fs.readFile(path.join(__dirname, 'ask.css'), 'utf8')
      .then(css => contents.insertCSS(css)).catch(() => {});
  });
  window.on('closed', () => {window = null;});
  await window.loadURL(homeURL);
  window.show();
  console.log('Workbench Desktop opened the local app.');
}

async function focusWindow() {
  if (!windowOpening && !window) windowOpening = createWindow().finally(() => {windowOpening = null;});
  await windowOpening;
  if (window?.isMinimized()) window.restore();
  window?.focus();
}

async function openStandaloneLuther() {
  if (!luther || demo || !await identity()) {
    throw new Error('Use Luther from your verified personal Workbench.');
  }
  await luther.show(null, nativeTheme.shouldUseDarkColors ? 'dark' : 'light');
}

if (!app.requestSingleInstanceLock()) app.quit();
else {
  mkdirSync(profile, {recursive: true, mode: 0o700});
  app.setPath('sessionData', profile);
  if (preview) protocol.registerSchemesAsPrivileged([{scheme: 'workbench-luther',
    privileges: {standard: true, secure: true, supportFetchAPI: true, corsEnabled: true}}]);
  app.on('second-instance', (_event, argv) => {
    if (luther && argv.includes('--luther')) {
      void openStandaloneLuther().catch(error => dialog.showErrorBox('Luther', error.message));
      return;
    }
    if (chat) void focusWindow().catch(error => dialog.showErrorBox('Workbench', error.message));
    // Initial startup already opens and focuses the primary window.
  });
  app.whenReady().then(async () => {
    await fs.mkdir(desktop, {recursive: true, mode: 0o700});
    const chats = path.join(desktop, 'chats');
    await fs.mkdir(chats, {recursive: true, mode: 0o700});
    await localServer();
    const stateURL = origin + '/api/state' + (starter ? '?mode=' + mode : '');
    chat = new DealChat({stateURL, directory: chats, identity,
      emit(event) {if (window && !window.isDestroyed()) window.webContents.send('workbench:chat:event', event);}});
    if (preview && await identity()) {
      const {LutherWindow} = require('./luther/window.cjs');
      const {MeetingReminders} = require('./luther/reminders.cjs');
      const recorder = path.join(desktop, 'luther-preview');
      luther = new LutherWindow(path.join(recorder, 'luther'));
      await luther.install();
      const reminders = new MeetingReminders(path.join(recorder, 'luther-reminders.json'), {
        available: () => Notification.isSupported(),
        idle: () => !luther.store.active && !luther.permit,
        async calendar() {
          const response = await fetch(stateURL, {redirect: 'error', signal: AbortSignal.timeout(4000)});
          return response.ok ? (await response.json()).snapshot : null;
        },
        show() {
          const reminder = new Notification({title: 'Workbench', body: 'Meeting starting? Open the recorder when you’re ready.'});
          reminder.on('click', () => {
            if (!reminders.enabled || luther.store.active || luther.permit) return;
            void openStandaloneLuther().catch(error => dialog.showErrorBox('Luther', error.message));
          });
          reminder.show();
        },
      });
      try {
        await reminders.load();
        luther.reminders = reminders;
        const check = () => {void reminders.poll().catch(() => {});};
        reminderTimer = setInterval(check, 60_000);
        check();
      } catch {
        console.warn('Local meeting reminder settings could not be loaded.');
      }
    }
    ipcMain.handle('workbench:chat:open', guarded((url, selection) => chat.open(chatSelection(url, selection)), {manager:true}));
    ipcMain.handle('workbench:chat:send', guarded((url, selection, input) => chat.send(chatSelection(url, selection), input), {manager:true}));
    ipcMain.handle('workbench:chat:stop', guarded(() => chat.stop(), {manager:true}));
    ipcMain.handle('workbench:chat:refresh', guarded((_url, task) => chat.refreshCard(task)));
    if (luther) ipcMain.handle('workbench:luther:show', guarded(async (_url, selection, theme) => {
      if (!await identity()) throw new Error('Use Luther from your verified personal Workbench.');
      const context = selection ? (await chat.context(selection)).packet : null;
      await luther.show(context, theme === 'dark' ? 'dark' : 'light');
    }));
    await focusWindow();
    if (luther) {
      await openStandaloneLuther().catch(error => dialog.showErrorBox('Luther', error.message));
    }
  }).catch(error => {dialog.showErrorBox('Workbench', error.message);app.exit(1);});
  app.on('activate', () => {
    if (chat) void focusWindow().catch(error => dialog.showErrorBox('Workbench', error.message));
  });
  app.on('window-all-closed', () => app.quit());
  app.on('will-quit', () => {
    clearInterval(reminderTimer);
    chat?.active?.client?.close();
    luther?.store.close();
  });
}
