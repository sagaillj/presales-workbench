/** Optional handler for a separate, private audit Form. No deployment secrets in this project.
 * See docs/SIGNAL-REVIEW-COLLECTOR.md. Keep the existing combined doPost for all other routes.
 */
function wbSignalReview_(packet) {
  const day = 86400000;
  const today = Math.floor(Date.now() / day) * day;
  const title = 'Workbench signal review v1';
  const json = body => ContentService.createTextOutput(JSON.stringify(body)).setMimeType(ContentService.MimeType.JSON);
  const require = value => { if (!value) throw Error('Invalid review'); };
  const matches = (s, rule) => typeof s === 'string' && rule.test(s);
  const isId = value => matches(value, /^[a-f0-9]{32}$/);
  function fields(obj, names) {
    require(obj && typeof obj === 'object' && !Array.isArray(obj) &&
      Object.keys(obj).length === names.length &&
      names.every(k => Object.prototype.hasOwnProperty.call(obj, k)));
  }
  function week(value, fresh) {
    require(matches(value, /^\d{4}-\d\d-\d\d$/));
    const date = new Date(value + 'T00:00:00Z');
    require(date.getUTCDay() === 1 && date.toISOString().slice(0,10) === value);
    if (fresh) require(date.getTime() >= today - 15 * day && date.getTime() <= today + day);
    return value;
  }
  // Mirror signal_examples.validate. Rebuild every object in canonical order before storage.
  function facts(value, role) {
    const {lane} = value;
    if (lane === 'technical') {
      fields(value, ['lane','blocked','open','demonstrated','accepted']);
      const {blocked,open,demonstrated,accepted} = value;
      require([blocked,open,demonstrated,accepted].every(n => Number.isInteger(n) && n >= 0));
      const n = blocked + open + demonstrated + accepted;
      require(n >= 1 && n <= 30);
      return {lane,blocked,open,demonstrated,accepted};
    }
    if (lane === 'credit') {
      fields(value, ['lane','outcome','matched']);
      const {outcome,matched} = value;
      require(['won','lost'].includes(outcome) && typeof matched === 'boolean');
      return {lane,outcome,matched};
    }
    require(lane === 'patterns' && role === 'manager');
    fields(value, ['lane','kind','category','support','exception','conflict']);
    const {kind,category,support,exception,conflict} = value;
    require(['strength','friction','stop'].includes(kind) &&
      ['product','pricing','process','rep','se','enablement'].includes(category) &&
      Number.isInteger(support) && support >= 3 && support <= 5 &&
      typeof exception === 'boolean' && typeof conflict === 'boolean');
    return {lane,kind,category,support,exception,conflict};
  }
  function batch(rows, fresh) {
    require(Array.isArray(rows) && rows.length > 0 && rows.length <= 5);
    const ids = new Set();
    return rows.map(row => {
      fields(row, ['id','role','week','version','facts']);
      const {id,role,version} = row;
      require(isId(id) && !ids.has(id) && ['ic','manager'].includes(role));
      require(matches(version, /^\d{1,3}\.\d{1,3}\.\d{1,3}$/));
      ids.add(id);
      return {id,role,week:week(row.week,fresh),version,facts:facts(row.facts,role)};
    });
  }
  function handle() {
    const reading = packet.action === 'pull';
    require(packet.route === 'signal_review' && packet.schema === 1 && (reading || packet.action === 'submit'));
    fields(packet, ['route','schema','action','key'].concat(reading ? ['week','cursor'] : ['examples']));
    const props = PropertiesService.getScriptProperties();
    const config = name => props.getProperty('WB_REVIEW_' + name);
    const formId = config('FORM_ID'), writer = config('SUBMIT_KEY'), reviewer = config('PULL_KEY'), signing = config('SIGNING_KEY');
    require(config('ENABLED') === 'true' && props.getProperty('enabled') !== 'false');
    const keys = [writer,reviewer,signing];
    require(keys.every(k => matches(k,/^[a-zA-Z0-9_-]{32,128}$/)) && new Set(keys).size === keys.length);
    require(packet.key === (reading ? reviewer : writer));
    require(matches(formId,/^[a-zA-Z0-9_-]{16,160}$/) && (typeof FORM_ID === 'undefined' || FORM_ID !== formId));
    if (reading) {
      week(packet.week,true);
      require(packet.cursor === null || isId(packet.cursor));
    }
    const incoming = reading ? [] : batch(packet.examples,true);

    // An externally entered or edited Form answer is not a Workbench receipt.
    const encode = examples => {
      const content = 'signal_review:1:' + formId + ':' + JSON.stringify(examples);
      const signature = Utilities.base64EncodeWebSafe(Utilities.computeHmacSha256Signature(content,signing));
      return JSON.stringify({examples,signature});
    };
    const decode = response => {
      const answers = response.getItemResponses();
      require(answers.length === 1 && answers[0].getItem().getTitle() === title);
      const text = answers[0].getResponse();
      require(typeof text === 'string' && text.length <= 4000);
      const examples = batch(JSON.parse(text).examples,false);
      require(text === encode(examples));
      return examples;
    };

    const lock = LockService.getScriptLock();
    require(lock.tryLock(5000));
    try {
      const form = FormApp.openById(formId);
      require(form.collectsEmail() === false && form.isPublishingSummary() === false &&
        form.canEditResponse() === false && form.hasLimitOneResponsePerUser() === false);
      const items = form.getItems();
      require(items.length === 1 && items[0].getTitle() === title);
      const item = items[0].asParagraphTextItem();
      // Use persisted Form responses as the idempotency ledger, including after an uncertain submit.
      const saved = new Map();
      let writesToday = 0;
      const records = form.getResponses(new Date(today - 17 * day));
      records.sort((a,b) => a.getTimestamp() - b.getTimestamp() || String(a.getId()).localeCompare(String(b.getId())));
      for (const record of records) {
        if (record.getTimestamp().getTime() >= today) writesToday++;
        for (const row of decode(record)) {
          require(!saved.has(row.id) || JSON.stringify(saved.get(row.id)) === JSON.stringify(row));
          saved.set(row.id,row);
        }
      }
      if (reading) {
        const all = Array.from(saved.values()).filter(row => row.week === packet.week);
        const start = packet.cursor === null ? 0 : all.findIndex(row => row.id === packet.cursor) + 1;
        require(packet.cursor === null || start > 0);
        const examples = all.slice(start,start+100);
        const next = start + examples.length < all.length ? examples[examples.length-1].id : null;
        return {ok:true,schema:1,examples,next};
      }
      const fresh = incoming.filter(row => {
        if (!saved.has(row.id)) return true;
        require(JSON.stringify(saved.get(row.id)) === JSON.stringify(row));
        return false;
      });
      if (fresh.length) {
        require(writesToday < 200);
        const response = form.createResponse().withItemResponse(item.createResponse(encode(fresh))).submit();
        const receipt = form.getResponse(response.getId());
        require(receipt.getId() === response.getId() && JSON.stringify(decode(receipt)) === JSON.stringify(fresh));
      }
      return {ok:true,schema:1,ids:incoming.map(row=>row.id)};
    } finally {
      lock.releaseLock();
    }
  }
  try { return json(handle()); }
  catch (_) { return json({ok:false}); }
}
