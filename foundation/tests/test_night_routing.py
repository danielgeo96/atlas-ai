"""Deterministic regression checks; no devices, cloud inference or audio are used."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
import httpx
from fastapi.testclient import TestClient
from foundation.addon_start import options_env
from foundation.api import build_app
from foundation.core import Provider, Router, Usage, Completion, Unavailable
from foundation.gemini_live import live_complete
from foundation.home import Home, Device
from foundation.household import CityWeather
from foundation.providers import configured_providers
from foundation.state import State

class NightRouting(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"atlas.db"
        self.state=State(self.path)
        self.token="Q"*40
        self.headers={"Authorization":"Bearer "+self.token}

    def test_text_only_uses_text_provider_before_live_audio(self):
        native=Mock(return_value=Completion("voice","native"))
        text=Mock(return_value=Completion("text","text-model"))
        router=Router([Provider("native",20,native,native_audio=True),Provider("text",20,text)],Usage(self.path))
        self.assertEqual(router.ask("question",prefer_text=True).provider,"text")
        native.assert_not_called()
        self.assertEqual(router.ask("question").provider,"native")

    def test_exact_entrance_and_weather_questions_are_local(self):
        sent=[]
        def gateway(r):
            body=json.loads(r.content);sent.append(body)
            return httpx.Response(200,json={"provider":"weather","text":"תחזית "+body["city"]})
        cloud=Mock(return_value="cloud")
        router=Router([Provider("generic",20,cloud,simulated=False,free_confirmed=True)],Usage(self.path))
        home=Home(self.state,[Device("light.example_entrance","אור בכניסה","off",("on","off"),aliases=("אור הכניסה","תאורת כניסה"))])
        with httpx.Client(transport=httpx.MockTransport(gateway)) as weather_client:
            weather=CityWeather("test-only","",weather_client)
            with TestClient(build_app(router,self.token,state=self.state,home=home,weather=weather)) as c:
                def ask(q):
                    r=c.post("/v1/chat",headers=self.headers,json={"text":q});self.assertEqual(r.status_code,200);return r.json()
                self.assertEqual(ask("אתה יכול בבקשה להדליק את האור בכניסה?")["provider"],"local")
                self.assertEqual(home.read("light.example_entrance"),"on")
                self.assertEqual(ask("אפשר לכבות את אור הכניסה")["provider"],"local")
                self.assertEqual(home.read("light.example_entrance"),"off")
                self.assertIn("לא זיהיתי",ask("תדליק תאורה בחדר לא מוכר")["text"])
                self.assertIn("פתח תקווה",ask("אתה יכול להגיד לי מה המזג אויר בפתח תיקווה היום?")["text"])
                self.assertIn("תל אביב",ask("מה מזג האוויר מחר בתל אביב?")["text"])
                self.assertIn("בחר יום אחד",ask("מה מזג האוויר היום ומחר בפתח תקווה?")["text"])
                self.assertEqual(sent,[{"city":"פתח תקווה","day":"today"},{"city":"תל אביב","day":"tomorrow"}])
                cloud.assert_not_called()

    def test_gemini_initial_timeout_is_bounded(self):
        class Socket:
            def __init__(self):self.sent=[];self.timeouts=[]
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def send(self,s):self.sent.append(json.loads(s))
            def recv(self,timeout):
                self.timeouts.append(timeout)
                if len(self.timeouts)==1:return json.dumps({"setupComplete":{}})
                raise TimeoutError()
        socket=Socket()
        with self.assertRaises(Unavailable):
            live_complete("hello","gemini-live-1","test-only","test",connector=lambda *a,**kw:socket)
        self.assertEqual(socket.sent[0]["setup"]["model"],"models/gemini-live-1")
        self.assertEqual(socket.sent[1],{"realtimeInput":{"text":"hello"}})
        self.assertTrue(all(0<t<=7 for t in socket.timeouts))

    def test_gemini_live_1_is_explicit_opt_in(self):
        env=options_env({"atlas_token":self.token,"providers":"gemini","gemini_api_key":"test-only","gemini_free_only":True,"gemini_model":"gemini-live-1"})
        self.assertEqual(env["GEMINI_MODEL"],"gemini-live-1")
        self.assertTrue(configured_providers(env)[0].native_audio)
        with self.assertRaises(ValueError):
            options_env({"atlas_token":self.token,"gemini_model":"unknown-model"})

if __name__=="__main__":unittest.main()
