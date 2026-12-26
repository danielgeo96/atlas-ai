"""Regression tests for grounded weather, coherent followups and full failback."""
import json
import tempfile
import unittest
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from foundation.addon_start import options_env
from foundation.api import build_app
from foundation.context import Context
from foundation.core import Provider, Router, Usage, Unavailable
from foundation.state import State
from foundation.wake import WakeConfig, WakeSession
from foundation.weather import Weather


class ConversationQuality(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"atlas.db"
        self.token="x"*40
        self.headers={"Authorization":"Bearer "+self.token,"X-Atlas-Session":"quality-test-session"}
        self.state=State(self.path)

    def test_latest_followup_survives_long_history(self):
        c=Context()
        for i in range(6):
            c.append("session",str(i)+"u"*480,str(i)+"a"*480)
        prompt=c.prompt("session","ומה לגבי מחר?")
        self.assertIn("5u",prompt)
        self.assertNotIn("0u",prompt)
        self.assertIn("ומה לגבי מחר?",prompt)
        self.assertLessEqual(len(prompt),2000)
        private=c.prompt("session","next",[{"label":"pref","content":"explicit memory"}],allow_private=True)
        self.assertIn("explicit memory",private)
        self.assertIn("5u",private)

    def test_weather_patterns_and_local_action_precedence(self):
        calls=[]
        def respond(req):
            calls.append(req)
            return httpx.Response(200,json={"current":{"temperature_2m":18},"daily":{"temperature_2m_min":[10,12],"temperature_2m_max":[20,22],"precipitation_probability_max":[40,80]}})
        client=httpx.Client(transport=httpx.MockTransport(respond));self.addCleanup(client.close)
        weather=Weather(1,2,"מיקום בדיקה",client)
        cloud=[]
        router=Router([Provider("cloud",None,lambda t:cloud.append(t) or "reply",simulated=False,free_confirmed=True)],Usage(self.path))
        with TestClient(build_app(router,self.token,state=self.state,weather=weather)) as c:
            def ask(q):
                r=c.post("/v1/chat",headers=self.headers,json={"text":q})
                self.assertEqual(r.status_code,200)
                return r.json()
            self.assertIn("18",ask("מה מזג אוויר היום?")["text"])
            self.assertIn("22",ask("איך יהיה מזג האוויר מחר במיקום בדיקה?")["text"])
            self.assertEqual(calls[-1].url.params["forecast_days"],"2")
            self.assertIn("80",ask("האם יהיה גשם במיקום בדיקה מחר")["text"])
            n=len(calls)
            self.assertIn("רק במיקום",ask("מה מזג האוויר מחר בברלין")["text"])
            self.assertEqual(len(calls),n)
            self.assertIn("הוספתי",ask("תוסיף משימה לבדוק מזג אוויר")["text"])
            self.assertIn("שמרתי",ask("תזכור שאני אוהב מזג אוויר קר")["text"])
            self.assertEqual(len(calls),n)
            self.assertEqual(len(self.state.tasks()),1)
            self.assertEqual(len(self.state.memories()),1)
            self.assertEqual(ask("למה מזג האוויר משתנה?")["provider"],"cloud")
            self.assertEqual(len(cloud),1)
            self.assertNotIn("לבדוק מזג אוויר",cloud[-1])
            self.assertNotIn("אני אוהב מזג",cloud[-1])

    def test_weather_bad_payload_and_configuration(self):
        with self.assertRaises(ValueError):Weather("1","","X")
        self.assertIsNone(Weather("","","").coords)
        self.assertIn("לא הוגדר",Weather().intent("מה התחזית מחר"))
        with httpx.Client(transport=httpx.MockTransport(lambda req:httpx.Response(200,json={"daily":{}}))) as c:
            self.assertIn("לא הצלחתי",Weather(1,2,"X",c).answer(True))
        env=options_env({"atlas_token":self.token,"weather_lat":"1","weather_lon":"2","weather_label":"X"})
        self.assertEqual(env["ATLAS_WEATHER_LABEL"],"X")
        with self.assertRaises(ValueError):options_env({"atlas_token":self.token,"weather_lat":"99","weather_lon":"2","weather_label":"X"})

    def test_four_provider_cascade_and_recovery_priority(self):
        now=[1000.]
        calls=[]
        readiness={"gemini":1080,"groq":1060,"openrouter":1040,"cloudflare":0}
        def provider(name):
            def complete(text):
                calls.append(name)
                if now[0]<readiness[name]:raise Unavailable(kind="quota",retry_after=readiness[name]-now[0])
                return name
            return Provider(name,None,complete)
        providers=[provider(n) for n in readiness]
        # Provider-specified hints have a 60s minimum cooldown.
        def router():return Router(providers,Usage(self.path,lambda:now[0]))
        self.assertEqual(router().ask("hello").provider,"cloudflare")
        self.assertEqual(calls,list(readiness))
        now[0]=1059
        self.assertEqual(router().ask("hello").provider,"cloudflare")
        now[0]=1060
        self.assertEqual(router().ask("hello").provider,"groq")
        now[0]=1080
        self.assertEqual(router().ask("hello").provider,"gemini")
        self.assertEqual(router().ask("hello").provider,"gemini")

    def test_wake_preserves_command_punctuation_and_custom_name(self):
        s=WakeSession(WakeConfig(name="אוריון"))
        self.assertEqual(s.local_transcript("היי אטלס"),("ignore",""))
        self.assertEqual(s.local_transcript("מדברים על אוריון"),("ignore",""))
        self.assertEqual(s.local_transcript("היי, אוריון! תזכיר לי מחר ב-08:30 לשתות מים"),("wake","תזכיר לי מחר ב-08:30 לשתות מים"))
        s.playback(True)
        self.assertEqual(s.local_transcript("רגע"),("interrupt",""))
        self.assertEqual(s.local_transcript("סיים שיחה"),("end",""))
        self.assertEqual(s.local_transcript("מה השעה"),("ignore",""))
