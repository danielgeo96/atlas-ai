import test from "node:test";
import assert from "node:assert/strict";
import {DatabaseSync} from "node:sqlite";
import {readFileSync} from "node:fs";
import {createHandler} from "./worker.mjs";
const token="private-test-token";
const origin="https://danielgeo96.github.io";
function fixture(){
  const sqlite=new DatabaseSync(":memory:");
  sqlite.exec(readFileSync(new URL("./schema.sql",import.meta.url),"utf8"));
  const db={prepare(sql){return {bind(...args){
    // D1 uses SQLite numbered parameters; Node's sqlite binds them by name.
    let params={};args.forEach((v,i)=>params[String(i+1)]=v);
    const statement=sqlite.prepare(sql);statement.setAllowBareNamedParameters(true);
    return {async first(){return statement.get(params)??null},async run(){return statement.run(params)}};
  }}}};
  const env={ATLAS_ACCESS_TOKEN:token,GEMINI_API_KEY:"fake-gemini",ATLAS_QUOTA_DB:db,ATLAS_FALLBACK_ENABLED:"yes",GROQ_FREE_ONLY_CONFIRMED:"yes",GROQ_API_KEY:"fake-groq",OPENROUTER_FREE_ONLY_CONFIRMED:"yes",OPENROUTER_API_KEY:"fake-router"};
  let now=Date.UTC(2026,11,26,12);
  const req=(path,body,auth=token,from=origin)=>new Request("https://atlas.test"+path,{method:body===undefined?"GET":"POST",headers:{Authorization:"Bearer "+auth,Origin:from,"Content-Type":"application/json"},...(body===undefined?{}:{body:JSON.stringify(body)})});
  return {env,sqlite,req,clock:()=>now,advance:ms=>now+=ms};
}
const result=(text)=>Response.json({choices:[{message:{content:text}}]});
test("legacy token endpoint, origin and authorization, disabled fallback",async()=>{
  const f=fixture();let calls=[];
  const h=createHandler(async(url,o)=>{calls.push([url,o]);return Response.json({name:"temporary"});},f.clock);
  assert.equal((await h(f.req("/",{},"wrong"),f.env)).status,401);
  assert.equal((await h(f.req("/",{},token,"https://evil.test"),f.env)).status,403);
  assert.equal(calls.length,0);
  assert.deepEqual(await (await h(f.req("/",{}),f.env)).json(),{token:"temporary"});
  assert.equal(calls[0][1].headers["x-goog-api-key"],"fake-gemini");
  delete f.env.ATLAS_FALLBACK_ENABLED;
  assert.equal((await h(f.req("/v1/fallback",{text:"hi"}),f.env)).status,503);
  assert.equal(calls.length,1);
});
test("priority, quota retry and failback with real SQLite counter",async()=>{
  const f=fixture();let calls=[],first=true;
  const h=createHandler(async(url,o)=>{calls.push({url,body:JSON.parse(o.body)});if(url.includes("groq")&&first){first=false;return new Response("",{status:429,headers:{"Retry-After":"90"}})}return result(url.includes("groq")?"primary backup":"secondary");},f.clock);
  const ask=async()=>await (await h(f.req("/v1/fallback",{text:"שלום",history:[{user:"first",assistant:"answer"}]}),f.env)).json();
  assert.equal((await ask()).provider,"openrouter");
  assert.equal(calls[1].body.model,"google/gemma-4-26b-a4b-it:free");
  assert.equal(calls[1].body.provider.allow_fallbacks,false);
  assert(!("models" in calls[1].body));
  f.advance(89000);assert.equal((await ask()).provider,"openrouter");
  f.advance(1000);assert.equal((await ask()).provider,"groq");
  const s=await (await h(f.req("/v1/fallback/status"),f.env)).json();
  assert.equal(s.providers[0].attempts,2);assert.equal(s.providers[1].attempts,2);
});
test("daily cap cannot be bypassed by concurrent requests, resets next day",async()=>{
  const f=fixture();delete f.env.OPENROUTER_FREE_ONLY_CONFIRMED;let count=0;
  const h=createHandler(async()=>{count++;return result("ok")},f.clock);
  for(let i=0;i<30;i++){assert.equal((await h(f.req("/v1/fallback",{text:"hi"}),f.env)).status,200)}
  const rs=await Promise.all(Array.from({length:10},()=>h(f.req("/v1/fallback",{text:"hi"}),f.env)));
  assert(rs.every(x=>x.status===503));assert.equal(count,30);
  f.advance(86400000);
  assert.equal((await h(f.req("/v1/fallback",{text:"hi"}),f.env)).status,200);assert.equal(count,31);
});
test("one in-flight request per provider and failed lease safely recovers",async()=>{
  const f=fixture();delete f.env.OPENROUTER_FREE_ONLY_CONFIRMED;let release,started;
  const entered=new Promise(r=>started=r);
  const h=createHandler(async()=>{started();await new Promise(r=>release=r);return result("ok")},f.clock);
  const pending=h(f.req("/v1/fallback",{text:"first"}),f.env);await entered;
  assert.equal((await h(f.req("/v1/fallback",{text:"second"}),f.env)).status,503);
  release();assert.equal((await pending).status,200);
});
test("strict schema and failure are safe; no caller model override or raw errors",async()=>{
  const f=fixture();let calls=0;
  const h=createHandler(async()=>{calls++;return new Response("private-key-in-body",{status:500})},f.clock);
  assert.equal((await h(f.req("/v1/fallback",{text:"hi",model:"paid"}),f.env)).status,400);
  assert.equal((await h(f.req("/v1/fallback",{text:"x".repeat(17000)}),f.env)).status,400);
  assert.equal(calls,0);
  const r=await h(f.req("/v1/fallback",{text:"hi"}),f.env);
  assert.equal(r.status,503);assert(!((await r.text()).includes("private-key")));assert.equal(calls,2);
});
test("quota database failure fails closed",async()=>{
  const f=fixture();f.env.ATLAS_QUOTA_DB={prepare(){throw Error("db failed")}};
  let calls=0;const h=createHandler(async()=>{calls++;return result("bad")},f.clock);
  assert.equal((await h(f.req("/v1/fallback",{text:"hi"}),f.env)).status,503);
  assert.equal(calls,0);
});
test("live weather intent uses only public weather data and separate quota",async()=>{
  const f=fixture();let calls=[];
  const h=createHandler(async(url,opts)=>{
    calls.push({url,opts});
    return Response.json({current:{time:"2026-12-26T14:00",temperature_2m:17.3},daily:{time:["2026-12-26","2026-12-27"],temperature_2m_min:[12,10],temperature_2m_max:[19,18],precipitation_probability_max:[20,70]}});
  },f.clock);
  const response=await h(f.req("/v1/fallback",{text:"מה המזג אוויר בפתח תקווה"}),f.env);
  assert.equal(response.status,200);const today=await response.json();
  assert.equal(today.provider,"weather");assert.match(today.text,/17.3/);
  assert.equal(calls.length,1);assert.equal(new URL(calls[0].url).hostname,"api.open-meteo.com");
  assert(!calls[0].opts.headers);
  const tomorrow=await (await h(f.req("/v1/weather",{day:"tomorrow"}),f.env)).json();
  assert.match(tomorrow.text,/70 אחוז/);assert.equal(tomorrow.forecast_date,"2026-12-27");
  assert.equal((await h(f.req("/v1/weather",{day:"today"},"wrong"),f.env)).status,401);
  assert.equal((await h(f.req("/v1/weather",{day:"today",city:"http://example.test"}),f.env)).status,400);
  assert.equal((await (await h(f.req("/v1/fallback",{text:"מה מזג האוויר"}),f.env)).json()).model,"local");
  assert.equal(calls.length,2);
  const status=await (await h(f.req("/v1/fallback/status"),f.env)).json();
  assert(status.providers.every(p=>p.attempts===0));
});
test("bad weather data fails without inventing a forecast or calling paid providers",async()=>{
  const f=fixture();let calls=0;
  const h=createHandler(async()=>{calls++;return Response.json({current:{temperature_2m:100}})},f.clock);
  assert.equal((await h(f.req("/v1/weather",{day:"today"}),f.env)).status,503);
  assert.equal((await h(f.req("/v1/weather",{day:"today"}),f.env)).status,503);
  assert.equal(calls,1);
});

test("explicit other city is geocoded, uses city-local timezone, and never spends model quota",async()=>{
  const f=fixture();let calls=[];
  const h=createHandler(async(url,opts)=>{const u=new URL(url);calls.push(u);
    if(u.hostname==="geocoding-api.open-meteo.com")return Response.json({results:[{name:"Northeim",feature_code:"PPL",latitude:51.7,longitude:10,country_code:"DE",country:"Germany"}]});
    return Response.json({current:{time:"2026-12-26T13:00",temperature_2m:2},daily:{time:["2026-12-26","2026-12-27"],temperature_2m_min:[-1,-2],temperature_2m_max:[5,4],precipitation_probability_max:[25,30]}});
  },f.clock);
  const r=await (await h(f.req("/v1/fallback",{text:"מה מזג האוויר מחר בנורטהיים"}),f.env)).json();
  assert.equal(r.provider,"weather");assert.match(r.text,/נורטהיים/);assert.match(r.text,/30 אחוז/);
  assert.equal(calls[0].searchParams.get("name"),"Northeim");assert.equal(calls[0].searchParams.get("countryCode"),"DE");
  assert.equal(calls[1].searchParams.get("latitude"),"51.7");assert.equal(calls[1].searchParams.get("timezone"),"auto");
  assert.equal((await h(f.req("/v1/weather",{day:"today",city:"רחוב 5"}),f.env)).status,400);
  assert.equal(calls.length,2);
});
test("ambiguous or unknown city prompts clarification without forecasting",async()=>{
  const f=fixture();let calls=0;
  const h=createHandler(async(url)=>{calls++;assert.equal(new URL(url).hostname,"geocoding-api.open-meteo.com");return Response.json({results:[{name:"Springfield",feature_code:"PPL",latitude:39,longitude:-89,country_code:"US"},{name:"Springfield",feature_code:"PPL",latitude:42,longitude:-72,country_code:"US"}]})},f.clock);
  const r=await (await h(f.req("/v1/weather",{day:"today",city:"Springfield"}),f.env)).json();
  assert.equal(r.model,"local");assert.match(r.text,/לא הצלחתי לזהות/);assert.equal(calls,1);
});
function pcmWav(seconds=1){
  const size=seconds*32000,out=new Uint8Array(44+size),v=new DataView(out.buffer);
  const tag=(offset,s)=>out.set(new TextEncoder().encode(s),offset);
  tag(0,"RIFF");v.setUint32(4,size+36,true);tag(8,"WAVE");tag(12,"fmt ");v.setUint32(16,16,true);
  v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,16000,true);v.setUint32(28,32000,true);v.setUint16(32,2,true);v.setUint16(34,16,true);tag(36,"data");v.setUint32(40,size,true);return out;
}
function sttRequest(bytes,auth=token,mime="audio/wav"){
 return new Request("https://atlas.test/v1/transcribe",{method:"POST",headers:{Authorization:"Bearer "+auth,Origin:origin,"Content-Type":mime},body:bytes});
}
test("authenticated speech recognition enforces PCM and free-only configuration, separate quota",async()=>{
 const f=fixture();let calls=0;
 const h=createHandler(async(url,o)=>{calls++;assert.equal(url,"https://api.groq.com/openai/v1/audio/transcriptions");assert.equal(o.body.get("model"),"whisper-large-v3-turbo");assert.equal(o.body.get("language"),"he");assert.equal(o.body.get("file").size,32044);assert.equal(o.headers.Authorization,"Bearer fake-groq");return Response.json({text:"שלום אטלס"});},f.clock);
 assert.equal((await h(sttRequest(pcmWav(),"bad"),f.env)).status,401);
 assert.equal((await h(sttRequest(pcmWav(),token,"audio/mp4"),f.env)).status,400);
 assert.equal((await h(sttRequest(pcmWav(13)),f.env)).status,400);
 const broken=pcmWav();broken[24]=0;broken[25]=0;assert.equal((await h(sttRequest(broken),f.env)).status,400);
 delete f.env.GROQ_FREE_ONLY_CONFIRMED;assert.equal((await h(sttRequest(pcmWav()),f.env)).status,503);f.env.GROQ_FREE_ONLY_CONFIRMED="yes";
 assert.equal(calls,0);
 for(let i=0;i<20;i++){const r=await h(sttRequest(pcmWav()),f.env);assert.equal(r.status,200);assert.equal((await r.json()).text,"שלום אטלס");}
 assert.equal((await h(sttRequest(pcmWav()),f.env)).status,429);assert.equal(calls,20);
 const status=await (await h(f.req("/v1/fallback/status"),f.env)).json();
 assert.equal(status.voice.attempts,20);assert(status.providers.every(x=>x.attempts===0));
 f.advance(86400000);assert.equal((await h(sttRequest(pcmWav()),f.env)).status,200);
});
test("speech quota cooldown on upstream failure; no raw error or automatic resubmission",async()=>{
 const f=fixture();let calls=0;
 const h=createHandler(async()=>{calls++;return new Response("private upstream detail",{status:429,headers:{"Retry-After":"90"}})},f.clock);
 const r=await h(sttRequest(pcmWav()),f.env);assert.equal(r.status,503);assert(!((await r.text()).includes("private")));
 assert.equal((await h(sttRequest(pcmWav()),f.env)).status,429);assert.equal(calls,1);
});
test("explicit encyclopedia research uses a fixed source, independent quota and safe links",async()=>{
 const f=fixture();let calls=0;
 const h=createHandler(async(url,o)=>{
  calls++;const u=new URL(url);assert.equal(u.hostname,"he.wikipedia.org");assert.equal(u.pathname,"/w/rest.php/v1/search/page");assert.equal(u.searchParams.get("q"),"אלברט איינשטיין");assert.equal(u.searchParams.get("limit"),"3");assert(!o.headers.Authorization);
  return Response.json({pages:[{title:"אלברט איינשטיין",key:"אלברט_איינשטיין",description:"<span>פיזיקאי</span> &amp; חוקר",url:"https://evil.test"},{title:"bad",key:"https://evil.test",description:"test"}]});
 },f.clock);
 const r=await (await h(f.req("/v1/fallback",{text:"חפש בוויקיפדיה על אלברט איינשטיין"}),f.env)).json();
 assert.equal(r.provider,"research");assert.match(r.text,/פיזיקאי & חוקר/);assert(!r.text.includes("<span>"));assert.equal(new URL(r.sources[0].url).hostname,"he.wikipedia.org");assert.equal(new URL(r.sources[1].url).hostname,"he.wikipedia.org");
 assert.equal((await h(f.req("/v1/research",{query:"אלברט איינשטיין"},"wrong"),f.env)).status,401);
 assert.equal((await h(f.req("/v1/research",{query:"https://evil.test"}),f.env)).status,400);
 assert.equal((await h(f.req("/v1/research",{query:"a@b.com"}),f.env)).status,400);
 for(let i=1;i<20;i++){assert.equal((await h(f.req("/v1/research",{query:"אלברט איינשטיין"}),f.env)).status,200);}
 assert.equal((await h(f.req("/v1/research",{query:"אלברט איינשטיין"}),f.env)).status,429);assert.equal(calls,20);
 const status=await (await h(f.req("/v1/fallback/status"),f.env)).json();assert(status.providers.every(x=>x.attempts===0));
});
test("research empty results are honest and upstream failure does not invent data",async()=>{
 const f=fixture();let calls=0;
 const h=createHandler(async()=>{calls++;return calls===1?Response.json({pages:[]}):new Response("private error",{status:500});},f.clock);
 const r=await (await h(f.req("/v1/research",{query:"Einstein"}),f.env)).json();assert.match(r.text,/לא מצאתי/);assert.deepEqual(r.sources,[]);
 const bad=await h(f.req("/v1/research",{query:"Einstein"}),f.env);assert.equal(bad.status,503);assert(!((await bad.text()).includes("private")));
 assert.equal((await h(f.req("/v1/research",{query:"Einstein"}),f.env)).status,429);
});

test("German speech variants resolve only in Germany, including both Hanover spellings",async()=>{
 const f=fixture();let calls=[];
 const h=createHandler(async(url)=>{const u=new URL(url);calls.push(u);
  if(u.hostname==="geocoding-api.open-meteo.com"){const han=u.searchParams.get("name")==="Hanover";return Response.json({results:[{name:han?"Hannover":"Northeim",feature_code:"PPLA",latitude:52,longitude:10,country_code:"DE",country:"Germany"},{name:han?"Hanover":"Northeim",feature_code:"PPL",latitude:43,longitude:-72,country_code:"US",country:"USA"}]});}
  return Response.json({current:{time:"2026-12-26T13:00",temperature_2m:2},daily:{time:["2026-12-26","2026-12-27"],temperature_2m_min:[-1,-2],temperature_2m_max:[5,4],precipitation_probability_max:[25,30]}});
 },f.clock);
 for(const city of ["נורת'היים","הנובר","Hanover","Hannover"]){const r=await (await h(f.req("/v1/weather",{day:"tomorrow",city}),f.env)).json();assert.equal(r.model,"Open-Meteo");assert.match(r.city,/Germany/);}
 assert(calls.filter(u=>u.hostname==="geocoding-api.open-meteo.com").every(u=>u.searchParams.get("countryCode")==="DE"));
});
test("private household is authenticated, whitelisted, never cached or sent upstream",async()=>{
 const f=fixture();f.env.ATLAS_PRIVATE_PROFILE=JSON.stringify({owner:"אורי",partner:"נועה",dog:"רקס",home_city:"חיפה",unrelated:"hidden"});
 const h=createHandler(()=>{throw Error("unexpected upstream")},f.clock);
 assert.equal((await h(f.req("/v1/profile",undefined,"bad"),f.env)).status,401);
 const r=await h(f.req("/v1/profile"),f.env);
 assert.deepEqual(await r.json(),{owner:"אורי",partner:"נועה",dog:"רקס",home_city:"חיפה"});
 assert.equal(r.headers.get("Cache-Control"),"no-store");
 assert.equal((await h(f.req("/v1/profile",{}),f.env)).status,405);
});

test("translation speech auto language is explicit and retains quota",async()=>{
 const f=fixture();let calls=0;
 const h=createHandler(async(url,o)=>{calls++;assert.equal(o.body.get("language"),null);return Response.json({text:"Guten Morgen"});},f.clock);
 const req=sttRequest(pcmWav());req.headers.set("X-Atlas-Language","auto");
 const r=await h(req,f.env);assert.equal(r.status,200);assert.equal((await r.json()).language_mode,"auto");
 const invalid=sttRequest(pcmWav());invalid.headers.set("X-Atlas-Language","arbitrary");
 assert.equal((await h(invalid,f.env)).status,400);assert.equal(calls,1);
});
