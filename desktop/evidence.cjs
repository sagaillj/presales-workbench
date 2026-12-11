'use strict';

const CRM = 'https://app.hubspot.com/contacts/53/record/0-3/';
const hosts = ['hubspot.com', 'slack.com', 'google.com', 'gong.io', 'hex.tech', 'hex.site'];
const clip = (value, length) => typeof value === 'string' ? value.trim().slice(0, length) : '';
const rows = value => Array.isArray(value) ? value.filter(row => row && typeof row === 'object') : [];

function sourceURL(value) {
  try {
    const url = new URL(value);
    if (url.protocol === 'https:' && !url.username && !url.password && !url.port &&
        hosts.some(host => url.hostname === host || url.hostname.endsWith('.' + host))) return url.href;
  } catch {}
  return null;
}

function getDealEvidence(state, taskId, claimedDeal) {
  const active = rows(state.morning_plan?.priorities);
  const task = active.find(row => row.task_id === taskId && row.lane !== 'internal' && row.category !== 'internal');
  if (!task) throw new Error('This deal card is no longer active. Reopen it from Customer work.');
  const related = [...rows(state.tasks), ...rows(state.queue?.items), ...rows(state.intake?.items)]
    .filter(row => row.task_id === taskId || row.id === taskId || (task.key && row.key === task.key));
  const matching = [task, task.intake, ...related].filter(row => row && (
    String(row.deal_id || '') === claimedDeal ||
    [row.url, row.deal_url, row.link].some(link => sourceURL(link) === CRM + claimedDeal) ||
    rows(row.deal_links).some(link => sourceURL(link.url) === CRM + claimedDeal)));
  if (!matching.length || (task.deal_id && String(task.deal_id) !== claimedDeal)) {
    throw new Error('This card no longer matches the selected HubSpot deal.');
  }
  const title = clip(task.title || task.label, 240) || 'Deal work';
  const context = clip(task.why || task.basis || task.intake?.deal_summary, 850);
  const action = clip(task.short_action || task.action, 550);
  const asOf = clip(task.review_date || task.source_at, 50);
  const sources = [{
    id: 'S1', label: 'HubSpot deal and saved Workbench card', url: CRM + claimedDeal,
    kind: 'local Workbench summary and deal link', asOf, excerpt: [title, context, action].filter(Boolean).join('\n'),
  }];
  for (const row of [task, ...matching]) {
    const url = sourceURL(row.source_url || row.source?.url);
    const excerpt = clip(row.source_excerpt || row.source_quote || row.source?.quote, 850);
    if (!url || !excerpt || sources.some(source => source.url === url)) continue;
    sources.push({id: 'S' + (sources.length + 1), url, excerpt, kind: 'saved source excerpt',
      label: clip(row.source_author || row.source?.author, 100) || 'Original source',
      asOf: clip(row.source_at || row.source_timestamp || row.source?.at, 50)});
    if (sources.length === 4) break;
  }
  return {deal: claimedDeal, title, sources};
}

function cardRefreshEvidence(state, taskId) {
  const active = [...rows(state.morning_plan?.priorities), ...rows(state.morning_plan?.internal), ...rows(state.internal_work), ...rows(state.tasks)];
  const task = active.find(row => (row.task_id || row.id) === taskId);
  if (!task || state.progress?.tasks?.[taskId]?.done || state.progress?.tasks?.[taskId]?.archived) {
    throw new Error('This card is no longer active.');
  }
  const draft = rows(state.communications?.items).find(row => row.task_id === taskId) || {};
  const portal = String(state.profile?.hubspot?.portal_id || '53');
  const dealLinks = [task.deal_url,task.link,task.url,...rows(task.deal_links).map(row=>row.url)]
    .map(sourceURL).filter(Boolean);
  const ids = new Set(dealLinks.map(link=>new URL(link).pathname.match(/^\/contacts\/(\d+)\/record\/0-3\/(\d+)\/?$/))
    .filter(match=>match?.[1]===portal).map(match=>match[2]));
  const boundDeal = String(task.deal_id || draft.deal_id || task.intake?.deal_id || '');
  if (/^\d{1,22}$/.test(boundDeal)) ids.add(boundDeal);
  const deal = ids.size===1?[...ids][0]:null;
  const title = clip(task.title || task.label,240) || 'Workbench task';
  const sourceLinks = [task.source_url,task.source?.url,task.responsibility?.source_url,draft.source_url,draft.latest_reply_source_url];
  const form = task.delegation_form?.action==='calendar_invite'?task.delegation_form:null;
  const slots = rows(form?.fields).find(field=>field.key==='slot'&&field.type==='choice');
  const urls = [...new Set(sourceLinks.map(sourceURL).filter(Boolean))];
  const excerpt = [title,clip(task.why || task.basis,720),clip(task.short_action || task.action,420)].filter(Boolean).join('\n');
  const sources = urls.slice(0,3).map((url,index)=>({id:'S'+(index+1),url,label:'Saved card source',asOf:clip(task.source_at||task.review_date,50),excerpt}));
  const context = {deal:null,title,sources,excerpt};
  return {context,deal,portal,urls,gmailThread:draft.latest_thread_id || draft.delivery?.gmail_thread_id,
    calendarOptions:rows(slots?.options || task.schedule_options || task.scheduling?.options || task.meeting_options),
    calendarAttendee:form?.email || task.scheduling?.email || task.attendee_email,
    introductionRevision: taskId.startsWith('intro:')?form?.revision:null};
}

function workspaceEvidence(state, kind) {
  const sources=[];
  const add=(url,label,text,asOf)=>{
    const verified=sourceURL(url);
    if(verified&&text&&!sources.some(row=>row.url===verified))sources.push({url:verified,label,excerpt:clip(text,900),asOf});
  };
  if(kind==='contributor'){
    const name=clip(state.person?.name,120);
    if(!name)throw Error('This contributor profile is unavailable.');
    const score=state.metrics?.scorecards?.[0];
    if(score)add(score.source_url,'Verified Hex scorecard',JSON.stringify({period:score.period,mrr:score.mrr_actual,led:score.led,assisted:score.assisted}),score.observed_at);
    const capacity=state.metrics?.capacity;
    if(capacity)add(capacity.source_url,'Verified Hex capacity',JSON.stringify({value:capacity.capacity_t30,worked:capacity.worked_t30,benchmark:capacity.benchmark}),capacity.observed_on);
    for(const row of rows(state.pipeline?.deals).slice(0,5))add(row.url,'Saved pipeline',`${row.name} · ${row.status}`);
    for(const row of rows(state.shared_profile?.history).slice(0,2))add(row.summary_url,'Shared one-on-one summary',row.summary,row.at);
    return {title:name+' · Workbench',deal:null,sources,excerpt:clip(state.person.role,160)};
  }
  if(kind==='manager'){
    if(!['verified','preview'].includes(state.mode))throw Error('Open a verified manager workspace to ask Codex.');
    add(state.metrics?.source_url,'Verified team Hex scorecard',JSON.stringify(state.metrics?.header||{}),state.metrics?.observed_at);
    for(const row of rows(state.deals).slice(0,6))add(row.source_url||row.deal_url,'Saved team work',[row.title||row.deal_name,row.action].filter(Boolean).join('\n'));
    return {title:clip(state.profile?.name,120)||'Teamwork',deal:null,sources,excerpt:clip(state.team,220)};
  }
  const items=[...rows(state.morning_plan?.priorities),...rows(state.morning_plan?.internal)].slice(0,8);
  for(const row of items)add(row.source_url||row.deal_url,'Saved work card',[row.title,row.short_action||row.action].filter(Boolean).join('\n'),row.source_at);
  return {title:'My Workbench',deal:null,sources,excerpt:items.map(row=>clip(row.title,140)).filter(Boolean).join('\n')};
}

function promptFor(question, packet) {
  return JSON.stringify({question, saved_workbench_evidence: packet});
}

function assignSourceIds(packet, saved) {
  const citations = {...saved.citations};
  for (const row of saved.messages) {
    for (const source of rows(row.sources)) {
      if (sourceURL(source.url) && /^S\d+$/.test(source.id)) citations[source.url] ??= source.id;
    }
  }
  let next = Math.max(0, ...Object.values(citations).map(id => Number(id.slice(1)))) + 1;
  for (const source of packet.sources) {
    citations[source.url] ??= 'S' + next++;
    source.id = citations[source.url];
  }
  saved.citations = citations;
}

function referencedSources(text, packet) {
  const ids = new Set([...text.matchAll(/\[(S\d+)\]/g)].map(match => match[1]));
  return packet.sources.filter(source => ids.has(source.id))
    .map(({id, label, url, asOf}) => ({id, label, url, asOf}));
}

module.exports = {getDealEvidence, cardRefreshEvidence, workspaceEvidence, assignSourceIds, promptFor, referencedSources, sourceURL};
