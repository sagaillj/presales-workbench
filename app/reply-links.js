/* Presentation and draft links only. No sending, remote requests, or credentials. */
(function(root){
 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const copyIcon='<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><rect x="7" y="6" width="9" height="11" rx="2"/><path d="M12 6V4a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v8a1 1 0 0 0 1 1h2"/></svg>';
 const email=s=>typeof s==='string'&&/^[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9.-]+\.[A-Z]{2,}$/i.test(s)&&!/[\r\n]/.test(s);
 const addresses=value=>(Array.isArray(value)?value:typeof value==='string'?value.split(/[,;]/):[]).map(x=>x&&typeof x==='object'?x.email:x).map(x=>String(x||'').trim()).filter(email);
 function slackWeb(value){try{const u=new URL(value);return u.protocol==='https:'&&/(^|\.)slack\.com$/.test(u.hostname)&&(/^\/archives\/[CDG][A-Z0-9]+(?:\/p\d+)?\/?$/.test(u.pathname)||/^\/client\/[TE][A-Z0-9]+\/[CDG][A-Z0-9]+\/?$/.test(u.pathname))?u.href:null}catch{return null}}
 // Preserve the exact conversation; only use a team from its client URL or a verified recipient binding.
 function slackConversation(web,verifiedTeam,verifiedChannel){if(!web)return null;const u=new URL(web),parts=u.pathname.split('/'),client=parts[1]==='client',team=client?parts[2]:verifiedTeam,id=client?parts[3]:parts[2];if(!/^[TE][A-Z0-9]{6,}$/.test(team||'')||!/^([CDG])[A-Z0-9]{6,}$/.test(id||'')||client&&verifiedTeam&&team!==verifiedTeam||verifiedChannel&&id!==verifiedChannel)return null;return 'slack://channel?team='+encodeURIComponent(team)+'&id='+encodeURIComponent(id)}
 function gmailWeb(value){try{const u=new URL(value);return u.protocol==='https:'&&u.hostname==='mail.google.com'?u.href:null}catch{return null}}
 function gmailCompose(c,body,{allowEmpty=false}={}){const d=c.delivery||{},verified=d.verified===true&&d.recipient_name===c.recipient_name,to=addresses(verified?d.to:c.to||c.recipient_email),cc=addresses(verified?d.cc:c.cc);if(!to.length&&!allowEmpty)return null;const p=new URLSearchParams({view:'cm',fs:'1',tf:'1',su:String(c.subject||(verified?d.subject:'')||''),body:String(body??c.display_body??c.body??'')});if(to.length)p.set('to',to.join(','));if(cc.length)p.set('cc',cc.join(','));if(verified&&email(d.from_email))p.set('authuser',d.from_email);return 'https://mail.google.com/mail/?'+p.toString()}
 function isEmailDraft(c){return c&&(/^(?:email|gmail)\b/i.test(c.channel||'')||channelTarget(c).channel==='Gmail');}
 function gmailDraftButton(c){return isEmailDraft(c)?`<button type="button" class="quiet-button reply-slack reply-gmail" data-reply-gmail title="Open this draft in Gmail"><img src="/branding/gmail-icon.svg" width="15" height="15" alt="">Open Gmail draft</button>`:'';}
 function channelTarget(c,body){const d=c.delivery||{},bound=d.verified===true&&d.recipient_name===c.recipient_name,explicitMail=/^(email|gmail)(?:\b|$)/i.test(c.channel||''),explicitSlack=/^slack(?:\b|$)/i.test(c.channel||''),hints=[c.destination,c.source_url].join(' '),mailHint=/email|gmail|mail\.google/i.test(hints),slack=explicitSlack||!explicitMail&&!mailHint&&/slack|\bDM\b/i.test(hints+' '+d.channel),isMail=explicitMail||!explicitSlack&&mailHint;if(slack){const channelId=d.slack_channel_id,teamId=d.slack_team_id,channelWeb=bound?slackWeb(d.web_url):null;if(bound&&/^[CG][A-Z0-9]{6,}$/.test(channelId||'')&&/^[TE][A-Z0-9]{6,}$/.test(teamId||'')&&channelWeb){const u=new URL(channelWeb),parts=u.pathname.split('/');const matched=u.pathname.startsWith('/client/')?parts[2]===teamId&&parts[3]===channelId:parts[2]===channelId;if(matched)return {channel:'Slack',href:'slack://channel?team='+encodeURIComponent(teamId)+'&id='+encodeURIComponent(channelId),web:channelWeb,app:true,label:'Open Slack channel',title:'Open '+(d.channel_name||c.recipient_name||'the deal team channel')+' in the Slack app'}}const web=(bound?slackWeb(d.web_url):null)||slackWeb(c.destination)||slackWeb(c.source_url);if(bound&&/^U[A-Z0-9]{6,}$/.test(d.slack_user_id||'')&&/^[TE][A-Z0-9]{6,}$/.test(d.slack_team_id||''))return {channel:'Slack',href:'slack://user?team='+encodeURIComponent(d.slack_team_id)+'&id='+encodeURIComponent(d.slack_user_id),web,app:true,title:'Open '+(d.recipient_name||c.recipient_name||'this conversation')+' in the Slack app'};const native=slackConversation(web,bound?d.slack_team_id:null,bound?d.slack_channel_id:null);if(native)return {channel:'Slack',href:native,web,app:true,title:'Open '+(c.recipient_name||'this conversation')+' in the Slack app'};if(web)return {channel:'Slack',href:web,web,app:false,title:'Open the original Slack conversation'};return {channel:'Slack',href:null,title:'Slack destination has not been verified'}}
 if(isMail||addresses(c.to||c.recipient_email).length){const href=gmailCompose(c,body),web=gmailWeb(c.source_url)||gmailWeb(c.destination);return {channel:'Gmail',href:href||web,web,compose:!!href,title:href?'Open this draft in Gmail':'Open the original email'}}return {channel:'',href:null,title:'Channel is not verified'}
 }
 function channelLink(c,body,{iconOnly=false}={}){const t=channelTarget(c,body);if(!t.channel||iconOnly&&!t.href)return '';const icon='<img src="/branding/'+(t.channel==='Slack'?'slack-icon':'gmail-icon')+'.svg" width="15" height="15" alt="" aria-hidden="true">',text=icon+(iconOnly?'':'<span>'+(t.label||t.channel)+'</span>');return t.href?`<a class="channel-shortcut${iconOnly?' channel-icon-only':''}" href="${esc(t.href)}" ${t.app?'':'target="_blank" rel="noopener"'} ${t.compose?'data-channel-compose="'+esc(c.id)+'"':''} title="${esc(t.title)}" aria-label="${esc(t.title)}">${text}</a>`:`<span class="channel-shortcut channel-unavailable" title="${esc(t.title)}">${text}</span>`}
 function taskChannelRecord(task){
  const source=task.source_url||task.responsibility?.source_url,d=task.delivery;
  const emailChannel=/^(email|gmail)\b/i.test(task.channel||'');
  if(!emailChannel&&d?.verified===true&&task.recipient_name&&d.recipient_name===task.recipient_name&&slackWeb(d.web_url||source)){
   return {id:task.task_id||task.id,channel:'Slack',recipient_name:task.recipient_name,source_url:source,delivery:d};
  }
  const slack=emailChannel?null:slackWeb(source);
  if(slack)return {id:task.task_id||task.id,channel:'Slack',source_url:slack};
  const original=gmailWeb(source)||gmailWeb(task.link);
  if(original&&/^\/mail(?:\/|$)/.test(new URL(original).pathname)){
   return {id:task.task_id||task.id,channel:'Email',source_url:original};
  }
  return null;
 }
 function label(v,n){if(v.recommended||n===0&&/recommended|prepared response|saved wording/i.test(v.label||''))return 'Default';if(/concise|short/i.test(v.label||''))return 'Concise';if(/detail|full context/i.test(v.label||''))return 'Detailed';return v.label||'Option '+(n+1)}
 function meetingCheckIn(item, name, deal){
  const meeting=item.draft_meeting;
  if(!meeting?.source_url||!meeting.at||Date.parse(meeting.at)<=Date.now())return '';
  const date=new Date(meeting.at);
  if(!Number.isFinite(date.valueOf()))return '';
  const format=options=>new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',...options}).format(date);
  const when=format({month:'long',day:'numeric'})+' at '+format({hour:'numeric',minute:'2-digit'})+' ET';
  const event=meeting.kind==='demo'?'customer demo':'customer call';
  return 'Hey '+name.split(/\s+/)[0]+', looking forward to helping you with '+(meeting.name||deal)+'. How can I help ahead of your '+event+' on '+when+'?';
 }
 function intakeDraft(item){
  const intake=item.intake||{};
  const recipient_name=item.recipient_name||intake.rep||intake.ae||'';
  if(item.outreach_bundle){
   const first=recipient_name.split(/\s+/)[0],topics=item.topics||[];
   const lines=topics.map(topic=>{
    const entry=topic.intake||{},name=(entry.name||topic.title).split(/\s+-\s+New Deal\b/i)[0].trim();
    const draft=intakeDraft(topic)?.body||'';
    const question=draft.split(/(?<=[.!?])\s+|\n+/).findLast(sentence=>sentence.trim().endsWith('?'));
    return '• '+name+': '+(question||'Is there a technical question or upcoming meeting where SE help would be useful?');
   });
   const body='Hey '+first+', quick check-in on '+(topics.length===2?'these two deals':'these deals')+'.\n\n'+lines.join('\n')+'\n\nLet me know where I can help.';
   return {id:item.task_id,task_id:item.task_id,recipient_name,body,channel:'Slack',ready:false,copy_ready:false,
    response_variants:[],response_variants_source_body:body,response_variants_source_recipient:recipient_name};
  }
  if(['outreach_sent','existing_contact_verified','assignment_and_existing_contact_verified_remaining_prep_open'].includes(intake.status)
     ||['outreach_sent','rep_confirmed_no_help','rep_acknowledged_standby','deal_contact_reported'].includes(intake.first_touch_state))return null;
  const deal=(intake.name||'').split(/\s+-\s+New Deal\b/i)[0].trim();
  const fallback=recipient_name&&deal&&intake.assignment_verified===true
   ?meetingCheckIn(item,recipient_name,deal)||'Hey '+recipient_name.split(/\s+/)[0]+', I saw I was added to '+deal+'. Is there a specific technical question or upcoming meeting where SE help would be useful?':'';
  const body=[intake.draft_for_review_only,intake.prepared_draft,intake.draft,fallback].find(text=>typeof text==='string'&&text.trim());
  if(!body)return null;
  const versions=intake.review_draft_variants_source_body===body?intake.review_draft_variants:[];
  return {id:item.task_id,task_id:item.task_id,recipient_name,body,channel:intake.channel||'Slack',
   ready:intake.copy_ready===true,copy_ready:intake.copy_ready===true,delivery:intake.delivery,
   response_variants:versions,response_variants_source_body:body,response_variants_source_recipient:recipient_name};
 }
 function draftText(scope,initial){try{const saved=JSON.parse(root.sessionStorage.getItem(scope));if(saved?.initial===initial&&typeof saved.text==='string')return saved.text}catch{}return initial}
 function saveDraftText(scope,initial,text){try{if(text===initial)root.sessionStorage.removeItem(scope);else root.sessionStorage.setItem(scope,JSON.stringify({initial,text}))}catch{}}
 function slackHandoffTarget(draft){
  const delivery=draft.delivery;
  const bound=delivery?.verified===true&&delivery.recipient_name===draft.recipient_name;
  const destination=slackWeb(draft.destination);
  if(!bound&&!destination)return null;
  const target=channelTarget({...draft,source_url:null,destination});
  return target.channel==='Slack'?target.href:null;
 }
 function draftUrl(value){
  try{
   const url=new URL(value);
   if(!['https:','http:'].includes(url.protocol)||url.username||url.password)return null;
   return url.href.replace(/[|<>]/g,char=>encodeURIComponent(char));
  }catch{return null}
 }
 function draftLinkParts(text){
  const parts=[];
  let start=0;
  for(const match of text.matchAll(/\[((?:\\[\\\[\]]|[^\r\n\[\]\\])+)\]\(<([^<>\r\n]+)>\)/g)){
   const href=draftUrl(match[2]);
   if(!href)continue;
   parts.push({text:text.slice(start,match.index)},{label:match[1].replace(/\\([\\\[\]])/g,'$1'),href});
   start=match.index+match[0].length;
  }
  parts.push({text:text.slice(start)});
  return parts;
 }
 function slackMarkup(text){
  const parts=draftLinkParts(text);
  if(!parts.some(part=>part.href))return text;
  const escape=value=>value.replace(/[&<>]/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;'})[char]);
  return parts.map(part=>part.href
   ?'<'+escape(part.href)+'|'+escape(part.label).replaceAll('|','｜')+'>'
   :escape(part.text)).join('');
 }
 function copySlackDraft(text,clipboard=root.navigator?.clipboard){
  const parts=draftLinkParts(text);
  if(!parts.some(part=>part.href))return clipboard.writeText(text);
  const plain=parts.map(part=>part.href?part.label+' ('+part.href+')':part.text).join('');
  if(!clipboard.write||!root.ClipboardItem)return clipboard.writeText(plain);
  const html=parts.map(part=>part.href?'<a href="'+esc(part.href)+'">'+esc(part.label)+'</a>':esc(part.text).replace(/\r?\n/g,'<br>')).join('');
  return clipboard.write([new root.ClipboardItem({
   'text/plain':new Blob([plain],{type:'text/plain'}),
   'text/html':new Blob(['<div>'+html+'</div>'],{type:'text/html'})
  })]);
 }
 function installDraftLinks(document,notify){
  document.addEventListener('keydown',event=>{
   const editor=event.target.closest('textarea[data-slack-link-editor]');
   if(!editor||!(event.metaKey||event.ctrlKey)||event.altKey||event.shiftKey||event.key.toLowerCase()!=='k')return;
   const {selectionStart:start,selectionEnd:end}=editor;
   if(start===end)return;
   event.preventDefault();
   const selected=editor.value.slice(start,end);
   if(/[\r\n]/.test(selected)){notify('Select a single line to add a Slack link.');return;}
   const prior=draftLinkParts(selected);
   const existing=prior.length===3&&!prior[0].text&&!prior[2].text?prior[1]:null;
   const entered=root.prompt('Link URL',existing?.href||'https://');
   if(entered===null)return;
   const url=draftUrl(entered.trim());
   if(!url){notify('Enter a valid http or https URL.');return;}
   const label=(existing?.label||selected).replace(/[\\\[\]]/g,char=>'\\'+char);
   const link='['+label+'](<'+url+'>)';
   if(editor.maxLength>=0&&editor.value.length-(end-start)+link.length>editor.maxLength){notify('This link would make the draft too long.');return;}
   editor.setRangeText(link,start,end,'select');
   editor.dispatchEvent(new Event('input',{bubbles:true}));
   notify('Link added to Slack draft');
  });
 }
 async function handoffSlack({href,text,copy,open,prepare}){
  if(!/^slack:\/\/(channel|user)\?team=[TE][A-Z0-9]+&id=[UCDG][A-Z0-9]+$/.test(href||'')&&!slackWeb(href))throw Error('Slack destination unavailable');
  if(!text.trim())throw Error('Draft is empty');
  const state=prepare&&!draftLinkParts(text).some(part=>part.href)?await prepare(text):'manual';
  if(!['manual','manual_opened','permission_required'].includes(state))return state;
  await copy(text);
  if(state!=='manual_opened')open(href);
  return state==='permission_required'?'permission_required':'clipboard';
 }
 const api={copyIcon,slackWeb,slackConversation,gmailCompose,isEmailDraft,gmailDraftButton,channelTarget,channelLink,taskChannelRecord,label,intakeDraft,draftText,saveDraftText,slackHandoffTarget,handoffSlack,copySlackDraft,slackMarkup,installDraftLinks};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.WorkbenchReplies=api;
})(typeof globalThis!=='undefined'?globalThis:this);
