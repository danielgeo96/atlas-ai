"""Exercise the lab interface using a mocked provider; never use real keys."""
from functools import partial
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright, expect
import re

ROOT=Path(__file__).resolve().parent.parent
server=ThreadingHTTPServer(("127.0.0.1",0),partial(SimpleHTTPRequestHandler,directory=str(ROOT)))
Thread(target=server.serve_forever,daemon=True).start()
try:
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.add_init_script("""window.fallbackCalls=0;window.sttCalls=0;window.researchCalls=0;window.nativeQuestions=[];window.seedHistory=null;window.spokenCount=0;Object.defineProperty(window,'speechSynthesis',{value:{getVoices:()=>[{lang:'he-IL',localService:true}],speak:u=>{window.spokenCount++;document.body.dataset.spoken=u.text;},cancel:()=>{document.body.dataset.cancelled='yes';}},configurable:true});window.SpeechSynthesisUtterance=class{constructor(t){this.text=t;}};window.fetch=async(url,options)=>{if(String(url).endsWith('/v1/profile'))return {ok:true,json:async()=>({owner:'אורי',partner:'נועה',dog:'רקס',home_city:'חיפה'})};if(String(url).endsWith('/v1/transcribe')){window.sttCalls++;window.sttBytes=options.body.byteLength;return {ok:true,json:async()=>({text:'שלום מה נשמע',provider:'groq-stt'})};}if(String(url).endsWith('/v1/research')){window.researchCalls++;window.researchBody=JSON.parse(options.body);return {ok:true,json:async()=>({text:'מידע לדוגמה מוויקיפדיה',provider:'research',sources:[{title:'מקור בדיקה',url:'https://he.wikipedia.org/wiki/Test'},{title:'אסור',url:'https://evil.test/wiki/Test'}]})};}if(String(url).endsWith('/v1/weather'))return {ok:true,json:async()=>({text:'תחזית אמיתית לדוגמה',provider:'weather'})};if(String(url).endsWith('/v1/fallback/status'))return {ok:true,json:async()=>({enabled:true,providers:[],voice:{enabled:true,limit:20,attempts:0}})};if(String(url).endsWith('/v1/fallback')){window.fallbackCalls++;window.backupBody=JSON.parse(options.body);if(window.backupBody.text.includes('וויקיפדיה'))return {ok:true,json:async()=>({text:'תוצאות חיפוש',provider:'research',sources:[{title:'תוצאת אנציקלופדיה',url:'https://he.wikipedia.org/wiki/Test'}]})};return {ok:true,json:async()=>({text:window.backupBody.text.includes('מזג')?'תחזית לדוגמה':'תשובת גיבוי',provider:window.backupBody.text.includes('מזג')?'weather':'groq'})};}return {ok:true,json:async()=>({token:'fake-token'})};};
          window.WebSocket=class {static OPEN=1;constructor(){this.readyState=1;this.bufferedAmount=0;window.socket=this;setTimeout(()=>this.onopen?.(),10)}
            send(s){let m=JSON.parse(s);if(m.setup){window.setup=m.setup;const fail=window.failNextSetup;window.failNextSetup=false;setTimeout(()=>this.onmessage?.({data:JSON.stringify(fail?{error:{code:429,status:"RESOURCE_EXHAUSTED"}}:{setupComplete:{}})}),10)}
              if(m.clientContent)window.seedHistory=m.clientContent;if(m.toolResponse){window.toolResponse=m.toolResponse;document.body.dataset.toolResponse=m.toolResponse.functionResponses[0].response.result;}if(m.realtimeInput?.text){window.nativeQuestions.push(m.realtimeInput.text);this.onmessage?.({data:JSON.stringify({serverContent:{outputTranscription:{text:'שלום'},modelTurn:{parts:[{inlineData:{mimeType:'audio/pcm;rate=24000',data:'AAE='}}]}}})});}}
            close(){this.readyState=3}};""")
        page.goto(f"http://127.0.0.1:{server.server_port}/mobile-lab/")
        page.locator("#wakeDemoInput").fill("מה השעה")
        page.locator("#wakeDemoSend").click()
        expect(page.locator("#wakeDemoStatus")).to_have_text("ממתין למילת התעוררות")
        page.locator("#wakeDemoInput").fill("היי אטלס, מה השעה")
        page.locator("#wakeDemoSend").click()
        expect(page.locator("#wakeDemoStatus")).to_have_text("שיחה פעילה (הדגמה)")
        page.locator("#wakeDemoInput").fill("סיים שיחה")
        page.locator("#wakeDemoSend").click()
        expect(page.locator("#wakeDemoStatus")).to_have_text("ממתין למילת התעוררות")
        assert page.evaluate("window.fallbackCalls")==0
        page.locator("#homeDemoCommand").fill("תדליק את התאורה בסלון")
        page.locator("#homeDemoSend").click()
        expect(page.locator("#homeDemoLiving")).to_have_text("דולק")
        page.locator("#homeDemoCommand").fill("תדליק את האח החשמלי")
        page.locator("#homeDemoSend").click()
        expect(page.locator("#homeDemoHeater")).to_have_text("כבוי")
        assert "אישור" in page.locator("#homeDemoReply").inner_text()
        assert page.evaluate("window.fallbackCalls")==0
        page.locator("#homeDemoReset").click()
        expect(page.locator("#homeDemoLiving")).to_have_text("כבוי")
        page.locator("#personalCommand").fill("תוסיף חלב לרשימת הקניות")
        page.locator("#personalSend").click()
        page.locator("#personalItems").get_by_text("חלב",exact=True).wait_for()
        page.locator("#personalCommand").fill("סמן שקניתי חלב")
        page.locator("#personalSend").click()
        page.locator("#personalItems").get_by_text("✓ חלב",exact=True).wait_for()
        assert page.evaluate("window.fallbackCalls")==0
        page.locator("#personalClear").click()
        assert page.locator("#personalItems").inner_text()==""

        page.locator("#password").fill("fake-password")
        page.locator("summary").first.click()
        page.locator("#ownerName").fill("")
        page.locator("#idleSeconds").select_option("15")
        page.locator("#weatherVoice").check()
        page.locator("#researchVoice").check()
        page.locator("#textStart").click()
        expect(page.locator("#text")).to_be_enabled()
        assert "התאריך המקומי" in page.evaluate("window.setup.systemInstruction.parts[0].text")
        assert all(name in page.evaluate("window.setup.systemInstruction.parts[0].text") for name in ("אורי","נועה","רקס","חיפה"))
        assert page.evaluate("localStorage.getItem('atlas-lab-owner')") is None
        page.evaluate("window.socket.onmessage({data:JSON.stringify({toolCall:{functionCalls:[{id:'clock',name:'get_local_time',args:{}}]}})})")
        expect(page.locator("body")).to_have_attribute("data-tool-response",re.compile("אזור זמן"))
        assert page.evaluate("window.setup.tools[0].functionDeclarations[0].name")=="get_city_weather"
        page.evaluate("window.socket.onmessage({data:JSON.stringify({toolCall:{functionCalls:[{id:'w1',name:'get_city_weather',args:{day:'today',city:'נורטהיים'}}]}})})")
        expect(page.locator("body")).to_have_attribute("data-tool-response","תחזית אמיתית לדוגמה")
        assert page.evaluate("window.setup.tools[0].functionDeclarations[1].name")=="search_wikipedia"
        page.evaluate("window.socket.onmessage({data:JSON.stringify({toolCall:{functionCalls:[{id:'r1',name:'search_wikipedia',args:{query:'איינשטיין'}}]}})})")
        expect(page.locator("body")).to_have_attribute("data-tool-response","מידע לדוגמה מוויקיפדיה")
        expect(page.get_by_role("link",name="מקור בדיקה")).to_have_attribute("href","https://he.wikipedia.org/wiki/Test")
        assert page.get_by_role("link",name="אסור").count()==0
        assert page.evaluate("window.researchBody.query")=="איינשטיין"
        page.locator("#text").fill("מה נשמע?")
        page.locator("#send").click()
        expect(page.locator("#state")).to_have_text("מדבר")
        page.evaluate("window.socket.onmessage({data:JSON.stringify({serverContent:{interrupted:true}})})")
        assert page.locator("#interruptions").inner_text()=="1"
        page.evaluate("window.socket.onmessage({data:JSON.stringify({serverContent:{turnComplete:true}})})")
        assert page.locator("#medianLatency").inner_text().endswith("ms")
        page.evaluate("current.lastActivity=Date.now()-16000;current.awaitingUntil=0")
        expect(page.locator("#state")).to_have_text("השיחה הסתיימה בגלל חוסר פעילות",timeout=3000)
        assert page.locator("#start").is_enabled()
        page.locator("#idleSeconds").select_option("30")
        # No provider request without affirmative opt-in.
        page.locator("#backupStart").click()
        assert "לאשר" in page.locator("#error").inner_text()
        assert page.evaluate("window.fallbackCalls")==0
        page.locator("#allowFallback").check()
        page.locator("#allowBackupMic").check()
        page.locator("#textStart").click()
        expect(page.locator("#text")).to_be_enabled()
        page.locator("#text").fill("שאלה ראשית שהושלמה")
        page.locator("#send").click()
        expect(page.locator("#state")).to_have_text("מדבר")
        page.evaluate("window.socket.onmessage({data:JSON.stringify({serverContent:{turnComplete:true}})})")
        page.evaluate("window.socket.onmessage({data:JSON.stringify({error:{code:429,status:'RESOURCE_EXHAUSTED'}})})")
        expect(page.locator("#state")).to_have_text("מצב גיבוי")
        page.locator("#text").fill("שאלה לגיבוי")
        page.locator("#send").click()
        expect(page.locator("#state")).to_have_text(re.compile("groq"))
        assert page.evaluate("window.backupBody.text")=="שאלה לגיבוי"
        assert page.evaluate("window.backupBody.history.length")==1
        assert page.evaluate("window.backupBody.history[0].user")=="שאלה ראשית שהושלמה"
        assert page.evaluate("window.fallbackCalls")==1
        page.locator("#backupSpeak").click()
        expect(page.locator("body")).to_have_attribute("data-spoken","תשובת גיבוי")
        page.locator("#backupSpeak").click()
        expect(page.locator("body")).to_have_attribute("data-cancelled","yes")
        page.locator("#text").fill("מה המזג אוויר בפתח תקווה")
        page.locator("#send").click()
        expect(page.locator("#state")).to_have_text(re.compile("תחזית מזג אוויר"))
        expect(page.locator("#transcript")).to_contain_text("תחזית לדוגמה")
        # Simulate microphone frames, assert explicit consent, review-before-send and cancellation.
        page.evaluate("""() => {
          window.stoppedTracks=0;window.realAudioContext=window.AudioContext;
          Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:async()=>({getTracks:()=>[{stop:()=>window.stoppedTracks++}]})},configurable:true});
          window.AudioContext=class {constructor(){this.sampleRate=16000;this.destination={};}resume(){return Promise.resolve();}close(){return Promise.resolve();}
            createMediaStreamSource(){return {connect(){},disconnect(){}};}
            createScriptProcessor(){return window.captureProcessor={connect(){},disconnect(){}};}
          };
        }""")
        expect(page.locator("#backupRecord")).to_be_enabled()
        page.locator("#backupRecord").click()
        expect(page.locator("#state")).to_have_text("מקליט שאלה")
        page.locator("#backupCancel").click()
        assert page.evaluate("window.sttCalls")==0
        assert page.evaluate("window.stoppedTracks")==1
        page.locator("#backupRecord").click()
        expect(page.locator("#state")).to_have_text("מקליט שאלה")
        page.evaluate("() => {for(let i=0;i<3;i++) window.captureProcessor.onaudioprocess({inputBuffer:{getChannelData:()=>new Float32Array(4096).fill(.05)}});}")
        page.locator("#backupRecord").click()
        expect(page.locator("#text")).to_have_value("שלום מה נשמע")
        expect(page.locator("#send")).to_be_enabled()
        assert page.evaluate("window.sttCalls")==1
        assert page.evaluate("window.sttBytes")==24620
        assert page.evaluate("window.stoppedTracks")==2
        assert page.evaluate("window.fallbackCalls")==2
        page.locator("#send").click()
        expect(page.locator("#state")).to_have_text(re.compile("groq"))
        assert page.evaluate("window.fallbackCalls")==3
        # No background probing: a new question after the cooldown attempts primary.
        page.evaluate("() => {window.AudioContext=window.realAudioContext;const realNow=Date.now.bind(Date);window.clockOffset=61000;Date.now=()=>realNow()+window.clockOffset;window.failNextSetup=true;}")
        page.locator("#text").fill("שאלה בזמן תקלה חוזרת")
        page.locator("#send").click()
        expect(page.locator("#state")).to_have_text(re.compile("groq"))
        assert page.evaluate("window.fallbackCalls")==4
        assert page.evaluate("window.backupBody.text")=="שאלה בזמן תקלה חוזרת"
        assert page.evaluate("window.nativeQuestions.includes('שאלה בזמן תקלה חוזרת')")==False
        page.evaluate("window.clockOffset+=61000")
        page.locator("#text").fill("שאלה אחרי התאוששות")
        page.locator("#send").click()
        expect(page.locator("#state")).to_have_text("מדבר")
        assert page.evaluate("window.setup.historyConfig.initialHistoryInClientContent")==True
        assert page.evaluate("window.seedHistory.turnComplete")==True
        assert page.evaluate("window.seedHistory.turns.length")==8
        assert page.evaluate("window.nativeQuestions.filter(x=>x==='שאלה אחרי התאוששות').length")==1
        assert page.evaluate("window.fallbackCalls")==4
        # Once a request reached Gemini, a later error must not silently replay it.
        page.evaluate("window.socket.onmessage({data:JSON.stringify({error:{code:429,status:'RESOURCE_EXHAUSTED'}})})")
        expect(page.locator("#state")).to_have_text("מצב גיבוי")
        assert page.evaluate("window.fallbackCalls")==4
        page.locator("#stop").click()
        # Optional flowing mode stays in manually selected backup and sends only after speech.
        page.locator("#flowBackup").check()
        page.locator("#backupStart").click()
        expect(page.locator("#backupRecord")).to_be_enabled()
        page.evaluate("""() => { window.AudioContext=class {constructor(){this.sampleRate=16000;this.destination={};}resume(){return Promise.resolve();}close(){return Promise.resolve();}createMediaStreamSource(){return {connect(){},disconnect(){}};}createScriptProcessor(){return window.captureProcessor={connect(){},disconnect(){}};}}; }""")
        page.locator("#backupRecord").click()
        expect(page.locator("#state")).to_have_text("מקליט שאלה")
        page.evaluate("() => {for(let i=0;i<3;i++)window.captureProcessor.onaudioprocess({inputBuffer:{getChannelData:()=>new Float32Array(4096).fill(.05)}});for(let i=0;i<4;i++)window.captureProcessor.onaudioprocess({inputBuffer:{getChannelData:()=>new Float32Array(4096)}});}")
        expect(page.locator("#state")).to_have_text(re.compile("groq"))
        assert page.evaluate("window.fallbackCalls")==5
        assert page.evaluate("window.sttCalls")==2
        assert page.evaluate("window.spokenCount")==2
        page.locator("#text").fill("חפש בוויקיפדיה על אלברט איינשטיין")
        page.locator("#send").click()
        expect(page.locator("#state")).to_have_text(re.compile("ויקיפדיה"))
        expect(page.get_by_role("link",name="תוצאת אנציקלופדיה")).to_have_attribute("href","https://he.wikipedia.org/wiki/Test")
        page.locator("#stop").click()
        assert not errors,errors
        assert page.evaluate("document.documentElement.scrollWidth===window.innerWidth")
        browser.close()
        print("Mobile browser smoke passed (mock provider).")
finally:
    server.shutdown()
