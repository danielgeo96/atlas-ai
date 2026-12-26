'use strict';
const $=id=>document.getElementById(id);
const session=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');
let token='', config=null, recorder=null, stream=null, timer=null, audio=null, audioUrl=null, poll=null, chunks=[];
const labels={on:'הדלקה',off:'כיבוי',open:'פתיחה',close:'סגירה'};
function error(e){$('error').textContent=e?.message||'אירעה שגיאה';}
async function call(path,method='GET',body=null,format='application/json'){
  const opt={method,headers:{Authorization:'Bearer '+token,'X-Atlas-Session':session}};
  if(body!==null){opt.headers['Content-Type']=format;opt.body=format==='application/json'?JSON.stringify(body):body;}
  const res=await fetch(path,opt);
  if(!res.ok) throw new Error('הפעולה לא הצליחה ('+res.status+')');
  return path.endsWith('/speak')?res.blob():res.json();
}
function click(id,fn){$(id).onclick=async()=>{try{$('error').textContent='';await fn();}catch(e){error(e);}};}
function row(parent,text,buttons=[]){const r=document.createElement('div');r.className='item';const s=document.createElement('span');s.textContent=text;r.append(s);for(const [label,fn] of buttons){const b=document.createElement('button');b.textContent=label;b.onclick=async()=>{try{await fn();}catch(e){error(e);}};r.append(b);}parent.append(r);}
function msg(text){const p=document.createElement('div');p.className='message';p.textContent=text;$('chat').append(p);}
function clear(id){$(id).replaceChildren();}
function stopAudio(){if(audio){audio.pause();audio=null;}if(audioUrl){URL.revokeObjectURL(audioUrl);audioUrl=null;}}
async function speak(text){if(!config.tts)return;stopAudio();const blob=await call('/v1/voice/speak','POST',{text});audioUrl=URL.createObjectURL(blob);audio=new Audio(audioUrl);audio.onended=stopAudio;await audio.play();}
async function refresh(){
  const [usage,devices,tasks,memories,reminders]=await Promise.all(['/v1/usage','/v1/home','/v1/tasks','/v1/memories','/v1/reminders'].map(p=>call(p)));
  for(const id of ['usage','devices','tasks','memories','reminders'])clear(id);
  for(const p of config.providers)row($('usage'),p.name+' · מכסה מקומית '+p.local_daily_limit);
  for(const a of usage.attempts)row($('usage'),a.provider+' · '+a.status+' · '+a.count+' בקשות'+(a.input_tokens!=null?' · '+a.input_tokens+' קלט / '+(a.output_tokens??0)+' פלט':''));
  for(const d of devices)row($('devices'),d.label+' · '+d.state,d.commands.map(a=>[labels[a]||a,async()=>{let r=await call('/v1/home/command','POST',{entity:d.id,action:a});if(r.status==='confirmation_required'){if(!confirm('לאשר '+(labels[a]||a)+' של '+d.label+'?'))return;r=await call('/v1/home/confirm','POST',{confirmation:r.confirmation});}if(r.status!=='verified')throw new Error('הפעולה לא אומתה');await refresh();}]));
  for(const t of tasks)row($('tasks'),(t.done?'✓ ':'')+t.text,[[t.done?'פתיחה':'בוצע',async()=>{await call('/v1/tasks/'+t.id,'PATCH',{done:!t.done});await refresh();}],['מחיקה',async()=>{await call('/v1/tasks/'+t.id,'DELETE');await refresh();}]]);
  for(const m of memories)row($('memories'),m.label+': '+m.content,[['עריכה',()=>{$('memoryLabel').value=m.label;$('memoryText').value=m.content;}],['מחיקה',async()=>{await call('/v1/memories/'+m.id,'DELETE');await refresh();}]]);
  for(const r of reminders)row($('reminders'),r.text+' · '+new Date(r.due).toLocaleString('he-IL')+(r.ack?' · בוצע':''),[['מחיקה',async()=>{await call('/v1/reminders/'+r.id,'DELETE');await refresh();}]]);
}
async function due(){const items=await call('/v1/reminders/due');clear('due');for(const r of items)row($('due'),'🔔 '+r.text,[['אישור',async()=>{await call('/v1/reminders/'+r.id+'/ack','POST');await due();await refresh();}]]);}
click('connect',async()=>{token=$('token').value;config=await call('/v1/status');$('token').value='';$('login').hidden=true;$('app').hidden=false;$('mode').textContent=config.mode==='simulation'?'סימולציה':'מודל מחובר';$('status').textContent=(config.home_simulated?'הבית החכם מדומה. ':'בית חכם מחובר. ')+'מכסות מקומיות בלבד.';$('mic').disabled=!config.stt||!navigator.mediaDevices||!window.MediaRecorder;$('voiceInfo').textContent=config.stt?'הקלטה עד 30 שניות; האודיו נשלח לספק שהוגדר.':'זיהוי קולי לא מוגדר; ניתן להקליד.';await refresh();await due();clearInterval(poll);poll=setInterval(()=>due().catch(error),3000);});
click('send',async()=>{const text=$('message').value.trim();if(!text)return;$('send').disabled=true;try{msg('אתה: '+text);$('message').value='';const r=await call('/v1/chat','POST',{text,use_memory:$('useMemory').checked});msg('Atlas: '+r.text);await refresh();await speak(r.text);}finally{$('send').disabled=false;}});
click('refresh',refresh);
click('exportUsage',async()=>{const r=await fetch('/v1/usage/export',{headers:{Authorization:'Bearer '+token}});if(!r.ok)throw new Error('הייצוא נכשל');const url=URL.createObjectURL(await r.blob());const a=document.createElement('a');a.href=url;a.download='atlas-usage.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);});
click('addTask',async()=>{await call('/v1/tasks','POST',{text:$('taskText').value});$('taskText').value='';await refresh();});
click('addReminder',async()=>{const due=new Date($('reminderWhen').value);if(!Number.isFinite(due.valueOf()))throw new Error('בחר מועד');await call('/v1/reminders','POST',{text:$('reminderText').value,due:due.toISOString(),repeat_days:Number($('repeat').value)});$('reminderText').value='';await refresh();});
click('addMemory',async()=>{await call('/v1/memories','POST',{label:$('memoryLabel').value,content:$('memoryText').value});$('memoryLabel').value='';$('memoryText').value='';await refresh();});
click('mute',stopAudio);
click('mic',async()=>{stopAudio();stream=await navigator.mediaDevices.getUserMedia({audio:true});try{recorder=new MediaRecorder(stream);chunks=[];recorder.ondataavailable=e=>chunks.push(e.data);recorder.onstop=async()=>{clearTimeout(timer);stream.getTracks().forEach(t=>t.stop());$('mic').disabled=true;$('stop').disabled=true;try{const blob=new Blob(chunks,{type:recorder.mimeType||'audio/webm'});chunks=[];const r=await call('/v1/voice/transcribe','POST',blob,blob.type);$('message').value=r.text;}catch(e){error(e);}finally{$('mic').disabled=false;}};recorder.start();$('mic').disabled=true;$('stop').disabled=false;timer=setTimeout(()=>{if(recorder.state==='recording')recorder.stop();},30000);}catch(e){stream.getTracks().forEach(t=>t.stop());throw e;}});
click('stop',()=>{if(recorder?.state==='recording')recorder.stop();});
