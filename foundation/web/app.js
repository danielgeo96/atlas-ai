'use strict';
const $=id=>document.getElementById(id);
const endpoint=path=>new URL(path.replace(/^\//,''),document.baseURI);
const newSession=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');
let session=newSession();
let token='', config=null, recorder=null, stream=null, timer=null, audio=null, audioUrl=null, poll=null, chunks=[];
let conversation=null, busy=false, playbackDone=null, playbackGeneration=0,lastNative=null,localUtterance=null,localSpeechTimer=null;
const labels={on:'הדלקה',off:'כיבוי',open:'פתיחה',close:'סגירה'};
function error(e){$('error').textContent=e?.message||'אירעה שגיאה';}
async function call(path,method='GET',body=null,format='application/json'){
  const opt={method,headers:{Authorization:'Bearer '+token,'X-Atlas-Session':session}};
  if(body!==null){opt.headers['Content-Type']=format;opt.body=format==='application/json'?JSON.stringify(body):body;}
  const res=await fetch(endpoint(path),opt);
  if(!res.ok) throw new Error('הפעולה לא הצליחה ('+res.status+')');
  return path.endsWith('/speak')?res.blob():res.json();
}
function micAvailable(){return window.isSecureContext===true&&typeof navigator.mediaDevices?.getUserMedia==='function'&&!!window.MediaRecorder;}
function click(id,fn){$(id).onclick=async()=>{try{$('error').textContent='';await fn();}catch(e){error(e);}};}
function row(parent,text,buttons=[]){const r=document.createElement('div');r.className='item';const s=document.createElement('span');s.textContent=text;r.append(s);for(const [label,fn] of buttons){const b=document.createElement('button');b.textContent=label;b.onclick=async()=>{try{await fn();}catch(e){error(e);}};r.append(b);}parent.append(r);}
function msg(text){const p=document.createElement('div');p.className='message';p.textContent=text;$('chat').append(p);}
function renderSources(sources){if(!Array.isArray(sources))return;for(const source of sources.slice(0,3)){try{const u=new URL(source.url);if(u.protocol!=='https:'||u.username||u.password)continue;const a=document.createElement('a');a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';a.textContent=String(source.title).slice(0,180);const d=document.createElement('div');d.append(a);$('chat').append(d);}catch{}}}
function clear(id){$(id).replaceChildren();}
function saveNative(bytes){lastNative=bytes||null;$('speakerPlay').disabled=!lastNative;}
function stopAudio(){playbackGeneration++;conversation?.player?.stop();if(localUtterance){localUtterance=null;clearTimeout(localSpeechTimer);localSpeechTimer=null;window.speechSynthesis?.cancel();}if(audio){audio.pause();audio=null;}if(audioUrl){URL.revokeObjectURL(audioUrl);audioUrl=null;}if(playbackDone){const done=playbackDone;playbackDone=null;done();}}
async function speak(text,native){if(!config.tts&&!native)return;stopAudio();const generation=playbackGeneration;const blob=native?new Blob([Uint8Array.from(atob(native),c=>c.charCodeAt(0))],{type:"audio/wav"}):await call('/v1/voice/speak','POST',{text});if(generation!==playbackGeneration)return;audioUrl=URL.createObjectURL(blob);audio=new Audio(audioUrl);const ended=new Promise(resolve=>{playbackDone=resolve;audio.onended=stopAudio;audio.onerror=stopAudio;});try{await audio.play();await ended;}catch(e){stopAudio();throw e;}}
// Private deterministic answers must not be sent to the cloud speech endpoint.
async function speakAnswer(answer){
 if(answer.provider!=='local'&&(config.tts||answer.audio_wav_base64))return speak(answer.text,answer.audio_wav_base64);
 stopAudio();
 const synth=window.speechSynthesis,voice=synth?.getVoices().find(v=>v.localService===true&&/^(he|iw)(-|$)/i.test(v.lang));
 if(!voice||!window.SpeechSynthesisUtterance){$('voiceInfo').textContent='תשובה מקומית: אין קול עברי מקומי זמין; התשובה מוצגת בטקסט.';return;}
 const u=new SpeechSynthesisUtterance(answer.text.slice(0,1500));u.voice=voice;u.lang=voice.lang;localUtterance=u;
 const ended=new Promise(resolve=>{playbackDone=resolve;u.onend=u.onerror=()=>{if(localUtterance===u)stopAudio();};});
 try{localSpeechTimer=setTimeout(()=>{if(localUtterance===u)stopAudio();},60000);synth.speak(u);await ended;}catch(e){stopAudio();throw e;}
}
async function refresh(){
  const [usage,devices,tasks,memories,reminders,shopping,rules,setup]=await Promise.all([config.admin?call('/v1/usage'):Promise.resolve({attempts:[]}),config.home_access?call('/v1/home'):Promise.resolve([]),call('/v1/tasks'),call('/v1/memories'),call('/v1/reminders'),call('/v1/shopping'),call('/v1/event-rules'),config.admin?call('/v1/setup'):Promise.resolve(null)]);
  for(const id of ['usage','devices','tasks','memories','reminders','shopping','eventRules'])clear(id);
  clear('setupStatus');
  if(setup){const names={home_configured:'בית חכם',model_configured:'מודל',speech_input_configured:'מיקרופון',speaker_configured:'HomePod',public_briefing_configured:'תדריך קולי',local_search_configured:'חיפוש אינטרנט',assist_peer_configured:'Assist'};
  for(const [key,name] of Object.entries(names))row($('setupStatus'),name+' · '+(setup[key]?'מוגדר, טרם אומת':'לא הוגדר'));
  const services={calendar:'יומן',music:'מוזיקה',reminders:'תזכורות Apple',mail:'מייל',mobile_push:'הודעות לנייד',presence:'נוכחות',traffic:'נסיעה'};
  for(const p of setup.profiles.filter(p=>!p.shared))row($('setupStatus'),p.label+' · '+Object.entries(services).filter(([k])=>p[k]).map(([,v])=>v).join(', ')+' (חיבורים מוגדרים)');}
  for(const p of usage.providers||config.providers)row($('usage'),p.name+' · '+p.attempts_today+' ניסיונות היום · '+(p.local_daily_limit===null?'ללא מכסה יומית מקומית':'מכסה מקומית '+p.local_daily_limit)+' · '+(p.availability||'')+(p.next_retry_at?' · בדיקה מחדש '+new Date(p.next_retry_at).toLocaleTimeString('he-IL'):''));
  for(const a of usage.attempts)row($('usage'),a.provider+' · '+a.status+' · '+a.count+' בקשות'+(a.average_ms!=null?' · ממוצע '+a.average_ms+' ms':'')+(a.input_tokens!=null?' · '+a.input_tokens+' קלט / '+(a.output_tokens??0)+' פלט':''));
  if(config.admin&&usage.monthly?.length){row($('usage'),'החודש (UTC): '+usage.monthly.reduce((n,a)=>n+a.count,0)+' ניסיונות · '+usage.monthly.filter(a=>a.status==='success').reduce((n,a)=>n+a.count,0)+' הצליחו');}
  for(const d of devices)row($('devices'),d.label+' · '+(d.state_label||d.state),(d.available===false?[]:d.commands).map(a=>[labels[a]||a,async()=>{let r=await call('/v1/home/command','POST',{entity:d.id,action:a});if(r.status==='confirmation_required'){if(!confirm('לאשר '+(labels[a]||a)+' של '+d.label+'?'))return;r=await call('/v1/home/confirm','POST',{confirmation:r.confirmation});}if(r.status!=='verified')throw new Error('הפעולה לא אומתה');await refresh();}]));
  for(const rule of rules)row($('eventRules'),rule.description+' · '+(rule.enabled?'פעיל':'הסתיים')+(rule.result==='unverified'?' · תוצאה לא אומתה':''),[['מחיקה',async()=>{if(!confirm('למחוק את הכלל?'))return;await call('/v1/event-rules/'+rule.id,'DELETE');await refresh();}]]);
  for(const t of tasks)row($('tasks'),(t.done?'✓ ':'')+t.text,[[t.done?'פתיחה':'בוצע',async()=>{await call('/v1/tasks/'+t.id,'PATCH',{done:!t.done});await refresh();}],['מחיקה',async()=>{await call('/v1/tasks/'+t.id,'DELETE');await refresh();}]]);
  for(const item of shopping)row($('shopping'),(item.done?'✓ ':'')+item.text,[[item.done?'החזרה לרשימה':'נקנה',async()=>{await call('/v1/shopping/'+item.id,'PATCH',{done:!item.done});await refresh();}],['מחיקה',async()=>{await call('/v1/shopping/'+item.id,'DELETE');await refresh();}]]);
  for(const m of memories)row($('memories'),m.label+': '+m.content,[['עריכה',()=>{$('memoryLabel').value=m.label;$('memoryText').value=m.content;}],['מחיקה',async()=>{await call('/v1/memories/'+m.id,'DELETE');await refresh();}]]);
  for(const r of reminders)row($('reminders'),(r.kind==='timer'?'טיימר: ':'')+r.text+' · '+new Date(r.due).toLocaleString('he-IL')+(r.repeat_days===1?' · כל יום':r.repeat_days===7?' · כל שבוע':'')+(r.ack?' · בוצע':''),[['מחיקה',async()=>{await call('/v1/reminders/'+r.id,'DELETE');await refresh();}]]);
}
async function due(){const [items,notes]=await Promise.all([call('/v1/reminders/due'),call('/v1/notifications')]);clear('due');clear('notifications');for(const r of items)row($('due'),'🔔 '+r.text,[['אישור',async()=>{await call('/v1/reminders/'+r.id+'/ack','POST');await due();await refresh();}]]);for(const n of notes)row($('notifications'),n.text,[['סגירה',async()=>{await call('/v1/notifications/'+n.id+'/dismiss','POST');await due();}]]);}
click('connect',async()=>{token=$('token').value;config=await call('/v1/status');$('token').value='';$('login').hidden=true;$('app').hidden=false;$('mode').textContent=config.profile+' · '+(config.mode==='simulation'?'סימולציה':'מודל מחובר');$('usageCard').hidden=!config.admin;$('pairPartner').hidden=!config.partner_pairing;$('pairShared').hidden=!config.shared_pairing;$('speakerControls').hidden=!config.speaker_enabled;$('homeCard').hidden=!config.home_access;$('calendarCard').hidden=!config.calendar_enabled;$('calendarWrite').hidden=!config.calendar_writes;const prefs=await call('/v1/preferences');$('tone').value=prefs.tone;$('learning').checked=prefs.learning;$('status').textContent=(config.home_simulated?'הבית החכם מדומה. ':'בית חכם מחובר. ')+'מכסות מקומיות בלבד.';$('mic').disabled=!config.stt||!micAvailable();$('continuous').disabled=$('mic').disabled||!(config.tts||config.native_voice)||!(window.AudioContext||window.webkitAudioContext);$('voiceInfo').textContent=!window.isSecureContext?'המיקרופון דורש חיבור HTTPS מהימן. השתמש ב־Home Assistant דרך כתובת HTTPS פרטית, או ב־Assist.':config.stt&&!micAvailable()?'המיקרופון אינו זמין בדפדפן הזה.':config.stt?(config.stt_pcm?'הקלטה עד 12 שניות דרך שער אטלס.':'הקלטה עד 30 שניות; האודיו נשלח לספק שהוגדר.'):'זיהוי קולי לא מוגדר; ניתן להקליד.';await refresh();await due();clearInterval(poll);poll=setInterval(()=>due().catch(error),3000);});
async function transcribeBlob(blob){
 if(!config.stt_pcm)return call('/v1/voice/transcribe','POST',blob,blob.type);
 const AC=window.AudioContext||window.webkitAudioContext,ctx=new AC();
 try{
  const decoded=await ctx.decodeAudioData(await blob.arrayBuffer());
  const samples=Math.floor(decoded.duration*16000);
  if(samples>192000)throw new Error('ההקלטה ארוכה מדי; נסה משפט קצר יותר');
  if(samples<8000)throw new Error('ההקלטה קצרה מדי');
  const bytes=new Uint8Array(samples*2),view=new DataView(bytes.buffer),channels=Array.from({length:decoded.numberOfChannels},(_,i)=>decoded.getChannelData(i));
  for(let i=0;i<samples;i++){const pos=Math.min(decoded.length-1,Math.floor(i*decoded.sampleRate/16000));let sample=0;for(const c of channels)sample+=c[pos]/channels.length;view.setInt16(i*2,Math.round(Math.max(-1,Math.min(1,sample))*32767),true);}
  const wav=pcmWav([bytes],16000);
  return call('/v1/voice/transcribe','POST',wav,'audio/wav');
 }finally{ctx.close().catch(()=>{});}
}
async function sendText(text,active=()=>true,voiceTurn=false){
 if(!text.trim()||busy)return;saveNative(null);busy=true;$('send').disabled=true;
 try{msg('אתה: '+text);$('message').value='';const r=await call('/v1/chat','POST',{text,use_memory:$('useMemory').checked,voice_response:true});if(!active())return;msg((config.assistant_name||'אטלס')+': '+r.text);if(r.audio_wav_base64)saveNative(Uint8Array.from(atob(r.audio_wav_base64),c=>c.charCodeAt(0)));
 renderSources(r.sources);
 // Start playback immediately; unrelated dashboard polling must not delay speech.
 if(active()){const playback=speakAnswer(r);refresh().catch(error);if(voiceTurn)playback.catch(error);else await playback;}else refresh().catch(error);}finally{busy=false;$('send').disabled=false;}
}
click('send',()=>sendText($('message').value.trim()));
click('clearContext',async()=>{if(busy||conversation)throw new Error('סיים קודם את השיחה הפעילה');await call('/v1/context','DELETE');session=newSession();clear('chat');stopAudio();saveNative(null);});
click('saveTone',async()=>{await call('/v1/preferences','PUT',{tone:$('tone').value,learning:$('learning').checked});$('voiceInfo').textContent='סגנון התשובות נשמר.';});
click('refresh',refresh);
click('speakerPlay',async()=>{if(!lastNative||!config.speaker_enabled)return;stopAudio();await call('/v1/speaker/play','POST',lastNative,'audio/wav');$('voiceInfo').textContent='בקשת השמעה נשלחה ל־HomePod; בדוק שנשמע.';});
click('speakerStop',async()=>{await call('/v1/speaker/stop','POST');$('voiceInfo').textContent='בקשת עצירה נשלחה ל־HomePod.';});
click('exportUsage',async()=>{const r=await fetch(endpoint('/v1/usage/export'),{headers:{Authorization:'Bearer '+token}});if(!r.ok)throw new Error('הייצוא נכשל');const url=URL.createObjectURL(await r.blob());const a=document.createElement('a');a.href=url;a.download='atlas-usage.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);});
click('addTask',async()=>{await call('/v1/tasks','POST',{text:$('taskText').value});$('taskText').value='';await refresh();});
click('addShopping',async()=>{await call('/v1/shopping','POST',{text:$('shoppingText').value});$('shoppingText').value='';await refresh();});
click('addReminder',async()=>{const due=new Date($('reminderWhen').value);if(!Number.isFinite(due.valueOf()))throw new Error('בחר מועד');await call('/v1/reminders','POST',{text:$('reminderText').value,due:due.toISOString(),repeat_days:Number($('repeat').value)});$('reminderText').value='';await refresh();});
click('addMemory',async()=>{await call('/v1/memories','POST',{label:$('memoryLabel').value,content:$('memoryText').value});$('memoryLabel').value='';$('memoryText').value='';await refresh();});
click('mute',()=>{stopAudio();if(conversation)cancelVoiceTurn(conversation);});
click('mic',async()=>{stopAudio();stream=await navigator.mediaDevices.getUserMedia({audio:true});try{recorder=new MediaRecorder(stream);chunks=[];recorder.ondataavailable=e=>chunks.push(e.data);recorder.onstop=async()=>{clearTimeout(timer);stream.getTracks().forEach(t=>t.stop());$('mic').disabled=true;$('stop').disabled=true;try{const blob=new Blob(chunks,{type:recorder.mimeType||'audio/webm'});chunks=[];const r=await transcribeBlob(blob);$('message').value=r.text;}catch(e){error(e);}finally{$('mic').disabled=false;}};recorder.start();$('mic').disabled=true;$('stop').disabled=false;timer=setTimeout(()=>{if(recorder.state==='recording')recorder.stop();},config.stt_pcm?12000:30000);}catch(e){stream.getTracks().forEach(t=>t.stop());throw e;}});
click('stop',()=>{if(recorder?.state==='recording')recorder.stop();});

// One request per turn; superseding speech cancels its HTTP stream and queued sound.
async function streamVoice(c,text){
 if(!text||!c.active)return;
 const generation=++c.generation,controller=new AbortController();c.request=controller;
 const current=()=>c.active&&conversation===c&&c.generation===generation&&!controller.signal.aborted;
 let heard=false,finished=false,parts=[],size=0;saveNative(null);
 msg('אתה: '+text);$('voiceInfo').textContent='מכין תשובה...';
 try{
  const res=await fetch(endpoint('/v1/chat/stream'),{method:'POST',headers:{Authorization:'Bearer '+token,'X-Atlas-Session':session,'Content-Type':'application/json'},signal:controller.signal,body:JSON.stringify({text,use_memory:$('useMemory').checked,voice_response:true})});
  if(!res.ok||!res.body)throw new Error('לא ניתן לפתוח שיחה קולית');
  const reader=res.body.getReader(),decoder=new TextDecoder();let pending='';
  const apply=async line=>{
   if(!current()||!line)return;
   const e=JSON.parse(line);
   if(e.type==='audio'){
    if(finished)throw new Error('Invalid audio stream');
    const pcm=Uint8Array.from(atob(e.pcm),v=>v.charCodeAt(0));c.player.push(pcm);heard=true;size+=pcm.length;if(size<=1950000)parts.push(pcm);else parts=[];
    $('voiceInfo').textContent='מדבר — אפשר לקטוע בכל רגע.';
   }else if(e.type==='final'){
    if(finished)throw new Error('Duplicate voice response');finished=true;
    msg((config.assistant_name||'אטלס')+': '+e.answer.text);renderSources(e.answer.sources);if(parts.length&&size<=1950000)saveNative(pcmWav(parts));
    if(!heard&&current())speakAnswer(e.answer).catch(error);
    refresh().catch(error);
   }else if(e.type==='error'){throw new Error('התשובה הקולית הופסקה');}
  };
  try{
   while(current()){
    const {done,value}=await reader.read();
    if(done)break;
    pending+=decoder.decode(value,{stream:true});
    if(pending.length>2_000_000)throw new Error('Voice stream too large');
    const lines=pending.split('\n');pending=lines.pop();
    for(const line of lines)await apply(line);
   }
   if(current()){pending+=decoder.decode();if(pending.trim())await apply(pending);if(!finished)throw new Error('תשובה קולית לא הושלמה');}
  }finally{await reader.cancel().catch(()=>{});}
 }catch(e){if(current()){c.player.stop();throw e;}}
 finally{if(current()){c.request=null;c.lastActivity=performance.now();$('voiceInfo').textContent='מקשיב למשפט הבא...';}}
}
// Foreground voice prototype with local VAD and playback interruption.
function cancelVoiceTurn(c){c.generation++;c.request?.abort();c.request=null;c.player.stop();stopAudio();}
function endConversation(){
 const c=conversation;conversation=null;
 if(c)cancelVoiceTurn(c);session=newSession();
 if(c){c.active=false;clearInterval(c.tick);clearTimeout(c.limit);if(c.rec?.state==='recording'){c.discard=true;c.rec.stop();}c.stream.getTracks().forEach(t=>t.stop());c.ctx.close().catch(()=>{});}
 stopAudio();$('endContinuous').disabled=true;$('continuous').disabled=!micAvailable()||!config?.stt||!(config?.tts||config?.native_voice);$('mic').disabled=!micAvailable()||!config?.stt;
 $('voiceInfo').textContent='שיחה רציפה הסתיימה. המיקרופון סגור.';
}
async function startConversation(){
 if(conversation||busy||recorder?.state==='recording')return;
 if(!config?.stt||!(config?.tts||config?.native_voice))throw new Error('זיהוי דיבור וקול חייבים להיות מופעלים');
 $('continuous').disabled=true;$('mic').disabled=true;
 let ctx,media;
 try{
  media=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
  if(document.hidden)throw new Error('יש להישאר במסך בזמן השיחה');
  ctx=new (window.AudioContext||window.webkitAudioContext)();await ctx.resume();
  const analyzer=ctx.createAnalyser();analyzer.fftSize=1024;ctx.createMediaStreamSource(media).connect(analyzer);
  session=newSession();
  const c={active:true,ctx,stream:media,analyzer,detector:new TurnDetector({maxMs:config.stt_pcm?11000:20000}),player:new PCMPlayer(ctx),rec:null,discard:false,waiting:false,generation:0,request:null,lastActivity:performance.now()};
  conversation=c;$('continuous').disabled=true;$('mic').disabled=true;$('endContinuous').disabled=false;$('voiceInfo').textContent='מקשיב — לאחר שתיקה אשלח את המשפט ואשמיע תשובה.';
  const data=new Float32Array(analyzer.fftSize);
  c.tick=setInterval(()=>{
   if(!c.active||c.waiting||busy)return;
   if(!c.rec&&!c.request&&!audio&&!localUtterance&&!c.player.playing){if(performance.now()-c.lastActivity>25000){endConversation();return;}}else c.lastActivity=performance.now();
   analyzer.getFloatTimeDomainData(data);let power=0;for(const x of data)power+=x*x;
   const event=c.detector.sample(Math.sqrt(power/data.length),performance.now());
   if(event==='start'){
    cancelVoiceTurn(c);c.lastActivity=performance.now();
    try{c.rec=new MediaRecorder(media);const parts=[];c.discard=false;
     c.rec.ondataavailable=e=>{if(e.data.size)parts.push(e.data);};
     c.rec.onstop=async()=>{
      if(!c.active||c.discard){c.rec=null;c.waiting=false;return;}
      c.waiting=true;try{
       $('voiceInfo').textContent='מעבד משפט...';const blob=new Blob(parts,{type:c.rec.mimeType||'audio/webm'});
       if(blob.size>2000000)throw new Error('ההקלטה גדולה מדי');
       const r=await transcribeBlob(blob);
       if(c.active&&r.text){
        const q=r.text.trim();
        if(/^(סיים שיחה|סיום שיחה|להתראות)[.!? ]*$/.test(q)){endConversation();return;}
        if(!/^(עצור|תעצור|שקט|רגע)[.!? ]*$/.test(q))streamVoice(c,q).catch(e=>{if(c.active&&e.name!=='AbortError')error(e);});
       }
      }catch(e){if(c.active){error(e);endConversation();}}finally{c.rec=null;c.waiting=false;c.detector.reset();c.lastActivity=performance.now();if(c.active&&!c.request)$('voiceInfo').textContent='מקשיב למשפט הבא...';}
     };c.rec.start();
    }catch(e){error(e);endConversation();}
   }else if((event==='end'||event==='discard')&&c.rec?.state==='recording'){
    c.discard=event==='discard';c.waiting=true;c.rec.stop();
   }
  },50);
  c.limit=setTimeout(endConversation,5*60*1000);
 }catch(e){if(media)media.getTracks().forEach(t=>t.stop());if(ctx)ctx.close().catch(()=>{});$('continuous').disabled=false;$('mic').disabled=false;throw e;}
}
click('continuous',startConversation);click('endContinuous',endConversation);
document.addEventListener('visibilitychange',()=>{if(document.hidden&&conversation)endConversation();});
window.addEventListener('pagehide',()=>{if(conversation)endConversation();});

async function readCalendar(day){const v=await call('/v1/calendar?day='+day);clear('agenda');for(const e of v.events)row($('agenda'),e.title+' · '+(e.start.length===10?e.start+' · כל היום':new Date(e.start).toLocaleString('he-IL')));if(!v.events.length)row($('agenda'),'אין אירועים');if(v.truncated)row($('agenda'),'יש אירועים נוספים.');}
click('calendarToday',()=>readCalendar('today'));click('calendarTomorrow',()=>readCalendar('tomorrow'));click('calendarWeek',()=>readCalendar('week'));
click('eventPrepare',async()=>{const start=new Date($('eventStart').value),end=new Date($('eventEnd').value);if(!Number.isFinite(+start)||!Number.isFinite(+end))throw new Error('בחר תאריכים ושעות');const v=await call('/v1/calendar/prepare','POST',{title:$('eventTitle').value,start:start.toISOString(),end:end.toISOString()});if(!confirm('ליצור אירוע ביומן המוגדר?\n'+v.title+'\n'+new Date(v.start).toLocaleString('he-IL')+' – '+new Date(v.end).toLocaleString('he-IL')))return;try{await call('/v1/calendar/confirm','POST',{confirmation:v.confirmation});$('eventStatus').textContent='הבקשה נשלחה ליומן. בדוק שהאירוע מופיע.';}catch(e){$('eventStatus').textContent='לא ניתן לאמת את התוצאה. בדוק ביומן לפני ניסיון נוסף.';throw e;}});

click('pairPartner',async()=>{if(!confirm('להציג מפתח אישי? מסור אותו רק לבן או בת הזוג.'))return;const p=await call('/v1/household/pairing');window.prompt('העתק את המפתח של '+p.label+' למכשיר האישי. אין לשתף בצ׳אט.',p.token);});

click('pairShared',async()=>{if(!confirm('להציג מפתח מוגבל לרמקול המשותף?'))return;const p=await call('/v1/household/pairing?kind=shared');window.prompt('העתק למכשיר הרמקול בלבד.',p.token);});
