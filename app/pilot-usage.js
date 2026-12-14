/* Private installation only. The caller checks explicit opt-in before starting. */
(() => {
  'use strict';
  const MINUTE = 60000, IDLE = 30000;
  let running = null;

  function start(send) {
    if (running) return running;
    if (typeof send !== 'function') throw new TypeError('A local activity handler is required.');
    let timer = null, last = null, cursor = 0, elapsed = 0, touched = false;
    const visible = () => document.visibilityState === 'visible' && document.hasFocus();
    const inputs = ['pointerdown', 'keydown', 'wheel', 'touchstart'];
    const options = {capture: true, passive: true};

    function accrue(now) {
      if (last === null) return;
      elapsed += Math.max(0, Math.min(now, last + IDLE) - cursor);
      cursor = now;
      if (now >= last + IDLE) last = null;
    }
    function schedule() {
      if (timer === null) timer = window.setTimeout(() => flush(!visible()), MINUTE);
    }
    function interact(event) {
      if (!event.isTrusted || !visible()) return;
      const now = performance.now();
      accrue(now);
      cursor = last = now;
      touched = true;
      schedule();
    }
    async function flush(away) {
      if (running !== stop) return;
      window.clearTimeout(timer);
      timer = null;
      accrue(performance.now());
      if (away) last = null;
      if (last !== null) schedule();
      if (!touched && elapsed < 1000) return;
      const seconds = Math.min(60, Math.floor(elapsed / 1000));
      touched = false;
      elapsed = 0;
      try {
        if (await send(seconds) === false) stop();
      } catch {
        // Best effort only. Never replay missed time or interrupt an ordinary action.
      }
    }
    function leave() { flush(true); }
    function visibility() { if (!visible()) leave(); }
    function stop() {
      if (running !== stop) return;
      running = null;
      window.clearTimeout(timer);
      for (const name of inputs) document.removeEventListener(name, interact, options);
      document.removeEventListener('visibilitychange', visibility);
      window.removeEventListener('blur', leave);
      window.removeEventListener('pagehide', leave);
    }
    running = stop;
    for (const name of inputs) document.addEventListener(name, interact, options);
    document.addEventListener('visibilitychange', visibility);
    window.addEventListener('blur', leave);
    window.addEventListener('pagehide', leave);
    return stop;
  }

  function add(parent, tag, value, style) {
    const el = document.createElement(tag);
    if (value !== undefined) el.textContent = value;
    if (style) el.className = style;
    parent.appendChild(el);
    return el;
  }
  function table(parent, title, headings, rows) {
    const scroll = add(parent, 'div', undefined, 'pilot-usage-scroll');
    scroll.tabIndex = 0;
    const grid = add(scroll, 'table');
    add(grid, 'caption', title);
    const head = add(add(grid, 'thead'), 'tr');
    for (const text of headings) add(head, 'th', text).scope = 'col';
    const body = add(grid, 'tbody');
    for (const [date, ...values] of rows) {
      const row = add(body, 'tr');
      add(row, 'th', date).scope = 'row';
      for (const value of values) add(row, 'td', value);
    }
  }
  const number = (n, unit = '') => Number.isFinite(n) ? n + unit : '—';
  const delta = (n, unit = '%') => (n > 0 ? '+' : '') + number(n, unit);
  const score = lane => lane?.ended > 0 ?
    number(lane.verified) + '/' + number(lane.ended) + ' · ' + number(lane.completion_pct, '%') : '—';

  function render(div, usage) {
    div.replaceChildren();
    const panel = add(div, 'details', undefined, 'pilot-usage');
    add(panel, 'summary', 'My local usage trends');
    if (!usage?.weeks?.length) {
      add(panel, 'p', 'Local trends are unavailable.');
      return;
    }
    const {weeks, days, activity_enabled: enabled, trend, decline} = usage;
    const latest = weeks[weeks.length - 1];
    for (const warning of usage.warnings || []) add(panel, 'p', warning);
    if (enabled) {
      const activeDays = number(latest.active_days) + (latest.active_days === 1 ? ' active day' : ' active days');
      const sessions = number(latest.sessions) + (latest.sessions === 1 ? ' session' : ' sessions');
      add(panel, 'p', latest.active_days ?
        'This week so far · ' + activeDays + ' · ' + sessions + ' · ' + number(latest.minutes) + ' estimated min' :
        'No local activity measured this week yet.');
      if (decline?.reason) add(panel, 'p', decline.reason);
    }
    const changes = [];
    function compare(label, value, unit) {
      if (Number.isFinite(value)) changes.push(label + ' ' + delta(value, unit));
    }
    if (enabled) {
      compare('Sessions', trend.sessions_pct);
      compare('Minutes', trend.minutes_pct);
    }
    compare('Daily attempts', trend.daily_runs_pct);
    compare('Hourly attempts', trend.hourly_runs_pct);
    compare('Daily completion', trend.daily_completion_pp, ' pp');
    compare('Hourly completion', trend.hourly_completion_pp, ' pp');
    if (changes.length) {
      add(panel, 'p', 'Last two completed weeks · ' + changes.join(' · '));
    }
    const recent = weeks.slice().reverse();
    table(panel, 'Verified finishes / ended attempts',
      ['Week of', 'Daily', 'Hourly'],
      recent.map(w => [w.week, score(w.daily), score(w.hourly)]));
    if (enabled && days.length) {
      table(panel, 'Foreground activity on this device',
        ['Week of', 'Active days', 'Sessions', 'Minutes', 'Active / workdays', 'Away days'],
        recent.map(w => [w.week, number(w.active_days), number(w.sessions), number(w.minutes),
          w.active_workdays == null ? '—' : number(w.active_workdays) + '/' + number(w.workdays),
          number(w.ooo_days)]));
      table(panel, 'Measured days', ['Date', 'Sessions', 'Estimated minutes'],
        days.slice().reverse().map(d => [d.date, number(d.sessions), number(d.minutes)]));
      add(panel, 'p', 'Sessions start after 30 minutes away. Workbench has no login count. ' +
        'The workday comparison excludes confirmed absences and days off.');
    }
    add(panel, 'p', 'Local time · ' + usage.zone + '. A dash means unavailable. ' +
      'Completion changes use percentage points (pp).');
  }

  window.PilotUsage = {render, start};
})();
