import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import httpx
from fastapi.testclient import TestClient
from foundation.api import build_app
from foundation.core import demo_router, Unavailable, Router, Usage
from foundation.state import State
from foundation.home import Home, HomeError, Device
from foundation.providers import cloud_provider, configured_providers
from foundation.voice import Voice
from foundation.context import Context
from foundation.weather import Weather


class Features(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/"test.db"
        self.state=State(self.path)
        self.home=Home(self.state)
        self.router=demo_router(self.path)
        self.token="s"*32
        self.client=TestClient(build_app(self.router,self.token,self.state,self.home))
        self.headers={"Authorization":"Bearer "+self.token}

    def tearDown(self):
        self.client.close()
        self.temp.cleanup()

    def req(self,method,path,body=None):
        return self.client.request(method,path,headers=self.headers,json=body)

    def test_dashboard_and_auth(self):
        r=self.client.get("/")
        self.assertEqual(r.status_code,200)
        self.assertIn("Atlas",r.text)
        self.assertEqual(r.headers["Cache-Control"],"no-store")
        self.assertEqual(r.headers["Referrer-Policy"],"no-referrer")
        self.assertIn("object-src 'none'",r.headers["Content-Security-Policy"])
        self.assertEqual(self.client.get("/app.js").status_code,200)
        self.assertEqual(self.client.get("/v1/memories").status_code,401)
        self.assertEqual(self.req("GET","/v1/status").json()["mode"],"simulation")

    def test_memory_create_update_delete_and_persist(self):
        record=self.req("POST","/v1/memories",{"label":"כלב","content":"בוב"}).json()
        updated=self.req("POST","/v1/memories",{"label":"כלב","content":"קורגי"}).json()
        self.assertEqual(record["id"],updated["id"])
        self.assertEqual(State(self.path).memories()[0]["content"],"קורגי")
        self.assertEqual(self.req("DELETE","/v1/memories/"+record["id"]).status_code,200)
        self.assertEqual(self.state.memories(),[])

    def test_tasks_and_local_intent(self):
        r=self.req("POST","/v1/chat",{"text":"תוסיף משימה לקנות חלב"}).json()
        self.assertEqual(r["provider"],"local")
        self.assertEqual(self.router.usage.today(),[])
        t=self.state.tasks()[0]
        self.assertEqual(t["text"],"לקנות חלב")
        self.req("PATCH","/v1/tasks/"+t["id"],{"done":True})
        self.assertEqual(self.state.tasks()[0]["done"],1)
        self.req("DELETE","/v1/tasks/"+t["id"])
        self.assertEqual(self.state.tasks(),[])

    def test_due_reminder_persist_and_ack(self):
        moment=datetime.now(timezone.utc)+timedelta(seconds=30)
        r=self.req("POST","/v1/reminders",{"text":"להוציא את הכלב","due":moment.isoformat()})
        self.assertEqual(r.status_code,200)
        ident=r.json()["id"]
        self.assertEqual(self.state.due(),[])
        self.assertEqual(State(self.path).due(moment+timedelta(seconds=1))[0]["id"],ident)
        self.assertEqual(self.req("POST","/v1/reminders/"+ident+"/ack").status_code,200)
        self.assertEqual(self.state.due(moment+timedelta(seconds=1)),[])

    def test_naive_reminder_rejected(self):
        r=self.req("POST","/v1/reminders",{"text":"test","due":"2030-01-01T10:00:00"})
        self.assertEqual(r.status_code,422)

    def test_local_voice_reminder(self):
        r=self.req("POST","/v1/chat",{"text":"תזכיר לי בעוד 5 דקות להשקות"}).json()
        self.assertEqual(r["provider"],"local")
        self.assertEqual(self.state.reminders()[0]["text"],"להשקות")

    def test_home_allowlist_and_sensitive_replay(self):
        self.assertEqual(self.req("POST","/v1/home/command",{"entity":"lock.front","action":"unlock"}).status_code,422)
        self.assertEqual(self.req("POST","/v1/home/command",{"entity":"sensor.plant","action":"on"}).status_code,422)
        r=self.req("POST","/v1/home/command",{"entity":"switch.heater","action":"on"}).json()
        self.assertEqual(r["status"],"confirmation_required")
        self.assertEqual(self.home.read("switch.heater"),"off")
        token=r["confirmation"]
        self.assertEqual(self.req("POST","/v1/home/confirm",{"confirmation":token}).json()["status"],"verified")
        self.assertEqual(self.req("POST","/v1/home/confirm",{"confirmation":token}).status_code,422)

    def test_home_simulation_persistent(self):
        r=self.req("POST","/v1/chat",{"text":"תדליק את אור בסלון"}).json()
        self.assertTrue(r["simulated"])
        self.assertEqual(Home(State(self.path)).read("light.living_room"),"on")

    def test_live_home_verifies_state_only(self):
        calls=[]
        def handler(req):
            calls.append((req.method,req.url.path))
            if req.method=="POST": return httpx.Response(200,json=[])
            return httpx.Response(200,json={"state":"off"})
        c=httpx.Client(transport=httpx.MockTransport(handler))
        h=Home(self.state,[Device("light.test","test","off",("on",),True)],c,"https://ha.test","token")
        p=h.command("light.test","on")
        self.assertEqual(calls,[])
        self.assertEqual(h.confirm(p["confirmation"])["status"],"unverified")
        self.assertEqual(calls,[("POST","/api/services/light/turn_on"),("GET","/api/states/light.test")])

    def test_natural_home_commands_and_no_ambiguous_actions(self):
        def ask(q):return self.req("POST","/v1/chat",{"text":q}).json()
        self.assertIn("הדלקתי",ask("בבקשה תדליק את התאורה בסלון")["text"])
        self.assertEqual(self.home.read("light.living_room"),"on")
        self.assertIn("דולק",ask("האם האור בסלון דולק?")["text"])
        self.assertIn("כיביתי",ask("תוכל לכבות את האורות בסלון בבקשה")["text"])
        self.assertEqual(self.home.read("light.living_room"),"off")
        self.assertIn("פתחתי",ask("תפתח את תריס המרפסת")["text"])
        self.assertIn("פתוח",ask("מה מצב התריס במרפסת")["text"])
        self.assertIn("אישור",ask("תדליק את האח החשמלי")["text"])
        self.assertEqual(self.home.read("switch.heater"),"off")
        self.assertIn("לא זיהיתי",ask("תדליק אור בסלון וגם במטבח")["text"])
        self.assertEqual(self.home.read("light.living_room"),"off")
        self.assertEqual(self.home.read("light.kitchen"),"off")
        from foundation.tools import local_intent
        h=Home(self.state,[
            Device("light.one","אור אחד","off",("on","off"),aliases=("תאורה",)),
            Device("light.two","אור שני","off",("on","off"),aliases=("תאורה",))])
        self.assertIn("יותר ממכשיר אחד",local_intent("תדליק את התאורה",self.state,h,"Asia/Jerusalem"))
        self.assertEqual([h.read(x) for x in h.devices],["off","off"])
        self.assertIsNone(local_intent("האם הספרייה פתוחה",self.state,h,"Asia/Jerusalem"))
        self.assertIsNone(local_intent("אל תדליק את התאורה",self.state,h,"Asia/Jerusalem"))

    def test_device_unavailable_does_not_break_dashboard_and_no_false_success(self):
        calls=[]
        def handler(req):
            calls.append((req.method,req.url.path))
            if req.method=="POST":return httpx.Response(200,json=[])
            if req.url.path.endswith("light.bad"):return httpx.Response(503)
            return httpx.Response(200,json={"state":"on"})
        c=httpx.Client(transport=httpx.MockTransport(handler))
        self.addCleanup(c.close)
        h=Home(self.state,[Device("light.bad","לא זמין","off",("on",),True),Device("light.good","זמין","off",())],c,"https://ha.test","token")
        items=h.list()
        self.assertFalse(items[0]["available"])
        self.assertEqual(items[0]["state"],"unavailable")
        self.assertTrue(items[1]["available"])
        self.assertEqual(items[1]["state_label"],"דולק")
        confirm=h.command("light.bad","on")
        result=h.confirm(confirm["confirmation"])
        self.assertEqual(result["status"],"unverified")
        self.assertEqual(result["state"],"unavailable")
        self.assertEqual(len([r for r in calls if r[0]=="POST"]),1)

    def test_cloud_disabled_and_reject_paid(self):
        self.assertEqual(configured_providers({}),[])
        with self.assertRaises(ValueError): cloud_provider("openrouter","paid/model","key",1,True)
        with self.assertRaises(ValueError): cloud_provider("groq","openai/gpt-oss-120b","key",1,False)

    def test_cloud_provider_mock_fallback(self):
        seen=[]
        def handler(req):
            seen.append(req)
            if "groq" in req.url.host: return httpx.Response(429,json={"error":"limit"})
            return httpx.Response(200,json={"choices":[{"message":{"content":"שלום!"}}]})
        client=httpx.Client(transport=httpx.MockTransport(handler))
        p1=cloud_provider("groq","openai/gpt-oss-120b","test",2,True,client)
        p2=cloud_provider("openrouter","test/model:free","test",2,True,client)
        answer=Router([p1,p2],self.router.usage).ask("hello")
        self.assertEqual(answer.provider,"openrouter")
        self.assertFalse(answer.simulated)
        self.assertEqual(len(seen),2)
        self.assertIn(b'"model":"test/model:free"',seen[1].content)

    def test_voice_disabled_by_default(self):
        self.assertEqual(self.req("POST","/v1/voice/speak",{"text":"שלום"}).status_code,503)
        self.assertEqual(self.client.post("/v1/voice/transcribe",headers={**self.headers,"Content-Type":"audio/wav"},content=b"audio").status_code,503)

    def test_voice_http_mocks_and_ssml_escape(self):
        seen=[]
        def handler(req):
            seen.append(req)
            if "groq" in req.url.host:return httpx.Response(200,json={"text":"שלום"})
            return httpx.Response(200,content=b"fakeaudio")
        env={"GROQ_FREE_ONLY_CONFIRMED":"yes","GROQ_API_KEY":"test","AZURE_F0_CONFIRMED":"yes","AZURE_SPEECH_KEY":"test","AZURE_SPEECH_REGION":"eastus"}
        voice=Voice(self.state,self.router.usage,env,httpx.Client(transport=httpx.MockTransport(handler)))
        self.assertEqual(voice.transcribe(b"test","audio/wav"),"שלום")
        self.assertEqual(voice.speak("<tag>"),b"fakeaudio")
        self.assertIn(b"&lt;tag&gt;",seen[-1].content)
        self.assertEqual(self.router.usage.today()[0]["provider"],"groq-whisper")

    def test_weather_no_guess_and_mock(self):
        self.assertIn("לא הוגדר",Weather().answer())
        def handler(req):
            self.assertEqual(req.url.host,"api.open-meteo.com")
            return httpx.Response(200,json={"current":{"temperature_2m":18},"daily":{"temperature_2m_max":[20],"temperature_2m_min":[10],"precipitation_probability_max":[40]}})
        w=Weather(1,2,"מיקום בדיקה",httpx.Client(transport=httpx.MockTransport(handler)))
        self.assertIn("18",w.answer())
        self.assertIn("Open-Meteo",w.answer())

    def test_context_isolated_and_opt_in(self):
        c=Context()
        c.append("session","first","answer")
        self.assertIn("first",c.prompt("session","next"))
        self.assertNotIn("first",c.prompt("other","next"))
        self.assertNotIn("private",c.prompt("session","next"))
        self.assertIn("private",c.prompt("session","next",[{"content":"private"}]))

    def test_context_clear_is_scoped_and_memory_relevance(self):
        c=Context()
        c.append("one","private old question","answer")
        c.append("two","other question","answer")
        lease=c.capture("one")
        c.clear("one")
        c.append("one","late private response","answer",lease=lease)
        self.assertNotIn("late private response",c.prompt("one","next"))
        self.assertNotIn("private old question",c.prompt("one","next"))
        self.assertIn("other question",c.prompt("two","next"))
        memories=[{"label":"unrelated"+str(i),"content":"filler"*70} for i in range(10)]+[{"label":"קפה","content":"אוהב קפה קר"}]
        self.assertIn("אוהב קפה קר",c.prompt("one","מה אני אוהב לגבי קפה",memories,True))
        self.assertEqual(self.req("DELETE","/v1/context").status_code,422)
        r=self.client.delete("/v1/context",headers={**self.headers,"X-Atlas-Session":"session-123456789"})
        self.assertEqual(r.status_code,200)

    def test_usage_export(self):
        self.req("POST","/v1/chat",{"text":"hello"})
        r=self.req("GET","/v1/usage/export")
        self.assertIn("mock-primary",r.text)
        self.assertNotIn("hello",r.text)
        self.assertEqual(self.req("GET","/v1/usage").json()["monthly"][0]["count"],1)


if __name__=="__main__": unittest.main()
