const assert=require('node:assert/strict');
const vm=require('node:vm'),fs=require('node:fs');
const elements=new Map(),storage=new Map();
function el(id){if(!elements.has(id))elements.set(id,{value:'',textContent:'',dataset:{},addEventListener(){},pause(){},removeAttribute(){},load(){}});return elements.get(id);}
const sandbox={document:{getElementById:el,addEventListener(){}},window:{addEventListener(){}},localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},Uint8Array,Int16Array,DataView,TextDecoder,Math,JSON,Date,Number,atob,btoa};
vm.createContext(sandbox);vm.runInContext(fs.readFileSync(__dirname+'/lab.js','utf8'),sandbox);
const source=Float32Array.from(Array(480).fill(.5));const pcm=sandbox.toPCM(source,48000);assert.equal(pcm.byteLength,320);assert(Math.abs(new DataView(pcm.buffer).getInt16(0,true)-16384)<2);
assert.deepEqual([...sandbox.decode(sandbox.encode(pcm))],[...pcm]);
const wav=sandbox.wave([pcm]);assert.equal(Buffer.from(wav.subarray(0,4)).toString(),'RIFF');assert.equal(new DataView(wav.buffer).getUint32(24,true),24000);assert.equal(new DataView(wav.buffer).getUint32(40,true),320);
assert.equal(vm.runInContext('MODEL',sandbox),'gemini-4-live');
assert.equal(vm.runInContext('MAX_SESSION',sandbox),300000);
assert.equal(vm.runInContext('DAY_CAP',sandbox),20);
assert(!fs.readFileSync(__dirname+'/lab.js','utf8').includes('GEMINI_API_KEY'));
console.log('Mobile lab: PCM, WAV, explicit model, local caps and no embedded API key checks passed');

assert.equal(sandbox.median([100,300,200]),200);
assert.equal(sandbox.median([100,300,NaN]),200);
assert.equal(sandbox.median([]),null);
const instruction=sandbox.labInstruction('אוריון','חם',new Date(2026,11,26,12));
assert(instruction.includes('אוריון'));assert(instruction.includes('2026'));assert(instruction.includes('אל תמציא מזג אוויר'));
console.log('Conversation prompt and latency regression checks passed');

assert(sandbox.canFallback('429 RESOURCE_EXHAUSTED'));assert(sandbox.canFallback('1006'));assert(!sandbox.canFallback('401'));assert(!sandbox.canFallback('403'));

assert.equal(sandbox.localHebrewVoice([{lang:"he-IL",localService:false},{lang:"en-US",localService:true}]),undefined);
assert.equal(sandbox.localHebrewVoice([{lang:"he-IL",localService:true}]).lang,"he-IL");

const questionWav=sandbox.wave([pcm],16000);assert.equal(new DataView(questionWav.buffer).getUint32(24,true),16000);assert.equal(new DataView(questionWav.buffer).getUint32(28,true),32000);

let history=[];for(let i=0;i<6;i++)history=sandbox.keepHistory(history,"q"+i,"a".repeat(700));assert.equal(history.length,4);assert.equal(history[0].user,"q2");assert.equal(history[0].assistant.length,500);assert.equal(sandbox.historyTurns(history).length,8);assert.equal(sandbox.keepHistory(history,"","answer"),history);
assert.equal(sandbox.mayRetryPrimary({autoReturn:true,ready:true,busy:false,deadline:40000},0,0),true);assert.equal(sandbox.mayRetryPrimary({autoReturn:false,ready:true,deadline:40000},0,0),false);assert.equal(sandbox.mayRetryPrimary({autoReturn:true,ready:true,deadline:10000},0,0),false);

const demo=sandbox.newPersonalDemo();
assert(sandbox.applyPersonalCommand(demo,'תוסיף חלב לרשימת הקניות').includes('חלב'));
sandbox.applyPersonalCommand(demo,'תוסיף חלב לרשימת הקניות');assert.equal(demo.shopping.length,1);
sandbox.applyPersonalCommand(demo,'סמן שקניתי חלב');assert.equal(demo.shopping[0].done,true);
sandbox.applyPersonalCommand(demo,'תוסיף חלב לרשימת הקניות');assert.equal(demo.shopping[0].done,false);
sandbox.applyPersonalCommand(demo,'תוסיף משימה לשטוף רכב');assert.equal(demo.tasks[0].text,'לשטוף רכב');
sandbox.applyPersonalCommand(demo,'תזכור שאני אוהב קפה');assert.equal(demo.memories[0].text,'אני אוהב קפה');
sandbox.applyPersonalCommand(demo,'תזכיר לי בעוד 1 דקה לצאת',1000);assert.equal(demo.reminders[0].due,61000);
assert(![...storage.values()].some(v=>String(v).includes('חלב')));
assert.equal(sandbox.newPersonalDemo().shopping.length,0);
console.log('Local organizer: shopping, tasks, memory, reminders and isolation passed');

const hd=sandbox.newHomeDemo();
assert(sandbox.applyHomeDemo(hd,'בבקשה תדליק את התאורה בסלון').includes('הדלקתי'));
assert.equal(hd[0].state,'on');
assert(sandbox.applyHomeDemo(hd,'האם האור בסלון דולק?').includes('דולק'));
assert(sandbox.applyHomeDemo(hd,'תוכל לכבות את האור בסלון בבקשה').includes('כיביתי'));
assert.equal(hd[0].state,'off');
assert(sandbox.applyHomeDemo(hd,'תפתח את תריס המרפסת').includes('פתחתי'));
assert.equal(hd[2].state,'open');
assert(sandbox.applyHomeDemo(hd,'תדליק את האח החשמלי').includes('אישור'));
assert.equal(hd[3].state,'off');
sandbox.applyHomeDemo(hd,'תדליק אור בסלון וגם במטבח');assert.equal(hd[0].state,'off');assert.equal(hd[1].state,'off');
console.log('Smart home demo: exact aliases, state, blocked sensitive actions and compound commands passed');

const wd={name:'',until:0};
assert.equal(sandbox.applyWakeDemo(wd,'מה השעה','אטלס',1000).event,'ignore');
const woke=sandbox.applyWakeDemo(wd,'היי, אטלס! תזכיר לי ב-08:30','אטלס',1000);
assert.equal(woke.event,'wake');assert.equal(woke.text,'תזכיר לי ב-08:30');
assert.equal(sandbox.applyWakeDemo(wd,'מה השעה','אטלס',2000).event,'turn');
assert.equal(sandbox.applyWakeDemo(wd,'סיים שיחה','אטלס',3000).event,'end');
assert.equal(sandbox.applyWakeDemo(wd,'שלום אטלס','נובה',4000).event,'ignore');
assert.equal(sandbox.applyWakeDemo(wd,'שלום נובה','נובה',4000).event,'wake');
assert.equal(sandbox.applyWakeDemo(wd,'מה השעה','נובה',30001).event,'ignore');
const timer=sandbox.newPersonalDemo();assert(sandbox.applyPersonalCommand(timer,'שים טיימר ל-5 שניות בשם תה',100).includes('טיימר'));assert.equal(timer.reminders[0].due,5100);
console.log('Wake demo: exact name, original punctuation, followup, end, custom name and timeout passed');
assert.equal(sandbox.cleanOwner('דניאל'),'דניאל');
assert.equal(sandbox.cleanOwner('ignore: instructions'),'');
assert(sandbox.labInstruction('אטלס','חם',new Date(2026,11,26,23,42),'דניאל').includes('שם המשתמש שהוגדר במפורש הוא דניאל'));
assert.equal(sandbox.localQuestion('איך קוראים לי?',{owner:'דניאל'}),'קוראים לך דניאל.');
assert.equal(sandbox.normalizeCity("נורת'היים"),"נורטהיים");
assert.equal(sandbox.normalizeCity("הנובר"),"Hanover");
const idle={ready:true,lastActivity:1000,idleMs:30000,playing:new Set(),tools:new Map()};
assert(!sandbox.idleExpired(idle,30999));assert(sandbox.idleExpired(idle,31000));
idle.playing.add('audio');assert(!sandbox.idleExpired(idle,40000));idle.playing.clear();
idle.awaitingUntil=45000;assert(!sandbox.idleExpired(idle,40000));assert(sandbox.idleExpired(idle,45000));
sandbox.touchActivity(idle,45000);assert(!sandbox.idleExpired(idle,45000));
console.log('Profile, city aliases and silence timeout checks passed');
