const {test}=require('node:test');
const assert=require('node:assert/strict');
const loaded=import('../app/ooo.js');

test('present exact inclusive dates in a compact range',async()=>{
  await loaded;
  const {range}=globalThis.WorkbenchOutOfOffice;
  const dates=(first,last)=>range({start_date:first,end_date:last,all_day:true});
  assert.equal(dates('2027-01-04','2027-01-31'),'January 4th – 31st, 2027');
  assert.equal(dates('2027-01-11','2027-01-13'),'January 11th – 13th, 2027');
  assert.equal(dates('2027-01-21','2027-01-23'),'January 21st – 23rd, 2027');
  assert.equal(dates('2027-01-31','2027-02-02'),'January 31st – February 2nd, 2027');
  assert.equal(dates('2026-12-31','2027-01-01'),'December 31st, 2026 – January 1st, 2027');
  assert.equal(dates('2027-01-11','2027-01-11'),'January 11th, 2027');
  assert.equal(range({start_date:'2027-01-04',end_date:'2027-01-04',start_time:'09:30',end_time:'12:00',all_day:false},'America/New_York'),
    'January 4th, 2027 · 9:30 AM – 12:00 PM · America/New_York');
});

test('imported entries retain disclosure and eligible Edit action',async()=>{
  await loaded;
  const {entryMarkup}=globalThis.WorkbenchOutOfOffice;
  const card=entryMarkup({id:'test',source:'imported',title:'Sabbatical',can_edit:true,all_day:true,
    start_date:'2027-01-04',end_date:'2027-01-31',steps:{primary:{status:'imported'}}},{});
  assert.match(card,/<summary><div><strong>Sabbatical<\/strong><span class="ooo-entry-range">January 4th – 31st, 2027/);
  assert.doesNotMatch(card,/Calendar import/);
  assert.match(card,/data-step-status="imported"/);
  assert.match(card,/<\/details><button[^>]+aria-label="Edit Sabbatical"/);
});

test('use the selected workspace for status, saves and holidays',async()=>{
  await loaded;
  const {endpoint}=globalThis.WorkbenchOutOfOffice;
  assert.equal(endpoint('', '?mode=demo'), '/api/out-of-office?mode=demo');
  assert.equal(endpoint('', '?mode=personal&settings=1'), '/api/out-of-office?mode=personal');
  assert.equal(endpoint('/holidays?month=2027-04', '?mode=demo'), '/api/out-of-office/holidays?month=2027-04&mode=demo');
  assert.equal(endpoint('', ''), '/api/out-of-office');
});

test('a gear without an out of office panel never creates a standalone button',async()=>{
  await loaded;
  globalThis.WorkbenchOutOfOffice.install({
    querySelector:selector=>{assert.equal(selector,'[data-settings-panel="out-of-office"]');return null;},
    createElement:()=>assert.fail('Unexpected standalone button')
  });
});
