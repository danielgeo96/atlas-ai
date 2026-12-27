import io
import json
import tempfile
import unittest
import wave
from pathlib import Path
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
import httpx
from fastapi.testclient import TestClient
from foundation.addon_start import options_env
from foundation.api import build_app
from foundation.core import Provider, Router, Usage, demo_router
from foundation.state import State
from foundation.personal import personal_intent, clock_time
from foundation.speaker import HomePod, SpeakerError
from foundation.home import Home,Device
from foundation.profiles import Profiles

def pcm_wav():
    f=io.BytesIO()
    with wave.open(f,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(b"\x00\x01"*30)
    return f.getvalue()

class AddonPersonalSpeaker(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"db"
        self.state=State(self.path)
        self.token="x"*40
        self.headers={"Authorization":"Bearer "+self.token,"X-Atlas-Session":"abcdefghijklmnop"}

    def test_addon_safe_defaults_and_priority(self):
        env=options_env({"atlas_token":self.token})
        self.assertEqual(env["ATLAS_LIVE_PROVIDERS"],"")
        self.assertEqual(env["ATLAS_HA_ENABLED"],"no")
        self.assertEqual(env["ATLAS_INGRESS_ONLY"],"yes")
        self.assertEqual(env["ATLAS_SPEAKER_CONFIRMED"],"no")
        with self.assertRaises(ValueError):options_env({"atlas_token":self.token,"providers":"gemini","gemini_api_key":"fake"})
        enabled=options_env({"atlas_token":self.token,"providers":"groq,gemini","gemini_api_key":"fake","gemini_free_only":True,"groq_api_key":"fake","groq_free_only":True})
        self.assertEqual(enabled["ATLAS_LIVE_PROVIDERS"],"gemini,groq")

    def test_ingress_restricts_peer_and_preserves_auth(self):
        app=build_app(demo_router(self.path),self.token,ingress_only=True)
        with TestClient(app,client=("172.30.32.2",50000)) as c:
            self.assertEqual(c.get("/").status_code,200)
            self.assertEqual(c.get("/").headers["X-Frame-Options"],"SAMEORIGIN")
            self.assertEqual(c.get("/v1/status").status_code,401)
            self.assertEqual(c.get("/v1/status",headers=self.headers).status_code,200)
        with TestClient(app,client=("192.168.1.30",50000)) as c:
            self.assertEqual(c.get("/",headers=self.headers).status_code,403)
        with TestClient(app,client=("127.0.0.1",50000)) as c:
            self.assertEqual(c.get("/health").status_code,200)
            self.assertEqual(c.get("/v1/status",headers=self.headers).status_code,403)

    def test_private_local_history_not_forwarded(self):
        seen=[]
        router=Router([Provider("live",20,lambda text:seen.append(text) or "answer",simulated=False,free_confirmed=True)],Usage(self.path))
        self.state.remember("private","sensitive-example")
        with TestClient(build_app(router,self.token,state=self.state)) as c:
            def ask(text,mem=False):
                r=c.post("/v1/chat",headers=self.headers,json={"text":text,"use_memory":mem})
                self.assertEqual(r.status_code,200)
                return r.json()
            self.assertIn("sensitive-example",ask("מה אתה זוכר עליי")["text"])
            self.assertEqual(ask("תוסיף private-shopping-example לרשימת הקניות")["provider"],"local")
            self.assertIn("private-shopping-example",ask("מה ברשימת הקניות")["text"])
            self.assertEqual(seen,[])
            ask("שאלה כללית")
            self.assertNotIn("private-shopping-example",seen[-1])
            self.assertNotIn("sensitive-example",seen[-1])
            ask("בקשה מיוחדת",True)
            self.assertIn("sensitive-example",seen[-1])
            ask("שאלה נוספת",False)
            self.assertNotIn("sensitive-example",seen[-1])
            self.assertNotIn("בקשה מיוחדת",seen[-1])

    def test_personal_commands(self):
        z="Asia/Jerusalem";now=datetime.now(ZoneInfo(z))
        self.state.add_task("לשטוף רכב")
        self.assertIn("סימנתי",personal_intent("סיימתי את המשימה לשטוף רכב",self.state,z))
        self.assertTrue(self.state.tasks()[0]["done"])
        self.assertIn("פתחתי",personal_intent("פתח מחדש משימה לשטוף רכב",self.state,z))
        self.state.add_task("לשטוף רכב")
        self.assertIn("לא נמצאה",personal_intent("מחק משימה לשטוף רכב",self.state,z))
        self.assertEqual(len(self.state.tasks()),2)
        self.assertIn("קבעתי",personal_intent("תזכיר לי בעוד חצי שעה לשתות מים",self.state,z,now))
        self.assertIn("קבעתי",personal_intent("תזכיר לי בעוד שעה לצאת",self.state,z,now))
        self.assertIn("קבעתי",personal_intent("תזכיר לי מחר ב-08:30 לקנות חלב",self.state,z,now))
        self.assertEqual(len(self.state.reminders()),3)
        self.assertIn("לקנות חלב",personal_intent("מה התזכורות שלי",self.state,z))
        self.state.remember("צבע","כחול")
        self.assertIn("מחקתי",personal_intent("מחק זיכרון צבע",self.state,z))
        self.assertFalse(self.state.memories())
        self.assertIsNone(clock_time(now.date(),25,0,ZoneInfo(z)))

    def test_calendar_mock_owner_only_and_explicit_confirmation(self):
        from foundation.calendar import Calendar
        calls=[]
        def handler(req):
            calls.append((req.url.path, json.loads(req.content)))
            if req.url.path.endswith("get_events"):
                return httpx.Response(200,json={"service_response":{"calendar.test":{"events":[{"summary":"private-calendar-example","start":"2027-01-02","end":"2027-01-03","description":"not forwarded"}]}}})
            return httpx.Response(200,json=[])
        h=Home(self.state,[Device("light.test","test","off",())],httpx.Client(transport=httpx.MockTransport(handler)),"https://ha.test","secret")
        self.addCleanup(h.client.close)
        calendar=Calendar(h,"calendar.test",writes=True)
        profiles=Profiles(self.state,self.token,[{"id":"guest","label":"Guest","token":"g"*40}])
        seen=[]
        router=Router([Provider("live",20,lambda text:seen.append(text) or "answer",simulated=False,free_confirmed=True)],Usage(self.path))
        with TestClient(build_app(router,self.token,state=self.state,home=h,profiles=profiles,calendar=calendar)) as c:
            guest={"Authorization":"Bearer "+"g"*40}
            self.assertEqual(c.get("/v1/calendar",headers=guest).status_code,403)
            self.assertEqual(c.post("/v1/chat",headers=guest,json={"text":"מה יש לי ביומן היום"}).json()["provider"],"local")
            self.assertEqual(calls,[])
            response=c.post("/v1/chat",headers=self.headers,json={"text":"מה יש לי ביומן היום"}).json()
            self.assertIn("private-calendar-example",response["text"])
            c.post("/v1/chat",headers=self.headers,json={"text":"שאלה כללית"})
            self.assertNotIn("private-calendar-example",seen[-1])
            start=datetime.now(timezone.utc)+timedelta(days=1)
            body={"title":"test event","start":start.isoformat(),"end":(start+timedelta(hours=1)).isoformat()}
            draft=c.post("/v1/calendar/prepare",headers=self.headers,json=body).json()
            self.assertEqual(draft["status"],"confirmation_required")
            self.assertEqual(len(calls),1)
            self.assertEqual(c.post("/v1/calendar/confirm",headers=guest,json={"confirmation":draft["confirmation"]}).status_code,403)
            self.assertEqual(c.post("/v1/calendar/confirm",headers=self.headers,json={"confirmation":draft["confirmation"]}).json()["status"],"submitted")
            self.assertEqual(calls[-1][0],"/api/services/calendar/create_event")
            self.assertEqual(c.post("/v1/calendar/confirm",headers=self.headers,json={"confirmation":draft["confirmation"]}).status_code,422)
            self.assertEqual(len(calls),2)

    def test_timers_and_recurring_voice(self):
        z="Asia/Jerusalem"
        self.assertIn("הפעלתי",personal_intent("שים טיימר ל-5 דקות בשם פסטה",self.state,z))
        self.assertEqual(self.state.reminders()[0]["kind"],"timer")
        self.assertIn("פסטה",personal_intent("מה הטיימרים שלי",self.state,z))
        self.assertIn("ביטלתי",personal_intent("בטל טיימר פסטה",self.state,z))
        self.assertEqual(self.state.reminders(),[])
        self.assertIn("חוזרת",personal_intent("תזכיר לי כל יום ב-08:30 לשתות מים",self.state,z))
        self.assertEqual(self.state.reminders()[0]["repeat_zone"],z)
        self.assertEqual(self.state.reminders()[0]["repeat_days"],1)
        from foundation.state import next_recurrence
        before=datetime(2026,3,27,7,30,tzinfo=timezone.utc)
        after=datetime(2026,3,28,7,31,tzinfo=timezone.utc)
        value=next_recurrence(before,1,"Europe/Berlin",after)
        self.assertEqual(value.astimezone(ZoneInfo("Europe/Berlin")).hour,8)
        self.assertEqual(value.astimezone(ZoneInfo("Europe/Berlin")).minute,30)

    def test_speaker_lease_and_stop(self):
        calls=[]
        def respond(req):
            calls.append((req.url.path,json.loads(req.content)))
            return httpx.Response(200,json=[])
        h=Home(self.state,[Device("light.test","test","off",(),True)],httpx.Client(transport=httpx.MockTransport(respond)),"https://ha.test","private")
        now=[100.0]
        speaker=HomePod(h,"media_player.homepod","http://atlas-internal:8000","172.30.32.1",clock=lambda:now[0])
        self.addCleanup(speaker._erase)
        with self.assertRaises(ValueError):HomePod(h,"media_player.homepod","https://example.com","172.30.32.1")
        with self.assertRaises(SpeakerError):speaker.play(b"invalid")
        self.assertEqual(speaker.play(pcm_wav())["status"],"submitted")
        lease=calls[-1][1]["media_content_id"].split("/")[-1]
        self.assertIsNone(speaker.fetch(lease,"192.168.1.34"))
        self.assertEqual(speaker.fetch(lease,"172.30.32.1",head=True),pcm_wav())
        self.assertEqual(speaker.fetch(lease,"172.30.32.1"),pcm_wav())
        now[0]+=91
        self.assertIsNone(speaker.fetch(lease,"172.30.32.1"))
        speaker.play(pcm_wav())
        lease=calls[-1][1]["media_content_id"].split("/")[-1]
        speaker.stop()
        self.assertIsNone(speaker.fetch(lease,"172.30.32.1"))
        self.assertEqual(calls[-1],("/api/services/media_player/media_stop",{"entity_id":"media_player.homepod"}))

    def test_speaker_api_admin_only(self):
        def respond(req):return httpx.Response(200,json=[])
        h=Home(self.state,[Device("light.test","test","off",(),True)],httpx.Client(transport=httpx.MockTransport(respond)),"https://ha.test","token")
        speaker=HomePod(h,"media_player.homepod","http://atlas-internal:8000","172.30.32.1")
        self.addCleanup(speaker._erase)
        profiles=Profiles(self.state,self.token,[{"id":"guest","label":"Guest","token":"g"*40}])
        app=build_app(demo_router(self.path),self.token,home=h,speaker=speaker,profiles=profiles,ingress_only=True)
        with TestClient(app,client=("172.30.32.2",50000)) as c:
            self.assertEqual(c.post("/v1/speaker/play",content=pcm_wav(),headers={"Authorization":"Bearer "+"g"*40}).status_code,403)
            self.assertEqual(c.post("/v1/speaker/play",content=pcm_wav(),headers=self.headers).status_code,200)
        lease=speaker.clip.token
        with TestClient(app,client=("172.30.32.1",50000)) as c:
            self.assertEqual(c.get("/").status_code,403)
            self.assertEqual(c.get("/v1/speaker/media/"+lease).content,pcm_wav())
            self.assertEqual(c.get("/v1/speaker/media/notvalid").status_code,404)

    def test_live_voice_light_opt_in_only_and_profile(self):
        from foundation.home import configured_home,HomeError
        from foundation.tools import local_intent
        env={"ATLAS_HA_ENABLED":"yes","ATLAS_HA_URL":"https://ha.test","ATLAS_HA_TOKEN":"fake","ATLAS_HA_DEVICES":json.dumps([{"id":"light.test","label":"אור בסלון","commands":["on","off"],"voice_commands":["on"],"aliases":["תאורת סלון"]}]),"ATLAS_HA_WRITES_CONFIRMED":"yes"}
        read_only_voice=configured_home(self.state,env)
        self.assertEqual(read_only_voice.devices["light.test"].voice_commands,())
        read_only_voice.client.close()
        env["ATLAS_HA_VOICE_WRITES_CONFIRMED"]="yes"
        h=configured_home(self.state,env);h.client.close()
        actions=[]
        def respond(req):
            if req.method=="POST":actions.append(req.url.path);return httpx.Response(200,json=[])
            return httpx.Response(200,json={"state":"on"})
        h.client=httpx.Client(transport=httpx.MockTransport(respond));self.addCleanup(h.client.close)
        self.assertIn("הדלקתי",local_intent("תדליק את תאורת סלון",self.state,h,"Asia/Jerusalem"))
        self.assertEqual(actions,["/api/services/light/turn_on"])
        self.assertIn("אישור",local_intent("תכבה אור בסלון",self.state,h,"Asia/Jerusalem"))
        self.assertEqual(h.command("light.test","on")["status"],"confirmation_required")
        profiles=Profiles(self.state,self.token,[{"id":"guest","label":"Guest","token":"g"*40,"home_access":False}])
        with TestClient(build_app(demo_router(self.path),self.token,home=h,profiles=profiles)) as c:
            self.assertEqual(c.post("/v1/chat",headers={"Authorization":"Bearer "+"g"*40},json={"text":"תדליק אור בסלון"}).json()["provider"],"local")
        self.assertEqual(len(actions),1)
        env["ATLAS_HA_DEVICES"]=json.dumps([{"id":"switch.heater","label":"אח","commands":["on"],"voice_commands":["on"]}])
        with self.assertRaises(ValueError):configured_home(self.state,env)
