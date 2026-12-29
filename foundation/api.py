"""Local Atlas API and mobile dashboard. Do not expose directly on the Internet."""
import base64
import asyncio
import json
import queue
from threading import Event
from datetime import datetime
import os
import secrets
from pathlib import Path
from zoneinfo import ZoneInfo
from fastapi import FastAPI, Header, HTTPException, Depends, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
import httpx
from .core import Router, Unavailable, TurnCancelled, demo_router, Usage
from .state import State
from .home import Home, HomeError, configured_home
from .providers import configured_providers
from .tools import local_intent
from .household import load_profile, household_intent, household_context, CityWeather
from .music import Music
from .gateway import gateway_providers
from .voice import Voice
from .context import Context
from .calendar import Calendar, CalendarError
from .weather import Weather
from .profiles import Profiles, Profile
from .notifications import Notifications
from .research import GatewayResearch, Research, WebResearch
from .speaker import HomePod, SpeakerError, configured_speaker, MAX_BYTES
from contextlib import asynccontextmanager
import re


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    use_memory: bool = False
    voice_response: bool = False


class Memory(BaseModel):
    label: str = Field(min_length=1,max_length=100)
    content: str = Field(min_length=1,max_length=1000)


class Reminder(BaseModel):
    text: str = Field(min_length=1,max_length=500)
    due: datetime
    repeat_days: int = 0


class Command(BaseModel):
    entity: str = Field(max_length=100)
    action: str = Field(max_length=20)


class Confirmation(BaseModel):
    confirmation: str = Field(max_length=100)


class CalendarEvent(BaseModel):
    title: str = Field(min_length=1,max_length=180)
    start: datetime
    end: datetime


class ShoppingItem(BaseModel):
    text: str = Field(min_length=1,max_length=100)


class Done(BaseModel):
    done: bool


def build_app(router: Router, token: str, state=None, home=None, voice=None, zone="Asia/Jerusalem", weather=None, profiles=None, research=None, notify_ha=False, web_research=None, ingress_only=False, speaker=None, calendar=None, household=None, music=None, todo_entity="", alert_rules=(), presence_entity="", traffic_entity="", automation_enabled=False, mail_provider="", mail_username="", mail_password="", mail_factory=None, mobile_notify="", briefing_speech=None, assist_peer_ip="") -> FastAPI:
    if len(token) < 32: raise ValueError('ATLAS_TOKEN must contain at least 32 characters')
    ZoneInfo(zone)
    state=state or State(router.usage.path)
    home=home or Home(state)
    voice=voice or Voice(state,router.usage,{})
    speaker=speaker or HomePod()
    calendar=calendar or Calendar(zone=zone)
    household=household or {}
    music=music or Music()
    live=any(not p.simulated for p in router.providers)
    context=Context()
    from .translation import Translation
    translation=Translation()
    weather=weather or Weather()
    profiles=profiles or Profiles(state,token)
    if assist_peer_ip:
        from ipaddress import ip_address
        address=ip_address(assist_peer_ip)
        if not address.is_private or address.is_loopback or address.is_unspecified or address.is_multicast:
            raise ValueError("Trusted internal Assist peer required")
        assist_peer_ip=str(address)
    calendars={"owner":calendar}
    music_profiles={"owner":music}
    from .routines import Routines
    routines={"owner":Routines(state,home,todo_entity,zone,state,household.get("dog",""),True)}
    for person in profiles.items:
        if person.admin:continue
        if person.calendar_entity:calendars[person.id]=Calendar(home,person.calendar_entity,person.calendar_writes,zone)
        if person.music_player:music_profiles[person.id]=Music(home,person.music_player,person.music_entry_id,username=person.music_username,playlist=person.music_playlist)
        routines[person.id]=Routines(person.state,home,person.todo_entity,zone,state if person.home_access else None,household.get("dog","") if person.home_access else "",person.home_access)
    for values in ([c.entity for c in calendars.values() if c.entity],
                   [m.username.casefold() for m in music_profiles.values() if m.username],
                   [r.entity for r in routines.values() if r.entity]):
        if len(values)!=len(set(values)):raise ValueError("Personal account mappings must be distinct")
    if len(music_profiles)>1 and music.player and not music.username:
        raise ValueError("All personal music accounts need explicit usernames")
    for m in music_profiles.values():
        m.peers=[other for other in music_profiles.values() if other is not m and other.player==m.player]
    no_calendar=Calendar(zone=zone)
    no_music=Music()
    def calendar_for(profile):return calendars.get(profile.id,no_calendar)
    def music_for(profile):return music_profiles.get(profile.id,no_music)
    def calendar_access(profile):
        if not profile.admin and profile.id not in calendars:raise HTTPException(403,"Calendar not assigned")
        return calendar_for(profile)
    research=research or Research()
    web_research=web_research or WebResearch()
    from .event_rules import EventRules
    from .daily_info import DailyInfo
    event_rules={}
    daily_info={}
    private_presence=[presence_entity]+[p.presence_entity for p in profiles.items if not p.admin]
    # Do not place private presence entities in the shared device list.
    assigned=[p for p in private_presence if p]
    if len(assigned)!=len(set(assigned)) or any(p in home.devices for p in assigned):
        raise ValueError("Private presence mappings must be distinct and excluded from shared devices")
    traffic_mappings=[traffic_entity]+[p.traffic_entity for p in profiles.items if not p.admin]
    assigned_traffic=[t for t in traffic_mappings if t]
    if len(assigned_traffic)!=len(set(assigned_traffic)) or any(t in home.devices for t in assigned_traffic):
        raise ValueError("Private traffic mappings must be distinct and excluded from shared devices")
    for person in profiles.items:
        event_rules[person.id]=EventRules(home,person.state,home_access=person.home_access,admin=person.admin,
            presence=presence_entity if person.admin else person.presence_entity,automation=automation_enabled)
        daily_info[person.id]=DailyInfo(person.state,home,web_research,traffic_entity if person.admin else person.traffic_entity)
    from .mailbox import Mailbox
    mailboxes={}
    for person in profiles.items:
        args=(mail_provider,mail_username,mail_password) if person.admin else (person.mail_provider,person.mail_username,person.mail_password)
        mailboxes[person.id]=Mailbox(*args,**({"factory":mail_factory} if mail_factory else {}))
    mail_accounts=[(m.provider,m.username.casefold()) for m in mailboxes.values() if m.enabled]
    if len(mail_accounts)!=len(set(mail_accounts)):raise ValueError("Personal mail accounts must be distinct")
    from .briefing_speaker import BriefingSpeaker
    public_briefing=BriefingSpeaker(home,speaker,weather,briefing_speech)
    mobile_services={p.id:mobile_notify if p.admin else p.mobile_notify for p in profiles.items}
    notifications=Notifications(profiles,home,notify_ha,speaker,mobile_services=mobile_services,briefing=public_briefing)
    from .alerts import Alerts
    alerts=Alerts(home,state,alert_rules)
    class RestrictedHome:
        devices={}
    @asynccontextmanager
    async def lifespan(app):
        notifications.start()
        alerts.start()
        for rules in event_rules.values():rules.start()
        try: yield
        finally:
            for m in music_profiles.values():m.close()
            for rules in event_rules.values():rules.stop()
            alerts.stop()
            notifications.stop()
    app=FastAPI(title="Atlas Core Foundation",docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)

    @app.middleware("http")
    async def headers(request,call_next):
        if ingress_only:
            peer=request.client.host if request.client else ""
            media_fetch=request.url.path.startswith("/v1/speaker/media/") and request.method in ("GET","HEAD") and speaker.allowed_peer(peer)
            assist=False
            if assist_peer_ip and peer==assist_peer_ip and (request.method,request.url.path) in {("GET","/v1/status"),("POST","/v1/chat"),("POST","/v1/chat/stream")}:
                candidate=profiles.authenticate(request.headers.get("authorization",""))
                assist=bool(candidate and candidate.id=="shared" and not candidate.admin)
            if peer!="172.30.32.2" and not assist and not media_fetch and not (peer in ("127.0.0.1","::1") and request.url.path=="/health"):
                return Response(status_code=403,headers={"Cache-Control":"no-store"})
        r=await call_next(request)
        r.headers["Cache-Control"]="no-store"
        r.headers["X-Content-Type-Options"]="nosniff"
        r.headers["Referrer-Policy"]="no-referrer"
        r.headers["Permissions-Policy"]="camera=(), geolocation=(), microphone=(self)"
        r.headers["X-Frame-Options"]="SAMEORIGIN" if ingress_only else "DENY"
        r.headers["Content-Security-Policy"]="default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; media-src 'self' blob:; frame-ancestors "+("'self'" if ingress_only else "'none'")+"; base-uri 'none'; object-src 'none'; form-action 'none'"
        return r

    def authorize(authorization: str = Header(default='')):
        profile=profiles.authenticate(authorization)
        if profile is None: raise HTTPException(401,'Unauthorized')
        return profile

    def admin(profile:Profile=Depends(authorize)):
        if not profile.admin: raise HTTPException(403,'Admin required')
        return profile

    def home_user(profile:Profile=Depends(authorize)):
        if not profile.home_access: raise HTTPException(403,'Home permission required')
        return profile

    protected=[Depends(authorize)]

    @app.get('/')
    def dashboard():
        return FileResponse(Path(__file__).with_name("web")/"index.html")

    @app.get('/app.js')
    def javascript():
        return FileResponse(Path(__file__).with_name("web")/"app.js",media_type="application/javascript")

    @app.get('/vad.js')
    def detector():
        return FileResponse(Path(__file__).with_name('web')/'vad.js',media_type='application/javascript')

    @app.get('/pcm.js')
    def pcm_script():
        return FileResponse(Path(__file__).with_name('web')/'pcm.js',media_type='application/javascript')

    @app.get('/health')
    def health():
        return {'status':'ok','mode':'live' if live else 'simulation'}

    @app.get('/v1/status',dependencies=protected)
    def status(profile:Profile=Depends(authorize)):
        return {"profile":profile.label,"admin":profile.admin,"home_access":profile.home_access,"research":research.enabled,"web_research":web_research.enabled,"mode":"live" if live else "simulation","home_simulated":home.simulated,"stt":voice.stt_enabled,"stt_pcm":bool(getattr(voice,"gateway_pcm",False)),"tts":voice.tts_enabled,"native_voice":any(p.native_audio for p in router.providers),"speaker_enabled":speaker.enabled and profile.admin,"calendar_enabled":calendar_for(profile).enabled,"music_enabled":bool(music_for(profile).player),"calendar_writes":calendar_for(profile).writes,"todo_enabled":bool(routines[profile.id].entity),"partner_pairing":profile.admin and any(p.id=="partner" for p in profiles.items),"shared_pairing":profile.admin and any(p.id=="shared" for p in profiles.items),"shared_profile":profile.id=="shared","mail_enabled":mailboxes[profile.id].enabled,"mobile_enabled":bool(mobile_services[profile.id]),"assistant_name":os.environ.get("ATLAS_ASSISTANT_NAME","אטלס"),"timezone":zone,"providers":router.usage.provider_status(router.providers)}

    @app.get("/v1/setup",dependencies=protected)
    def setup_status(profile:Profile=Depends(admin)):
        # Configuration inventory only; no external calls or account data.
        return {"home_configured":not home.simulated,"device_count":len(home.devices),
                "model_configured":live,"speech_input_configured":voice.stt_enabled,
                "speaker_configured":speaker.enabled,"public_briefing_configured":public_briefing.enabled,
                "local_search_configured":web_research.enabled,"assist_peer_configured":bool(assist_peer_ip),
                "profiles":[{"label":p.label,"shared":p.id=="shared","calendar":calendar_for(p).enabled,
                    "music":bool(music_for(p).player),"reminders":bool(routines[p.id].entity),
                    "mail":mailboxes[p.id].enabled,"mobile_push":bool(mobile_services[p.id]),
                    "presence":bool(event_rules[p.id].presence),"traffic":bool(daily_info[p.id].traffic)}
                    for p in profiles.items],"note":"Configuration only; physical integrations not verified."}

    @app.get('/v1/household/pairing',dependencies=protected)
    def pair_household(kind:str="partner",profile:Profile=Depends(admin)):
        if kind not in ("partner","shared"):raise HTTPException(404,"Unknown profile")
        person=next((p for p in profiles.items if p.id==kind),None)
        if person is None:raise HTTPException(404,"Partner profile unavailable")
        return {"label":person.label,"token":person.token}

    def execute_chat(message, x_atlas_session, profile, emit_audio=None, cancelled=lambda:False):
        if not context.validate(x_atlas_session): raise HTTPException(422,"Invalid conversation session")
        session=profile.id+":"+x_atlas_session if x_atlas_session else ""
        state=profile.state
        try:
            if cancelled():raise TurnCancelled()
            translation_notice,translation_prompt=translation.intent(message.text,session)
            if translation_notice is not None:return {"text":translation_notice,"provider":"local","simulated":False}
            if translation_prompt:
                if not live:return {"text":"מצב תרגום דורש מודל שפה מחובר. לא ביצעתי את הפקודה.","provider":"local","simulated":True}
                answer=router.ask(translation_prompt,emit_audio=emit_audio,cancelled=cancelled,prefer_text=not message.voice_response or voice.tts_enabled)
                if cancelled():raise TurnCancelled()
                result={"text":answer.text,"provider":answer.provider,"simulated":answer.simulated}
                if message.voice_response and answer.audio_wav and emit_audio is None:
                    result["audio_wav_base64"]=base64.b64encode(answer.audio_wav).decode("ascii")
                return result
            local=public_briefing.intent(message.text,profile)
            if local is None and profile.id=="shared" and message.text.strip().rstrip("?!.,") in ("מי אני","איך קוראים לי","מה השם שלי"):
                local="זהו הרמקול המשותף. עדיין אין זיהוי קולי מאומת; פתח את הפרופיל האישי שלך בטלפון."
            if local is None:local=household_intent(message.text,household) if profile.admin else None
            if local is None and not profile.admin:
                local=household_intent(message.text,{"owner":profile.label})
            if local is None:local=mailboxes[profile.id].intent(message.text,session)
            if local is None:local=event_rules[profile.id].intent(message.text,session)
            if local is None:local=calendar_for(profile).intent(message.text,profile.admin or profile.id in calendars,session)
            if local is None:local=music_for(profile).intent(message.text,profile.id in music_profiles)
            if local is None:
                info=daily_info[profile.id].intent(message.text)
                if info:return {**info,"provider":"research" if info.get("sources") else "local","simulated":False}
            if local is None:local=routines[profile.id].intent(message.text,calendar_for(profile),weather)
            if local is not None and message.text.strip().rstrip("?!.,") in ("בוקר טוב","תדריך בוקר","מה צפוי לי היום","מה יש לי היום"):
                extra=daily_info[profile.id].briefing()
                if extra:return {"text":local+" "+extra["text"],"sources":extra["sources"],"provider":"local","simulated":False}
            if local is None:local=local_intent(message.text,state,home if profile.home_access else RestrictedHome(),zone)
            q=message.text.strip()
            # A local action may already have executed; do not overwrite its result
            # or send its private payload to an external lookup.
            if local is not None:
                return {"text":local,"provider":"local","simulated":bool("בסימולציה" in local)}
            local=weather.intent(q)
            if local is None:
                m=re.fullmatch(r"(?:חפש|תחפש) (?:בוויקיפדיה|בויקיפדיה) (.+)",q)
                if not m and isinstance(research,GatewayResearch):
                    m=re.fullmatch(r"(?:ספר לי על (?:העיר |עיר )|מה ידוע על העיר )(.{2,100})",q) or re.fullmatch(r"ספר לי על (נורטהיים|נורתהיים|נורתייים|נורתיים|הנובר|ברלין|מינכן)",q)
                if m:
                    result=research.search(m[1]);return {**result,"provider":"research","simulated":False}
                m=re.fullmatch(r"(?:חפש|תחפש) באינטרנט (.+)",q)
                if m:
                    result=web_research.search(m[1]);return {**result,"provider":"research","simulated":False}
            if local is None and state.setting("learning","no")=="yes" and re.fullmatch(r"אני (?:אוהב|אוהבת|מעדיף|מעדיפה) .{1,100}",q):
                local="הבנתי. אם תרצה שאזכור את ההעדפה הזאת, אמור: תזכור ש"+q+"."
            if local is not None:
                # Local-only tasks, home states and memories never enter cloud history.
                return {"text":local,"provider":"local","simulated":bool("בסימולציה" in local)}
            tone=state.setting("tone","warm")
            preferences={"warm":"סגנון חם ונעים","brief":"סגנון קצר וענייני","detailed":"סגנון מפורט ובהיר"}
            lease=context.capture(session)
            prompt=context.prompt(session,q,state.memories() if message.use_memory else (),allow_private=message.use_memory) if live else q
            if live:
                anchor="תאריך ושעה מקומיים לפי אזור הזמן המוגדר: "+datetime.now(ZoneInfo(zone)).strftime("%Y-%m-%d %H:%M")+" "+zone+". אין להסיק מזה מידע עדכני אחר."
                prefix=preferences.get(tone,preferences["warm"])+"\n"+anchor+"\nאין לך הרשאות לבצע פעולות חיצוניות דרך השיחה הכללית. אל תטען ששלחת מייל, שינית יומן, יצרת אוטומציה, או ביצעת פעולה שלא אומתה.\n"
                if profile.admin and household:prefix+=household_context(household)+"\n"
                elif not profile.admin:prefix+="שם הפרופיל המאומת: "+profile.label+"\n"
                if len(prompt)+len(prefix)<=4000:prompt=prefix+prompt
            answer=router.ask(prompt,emit_audio=emit_audio,cancelled=cancelled,prefer_text=not message.voice_response or voice.tts_enabled)
            if cancelled():raise TurnCancelled()
            context.append(session,q,answer.text,private=message.use_memory,lease=lease)
            result={"text":answer.text,"provider":answer.provider,"simulated":answer.simulated}
            if message.voice_response and answer.audio_wav and emit_audio is None:
                result["audio_wav_base64"]=base64.b64encode(answer.audio_wav).decode("ascii")
            return result
        except ValueError: raise HTTPException(422, 'Invalid message') from None
        except Unavailable: raise HTTPException(503, 'No provider available within local limits') from None

    @app.post('/v1/chat', dependencies=protected)
    def chat(message: Message, x_atlas_session: str = Header(default=""), profile:Profile=Depends(authorize)):
        return execute_chat(message,x_atlas_session,profile)

    @app.post('/v1/chat/stream', dependencies=protected)
    async def chat_stream(message:Message, request:Request, x_atlas_session:str=Header(default=""), profile:Profile=Depends(authorize)):
        if not context.validate(x_atlas_session):raise HTTPException(422,"Invalid conversation session")
        # Bounded bridge between the blocking provider socket and the async HTTP body.
        events=queue.Queue(maxsize=32)
        stopped=Event()
        def put(event):
            while not stopped.is_set():
                try:
                    events.put(event,timeout=.1)
                    return
                except queue.Full:pass
            raise TurnCancelled()
        def work():
            try:
                result=execute_chat(message,x_atlas_session,profile,
                    emit_audio=lambda pcm:put({"type":"audio","pcm":base64.b64encode(pcm).decode("ascii")}),
                    cancelled=stopped.is_set)
                put({"type":"final","answer":result})
            except TurnCancelled:pass
            except Exception:
                try:put({"type":"error","message":"Voice response unavailable"})
                except TurnCancelled:pass
            finally:
                try:put(None)
                except TurnCancelled:pass
        async def body():
            task=asyncio.create_task(asyncio.to_thread(work))
            try:
                while not await request.is_disconnected():
                    try:event=events.get_nowait()
                    except queue.Empty:
                        if task.done():break
                        await asyncio.sleep(.015)
                        continue
                    if event is None:break
                    yield json.dumps(event,ensure_ascii=False)+"\n"
            finally:
                stopped.set()
                # Do not hold up browser cancellation waiting for a network socket.
                if not task.done():
                    task.add_done_callback(lambda t:t.exception() if not t.cancelled() else None)
        return StreamingResponse(body(),media_type="application/x-ndjson",headers={"X-Accel-Buffering":"no"})

    @app.delete('/v1/context',dependencies=protected)
    def clear_context(x_atlas_session: str = Header(default=""),profile:Profile=Depends(authorize)):
        if not x_atlas_session or not context.validate(x_atlas_session):raise HTTPException(422,"Invalid conversation session")
        context.clear(profile.id+":"+x_atlas_session)
        return {"cleared":True}

    @app.get('/v1/usage', dependencies=protected)
    def usage(profile:Profile=Depends(admin)):
        return {'source':'local_estimate' if live else 'local_simulation','day_utc':router.usage.day(),'attempts':router.usage.today(),'monthly':router.usage.monthly(),'providers':router.usage.provider_status(router.providers)}

    @app.get('/v1/memories',dependencies=protected)
    def memories(profile:Profile=Depends(authorize)): return profile.state.memories()

    @app.post('/v1/memories',dependencies=protected)
    def memory(body: Memory,profile:Profile=Depends(authorize)):
        state=profile.state
        try: return state.remember(body.label,body.content)
        except ValueError: raise HTTPException(422,"Invalid memory") from None

    @app.delete('/v1/memories/{ident}',dependencies=protected)
    def forget(ident:str,profile:Profile=Depends(authorize)):
        state=profile.state
        if not state.delete_memory(ident): raise HTTPException(404,"Not found")
        return {"deleted":True}

    @app.get('/v1/tasks',dependencies=protected)
    def tasks(profile:Profile=Depends(authorize)): return profile.state.tasks()

    @app.post('/v1/tasks',dependencies=protected)
    def task(body:Message,profile:Profile=Depends(authorize)):
        state=profile.state
        try: return state.add_task(body.text)
        except ValueError: raise HTTPException(422,"Invalid task") from None

    @app.patch('/v1/tasks/{ident}',dependencies=protected)
    def finish_task(ident:str,body:Done,profile:Profile=Depends(authorize)):
        state=profile.state
        if not state.finish_task(ident,body.done): raise HTTPException(404,"Not found")
        return {"updated":True}

    @app.delete('/v1/tasks/{ident}',dependencies=protected)
    def delete_task(ident:str,profile:Profile=Depends(authorize)):
        state=profile.state
        if not state.delete_task(ident): raise HTTPException(404,"Not found")
        return {"deleted":True}

    @app.get('/v1/shopping',dependencies=protected)
    def shopping(profile:Profile=Depends(authorize)): return profile.state.shopping()

    @app.post('/v1/shopping',dependencies=protected)
    def add_shopping(body:ShoppingItem,profile:Profile=Depends(authorize)):
        try:return profile.state.add_shopping(body.text)
        except ValueError:raise HTTPException(422,"Invalid shopping item or full list") from None

    @app.patch('/v1/shopping/{ident}',dependencies=protected)
    def finish_shopping(ident:str,body:Done,profile:Profile=Depends(authorize)):
        if not profile.state.finish_shopping(ident,body.done):raise HTTPException(404,"Not found")
        return {"updated":True}

    @app.delete('/v1/shopping/{ident}',dependencies=protected)
    def delete_shopping(ident:str,profile:Profile=Depends(authorize)):
        if not profile.state.delete_shopping(ident):raise HTTPException(404,"Not found")
        return {"deleted":True}

    @app.get('/v1/reminders',dependencies=protected)
    def reminders(profile:Profile=Depends(authorize)): return profile.state.reminders()

    @app.get('/v1/reminders/due',dependencies=protected)
    def due(profile:Profile=Depends(authorize)): return profile.state.due()

    @app.post('/v1/reminders',dependencies=protected)
    def reminder(body:Reminder,profile:Profile=Depends(authorize)):
        state=profile.state
        try: return state.add_reminder(body.text,body.due,body.repeat_days,repeat_zone=zone)
        except ValueError: raise HTTPException(422,"Invalid reminder") from None

    @app.post('/v1/reminders/{ident}/ack',dependencies=protected)
    def ack(ident:str,profile:Profile=Depends(authorize)):
        state=profile.state
        if not state.acknowledge(ident): raise HTTPException(404,"Not found")
        return {"acknowledged":True}

    @app.delete('/v1/reminders/{ident}',dependencies=protected)
    def cancel(ident:str,profile:Profile=Depends(authorize)):
        state=profile.state
        if not state.cancel_reminder(ident): raise HTTPException(404,"Not found")
        return {"deleted":True}

    @app.get('/v1/calendar',dependencies=protected)
    def agenda(day:str="today",profile:Profile=Depends(authorize)):
        try:return calendar_access(profile).agenda(day)
        except ValueError:raise HTTPException(422,"Invalid day") from None
        except CalendarError:raise HTTPException(503,"Calendar unavailable") from None

    @app.post('/v1/calendar/prepare',dependencies=protected)
    def prepare_event(body:CalendarEvent,profile:Profile=Depends(authorize)):
        try:return calendar_access(profile).prepare(body.title,body.start,body.end,profile.id)
        except (ValueError,CalendarError):raise HTTPException(422,"Event rejected") from None

    @app.post('/v1/calendar/confirm',dependencies=protected)
    def confirm_event(body:Confirmation,profile:Profile=Depends(authorize)):
        try:return calendar_access(profile).confirm(body.confirmation,profile.id)
        except CalendarError:raise HTTPException(422,"Confirmation rejected or outcome unknown; check calendar") from None

    @app.get('/v1/home',dependencies=protected)
    def devices(profile:Profile=Depends(home_user)):
        try: return home.list()
        except HomeError: raise HTTPException(503,"Home unavailable") from None

    @app.post('/v1/home/command',dependencies=protected)
    def command(body:Command,profile:Profile=Depends(home_user)):
        try: return home.command(body.entity,body.action,actor=profile.id)
        except HomeError: raise HTTPException(422,"Action rejected or unverified") from None

    @app.post('/v1/home/confirm',dependencies=protected)
    def confirm(body:Confirmation,profile:Profile=Depends(home_user)):
        try: return home.confirm(body.confirmation,actor=profile.id)
        except HomeError: raise HTTPException(422,"Confirmation rejected or unverified") from None

    @app.post('/v1/voice/transcribe',dependencies=protected)
    async def transcribe(request:Request,profile:Profile=Depends(authorize),x_atlas_session:str=Header(default="")):
        if not context.validate(x_atlas_session):raise HTTPException(422,"Invalid conversation session")
        session=profile.id+":"+x_atlas_session if x_atlas_session else ""
        # Stream to a bounded in-memory buffer; never save recordings.
        from starlette.concurrency import run_in_threadpool
        raw=bytearray()
        async for part in request.stream():
            raw.extend(part)
            if len(raw)>2_000_000: raise HTTPException(413,"Audio too large")
        try:
            return {"text":await run_in_threadpool(voice.transcribe,bytes(raw),request.headers.get("content-type",""),**({"multilingual":True} if translation.listening_multilingual(session) else {}))}
        except ValueError: raise HTTPException(422,"Invalid audio") from None
        except Unavailable: raise HTTPException(503,"Speech recognition unavailable") from None

    @app.post('/v1/voice/speak',dependencies=protected)
    def speak(body:Message):
        try: return Response(voice.speak(body.text),media_type="audio/mpeg")
        except ValueError: raise HTTPException(422,"Invalid text") from None
        except Unavailable: raise HTTPException(503,"Speech synthesis unavailable") from None

    @app.post("/v1/speaker/play",dependencies=protected)
    async def speaker_play(request:Request,profile:Profile=Depends(admin)):
        from starlette.concurrency import run_in_threadpool
        if not speaker.enabled:raise HTTPException(503,"Speaker not configured")
        raw=bytearray()
        async for part in request.stream():
            raw.extend(part)
            if len(raw)>MAX_BYTES:raise HTTPException(413,"Audio too large")
        try:return await run_in_threadpool(speaker.play,bytes(raw))
        except SpeakerError:raise HTTPException(422,"Speaker playback rejected") from None

    @app.post("/v1/speaker/stop",dependencies=protected)
    def speaker_stop(profile:Profile=Depends(admin)):
        try:return speaker.stop()
        except SpeakerError:raise HTTPException(503,"Speaker stop unavailable") from None

    @app.api_route("/v1/speaker/media/{lease}",methods=["GET","HEAD"])
    def speaker_media(lease:str,request:Request):
        if len(lease)>64:raise HTTPException(404,"Not found")
        raw=speaker.fetch(lease,request.client.host if request.client else "",head=request.method=="HEAD")
        if raw is None:raise HTTPException(404,"Not found")
        return Response(raw if request.method=="GET" else b"",media_type="audio/wav",headers={"Content-Length":str(len(raw))})

    @app.get('/v1/usage/export',dependencies=protected)
    def export_usage(profile:Profile=Depends(admin)):
        import csv, io
        out=io.StringIO()
        writer=csv.writer(out)
        writer.writerow(["day","provider","status","duration_ms","model","input_tokens","output_tokens"])
        with router.usage._connect() as con:
            for row in con.execute("SELECT day,provider,status,duration_ms,model,input_tokens,output_tokens FROM attempts ORDER BY id"):
                writer.writerow(row)
        return Response(out.getvalue(),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=atlas-usage.csv"})

    @app.get("/v1/event-rules",dependencies=protected)
    def event_rule_list(profile:Profile=Depends(authorize)):
        return event_rules[profile.id].list()

    @app.delete("/v1/event-rules/{ident}",dependencies=protected)
    def event_rule_delete(ident:str,profile:Profile=Depends(authorize)):
        if not re.fullmatch(r"[a-f0-9]{8}",ident) or not event_rules[profile.id].delete(ident):raise HTTPException(404,"Not found")
        return {"deleted":True}

    @app.get("/v1/notifications",dependencies=protected)
    def inbox(profile:Profile=Depends(authorize)):
        return notifications.list(profile)

    @app.post("/v1/notifications/{ident}/dismiss",dependencies=protected)
    def dismiss(ident:str,profile:Profile=Depends(authorize)):
        if not notifications.dismiss(profile,ident):raise HTTPException(404,"Not found")
        return {"dismissed":True}

    @app.get("/v1/preferences",dependencies=protected)
    def preferences(profile:Profile=Depends(authorize)):
        return {"tone":profile.state.setting("tone","warm"),"learning":profile.state.setting("learning","no")=="yes"}

    @app.put("/v1/preferences",dependencies=protected)
    def set_preferences(body:dict,profile:Profile=Depends(authorize)):
        if set(body)-{"tone","learning"} or not body or ("tone" in body and body["tone"] not in ("warm","brief","detailed")) or ("learning" in body and not isinstance(body["learning"],bool)):raise HTTPException(422,"Invalid preference")
        if "tone" in body:profile.state.set_setting("tone",body["tone"])
        if "learning" in body:profile.state.set_setting("learning","yes" if body["learning"] else "no")
        return {"saved":True}

    @app.post("/v1/research",dependencies=protected)
    def lookup(body:Message,profile:Profile=Depends(authorize)):
        try:return research.search(body.text)
        except ValueError:raise HTTPException(422,"Invalid query") from None

    return app


def create_app():
    token=os.environ.get('ATLAS_TOKEN','')
    if len(token)<32: raise ValueError('ATLAS_TOKEN must contain at least 32 characters')
    db=Path(os.environ.get('ATLAS_DB','atlas-local.sqlite3'))
    state=State(db)
    setup=os.environ.get("ATLAS_SETUP_TOKEN","")
    household=load_profile(state,setup)
    providers=configured_providers()
    if not providers and setup and household:providers=gateway_providers(setup,os.environ.get("ATLAS_ASSISTANT_NAME","אטלס"))
    router=Router(providers,Usage(db)) if providers else demo_router(db)
    home=configured_home(state,os.environ)
    from .briefing_speaker import configured_briefing_speech
    return build_app(router,token,state=state,home=home,household=household,mobile_notify=os.environ.get("ATLAS_MOBILE_NOTIFY",""),briefing_speech=configured_briefing_speech(os.environ),assist_peer_ip=os.environ.get("ATLAS_ASSIST_PEER_IP",""),music=Music(home,os.environ.get("ATLAS_MUSIC_PLAYER",""),os.environ.get("ATLAS_MUSIC_ENTRY_ID",""),username=os.environ.get("ATLAS_MUSIC_USERNAME",""),playlist=os.environ.get("ATLAS_MUSIC_PLAYLIST","")),todo_entity=os.environ.get("ATLAS_TODO_ENTITY",""),alert_rules=json.loads(os.environ.get("ATLAS_HOME_ALERTS","[]")),presence_entity=os.environ.get("ATLAS_PRESENCE_ENTITY",""),traffic_entity=os.environ.get("ATLAS_TRAFFIC_ENTITY",""),automation_enabled=os.environ.get("ATLAS_HOME_AUTOMATION_CONFIRMED")=="yes",mail_provider=os.environ.get("ATLAS_MAIL_PROVIDER",""),mail_username=os.environ.get("ATLAS_MAIL_USERNAME",""),mail_password=os.environ.get("ATLAS_MAIL_PASSWORD",""),speaker=configured_speaker(home,os.environ),calendar=Calendar(home,os.environ.get("ATLAS_CALENDAR_ENTITY",""),os.environ.get("ATLAS_CALENDAR_WRITES_CONFIRMED")=="yes",os.environ.get("ATLAS_TIMEZONE","Asia/Jerusalem")),voice=Voice(state,router.usage,gateway_token=setup if household else ""),zone=os.environ.get("ATLAS_TIMEZONE","Asia/Jerusalem"),weather=CityWeather(setup,household.get("home_city","")) if setup else Weather(os.environ.get("ATLAS_WEATHER_LAT"),os.environ.get("ATLAS_WEATHER_LON"),os.environ.get("ATLAS_WEATHER_LABEL","")),profiles=Profiles.configured(state,token,os.environ,household),research=GatewayResearch(setup) if setup and household else Research(os.environ.get("ATLAS_WIKIPEDIA_ENABLED")=="yes"),notify_ha=os.environ.get("ATLAS_HA_NOTIFICATIONS_CONFIRMED")=="yes",web_research=WebResearch(os.environ.get("ATLAS_SEARXNG_URL"),os.environ.get("ATLAS_SEARXNG_LOCAL_HTTP_CONFIRMED")=="yes"),ingress_only=os.environ.get("ATLAS_INGRESS_ONLY")=="yes")
