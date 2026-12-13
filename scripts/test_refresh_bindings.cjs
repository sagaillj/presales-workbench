'use strict';
const assert=require('node:assert/strict');
const {linkedReads}=require('../desktop/refresh.cjs');
const email='owner@example.test', guest='guest@example.test';
const now=Date.parse('2026-12-14T12:00Z');
const [deal,calendar]=linkedReads({portal:'53',deal:'456',urls:[],calendarAttendee:guest,
 calendarOptions:[{start:'2026-12-14T14:00Z',end:'2026-12-14T14:30Z'}]},email,now);
const identity={accountId:53,userInformation:{email}};
const match={id:'456',properties:{hs_object_id:'456',dealname:'Synthetic'}};
const read=(row,who=identity)=>deal[1](async tool=>tool==='hubspot.get_user_details'?who:{results:[row]});
const free=(a,b)=>calendar[1](async tool=>tool==='google_calendar.get_profile'?{email}:{calendars:[a,b].map(calendar_id=>({calendar_id,busy:[]}))});
(async()=>{
 assert.match((await read(match))[0].excerpt,/Synthetic/);
 await assert.rejects(read({...match,id:'94567'}));
 await assert.rejects(read({...match,properties:{hs_object_id:'123'}}));
 await assert.rejects(read(match,{...identity,portalId:22}));
 await assert.rejects(read(match,{...identity,userInformation:{email:guest}}));
 await assert.rejects(read({...match,accountId:77}));
 assert.match((await free(guest,'primary'))[0].excerpt,/Both calendars are free/);
 await assert.rejects(free('primary','other@example.test'));
 await assert.rejects(free(guest,guest));
 await assert.rejects(free('primary',email));
 console.log('Exact linked HubSpot and Calendar bindings passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
