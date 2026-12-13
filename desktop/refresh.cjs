'use strict';

const {startCodex}=require('./codex.cjs');
const {sourceURL}=require('./evidence.cjs');
const transient=(value,limit=3000)=>String(value??'').trim().slice(0,limit);
const emailAddress=/^[^\s@,;]+@[^\s@,;]+\.[A-Za-z]{2,}$/;
const callConnector=(client,threadId)=>async(tool,args)=>unpack(await client.call('mcpServer/tool/call',{
 threadId,server:'codex_apps',tool,arguments:args
}));

function unpack(reply){
 if(reply?.isError)throw Error('Connector returned an error.');
 let payload=reply?.structuredContent;
 if(!payload){
  const raw=reply?.content?.find(x=>x.type==='text')?.text;
  if(!raw)throw Error('No connector result.');
  try{payload=JSON.parse(raw);}catch{payload=raw;}
 }
 return payload?.result??payload;
}
function exactAccount(profile,email){
 const ids=typeof profile==='string'
  ? [...profile.matchAll(/^Email:\s*(\S+)\s*$/gmi)].map(match=>match[1])
  : [profile?.email_address,profile?.email,profile?.emailAddress].filter(id=>id!==undefined);
 return ids.length>0&&ids.every(id=>typeof id==='string'&&id.toLowerCase()===email.toLowerCase());
}
function portalMatch(result,portal,required=true){
 const values=Object.entries(result||{}).filter(([key])=>/^(?:hub|portal|account)_?id$/i.test(key));
 return (!required||values.length>0)&&values.every(([,value])=>String(value)===portal);
}
function exactDeal(result,card){
 const rows=Array.isArray(result)?result:result?.results;
 const row=Array.isArray(rows)&&rows.length===1?rows[0]:null;
 if(!row||String(row.id)!==card.deal||row.archived===true||!row.properties||
    typeof row.properties!=='object'||Array.isArray(row.properties)||
    !portalMatch(result,card.portal,false)||!portalMatch(row,card.portal,false)||
    !portalMatch(row.properties,card.portal,false)||
    [row.objectId,row.properties.hs_object_id].some(id=>id!==undefined&&String(id)!==card.deal)){
  throw Error('Linked deal was not returned.');
 }
 return row;
}
function verifiedCalendars(calendars,email,attendee){
 if(!Array.isArray(calendars)||calendars.length!==2||email===attendee)return null;
 const id=row=>typeof row?.calendar_id==='string'?row.calendar_id.toLowerCase():'';
 const organizer=calendars.find(row=>['primary',email].includes(id(row)));
 const guest=calendars.find(row=>id(row)===attendee);
 if(!organizer||!guest||organizer===guest||[organizer,guest].some(row=>
    !Array.isArray(row.busy)||(row.errors!=null&&(!Array.isArray(row.errors)||row.errors.length))))return null;
 return {organizer,guest};
}
function boundedOptions(card,now){
 return card.calendarOptions.slice(0,3).map(row=>[Date.parse(row.start||row.starts_at),Date.parse(row.end||row.ends_at)])
  .filter(([start,end])=>start>=now&&start-now<14*864e5&&end>start&&end-start<=2*36e5);
}
function linkedReads(card,email,now=Date.now()){
 const work=[];
 if(/^\d+$/.test(card.portal)&&Number.isSafeInteger(Number(card.deal))&&Number(card.deal)>0){
  work.push(['HubSpot',async call=>{
   const identity=await call('hubspot.get_user_details',{include:['USER_INFORMATION']});
   if(!portalMatch(identity,card.portal)||!portalMatch(identity.userInformation,card.portal,false)||
      !exactAccount(identity.userInformation,email))throw Error('Account binding not confirmed.');
   const result=await call('hubspot.get_crm_objects',{objectType:'deals',objectIds:[Number(card.deal)],
    properties:['dealname','dealstage','closedate','hubspot_owner_id','hs_lastmodifieddate','description']});
   const excerpt=JSON.stringify(exactDeal(result,card));
   return [{url:`https://app.hubspot.com/contacts/${card.portal}/record/0-3/${card.deal}`,label:'Live HubSpot deal',excerpt:transient(excerpt)}];
  }]);
 }
 if(typeof card.gmailThread==='string'&&/^[0-9a-f]{12,24}$/i.test(card.gmailThread)){
  work.push(['Gmail',async call=>{
   if(!exactAccount(await call('gmail.get_profile',{}),email))throw Error('Gmail account does not match.');
   const result=await call('gmail.read_email_thread',{thread_id:card.gmailThread,max_messages:4});
   if(!Array.isArray(result.messages)||!result.messages.length||result.id!==card.gmailThread)throw Error('Linked Gmail thread not returned.');
   return result.messages.slice(-4).map(message=>({url:sourceURL(message.display_url),label:'Live Gmail message',
    asOf:message.internal_date&&Number.isFinite(Number(message.internal_date))?new Date(Number(message.internal_date)).toISOString():null,
    excerpt:transient(message.snippet||message.payload?.body?.content,850)})).filter(row=>row.url&&row.excerpt);
  }]);
 }
 const slackLink=card.urls.find(value=>/(^|\.)slack\.com$/.test(new URL(value).hostname)&&/^\/archives\/[CDG][A-Z0-9]+\/p\d{16}$/.test(new URL(value).pathname));
 if(slackLink){
  work.push(['Slack',async call=>{
   if(!exactAccount(await call('slack.slack_read_user_profile',{response_format:'detailed'}),email))throw Error('Slack account does not match.');
   const url=new URL(slackLink),[,channel,stamp]=url.pathname.match(/^\/archives\/([CDG][A-Z0-9]+)\/p(\d+)$/);
   const parent=url.searchParams.get('thread_ts')||`${stamp.slice(0,-6)}.${stamp.slice(-6)}`;
   if(!/^\d{10}\.\d{6}$/.test(parent))throw Error('Thread binding not confirmed.');
   const result=await call('slack.slack_read_thread',{channel_id:channel,message_ts:parent,limit:8,response_format:'detailed'});
   const excerpt=transient(typeof result==='string'?result:JSON.stringify(result));
   if(!excerpt||/no messages|thread not found/i.test(excerpt))throw Error('Linked Slack thread unavailable.');
   return [{url:slackLink,label:'Live Slack thread (bounded)',excerpt}];
  }]);
 }
 const options=boundedOptions(card,now);
 if(options.length&&typeof card.calendarAttendee==='string'&&emailAddress.test(card.calendarAttendee)){
  work.push(['Google Calendar',async call=>{
   if(!exactAccount(await call('google_calendar.get_profile',{}),email))throw Error('Calendar account does not match.');
   const checks=await Promise.all(options.map(async ([start,end])=>{
    const time_min=new Date(start).toISOString(),time_max=new Date(end).toISOString();
    const result=await call('google_calendar.get_availability',{calendar_ids:['primary',card.calendarAttendee],time_min,time_max,response_timezone_str:'UTC'});
    const calendars=result.calendars;
    if(!verifiedCalendars(calendars,email.toLowerCase(),card.calendarAttendee.toLowerCase()))throw Error('Availability unverified');
    return `${time_min} to ${time_max} · ${calendars.some(row=>row.busy.length)?'A calendar is busy':'Both calendars are free'}`;
   }));
   return [{url:'https://calendar.google.com/calendar/',label:'Live Calendar free/busy',excerpt:checks.join('\n')}];
  }]);
 }
 return work;
}

async function refreshSources(card,email,cwd,{factory=startCodex}={}){
 const options=linkedReads(card,email);
 if(!options.length)return {...card.context,coverage:['No supported source or exact meeting slot is linked to this card.']};
 const client=factory(cwd,()=>{},{connectorRead:true});
 try{
  const threadId=await client.prepareConnector(email);
  const call=callConnector(client,threadId);
  const coverage=[],current=[];
  const results=await Promise.allSettled(options.map(([,read])=>read(call)));
  const asOf=new Date().toISOString();
  for(const [index,result] of results.entries()){
   const name=options[index][0];
   if(result.status==='fulfilled'&&result.value.length){coverage.push(name+' checked');current.push(...result.value.map(row=>({asOf,...row})));}
   else coverage.push(name+' could not be verified');
  }
  const sources=[...current,...card.context.sources.filter(saved=>!current.some(row=>row.url===saved.url))];
  return {...card.context,coverage,sources};
 }catch{
  return {...card.context,coverage:['The approved connectors were unavailable for this refresh.']};
 }finally{client.close();}
}

async function refreshIntroduction(card,email,cwd,{factory=startCodex,now=Date.now}={}){
 const attendee=card.calendarAttendee?.toLowerCase();
 if(!attendee||!emailAddress.test(attendee)||attendee===email)throw Error('This card needs a verified attendee address.');
 const client=factory(cwd,()=>{},{connectorRead:true});
 try{
  const call=callConnector(client,await client.prepareConnector(email));
  if(!exactAccount(await call('google_calendar.get_profile',{}),email))throw Error('Calendar account does not match Workbench.');
  const from=now(),start=new Date(from).toISOString(),end=new Date(from+10*864e5).toISOString();
  const result=await call('google_calendar.get_availability',{
   calendar_ids:['primary',attendee],time_min:start,time_max:end,response_timezone_str:'UTC'
  });
  const pair=verifiedCalendars(result.calendars,email.toLowerCase(),attendee);
  if(!pair){
   throw Error('Google Calendar did not return verified availability for both people. Existing times were kept.');
  }
  const {organizer,guest}=pair;
  return {organizer:email,attendee,start,end,checked_at:new Date(now()).toISOString(),
   organizer_busy:organizer.busy,attendee_busy:guest.busy};
 }finally{client.close();}
}

module.exports={refreshSources,refreshIntroduction,linkedReads,exactAccount};
