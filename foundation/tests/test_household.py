import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
import httpx
from foundation.household import load_profile, household_intent, CityWeather
from foundation.state import State
from foundation.music import Music
from foundation.calendar import Calendar

class HouseholdTest(unittest.TestCase):
    def test_profile_import_offline_cache(self):
        with tempfile.TemporaryDirectory() as d:
            state=State(Path(d)/"atlas.db")
            def handler(r):
                self.assertEqual(r.headers["Authorization"],"Bearer private")
                return httpx.Response(200,json={"owner":"אורי","partner":"נועה","dog":"רקס","home_city":"חיפה","extra":"never"})
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                p=load_profile(state,"private",client)
            self.assertEqual(household_intent("איך קוראים לאשתי?",p),"לאשתך קוראים נועה.")
            self.assertEqual(household_intent("איך קוראים לכלב שלי?",load_profile(state)),"לכלב שלך קוראים רקס.")
            self.assertNotIn("extra",p)
    def test_city_weather(self):
        def handler(r):
            import json
            self.assertEqual(json.loads(r.content),{"city":"הנובר","day":"tomorrow"})
            return httpx.Response(200,json={"provider":"weather","text":"תחזית לדוגמה"})
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            self.assertEqual(CityWeather("private","חיפה",client).intent("מה מזג האוויר מחר בהנובר?"),"תחזית לדוגמה")
    def test_music_control(self):
        home=Mock(simulated=False)
        m=Music(home,"media_player.test")
        self.assertIn("לא מחובר",m.intent("תנגן שיר Example",False))
        home.request.assert_not_called()
        self.assertIn("שלחתי",m.intent("תנגן שיר Example",True))
        home.request.assert_called_once_with("POST","/api/services/music_assistant/play_media",json={"entity_id":"media_player.test","media_id":"Example","media_type":"track","enqueue":"play"})
        self.assertIn("לא קישור",m.intent("תנגן שיר https://example.com",True))
        self.assertEqual(home.request.call_count,1)
    def test_calendar_voice_confirmation_bound_to_session(self):
        home=Mock(simulated=False)
        c=Calendar(home,"calendar.test",writes=True)
        self.assertIn("הכנתי",c.intent("תוסיף ליומן מחר ב-15:00 פגישה",True,"owner:session1"))
        home.request.assert_not_called()
        self.assertIn("אין אירוע",c.intent("אשר אירוע",True,"owner:session2"))
        self.assertIn("שלחתי",c.intent("אשר אירוע",True,"owner:session1"))
        self.assertEqual(home.request.call_count,1)
        self.assertIn("אין אירוע",c.intent("אשר אירוע",True,"owner:session1"))

    def test_gateway_uses_ephemeral_primary_and_backup(self):
        from foundation.gateway import gateway_providers
        from foundation.core import Completion
        def handler(r):
            self.assertEqual(r.headers["Authorization"],"Bearer private")
            if r.url.path=="/":return httpx.Response(200,json={"token":"ephemeral"})
            self.assertEqual(r.url.path,"/v1/fallback")
            return httpx.Response(200,json={"provider":"groq","model":"test","text":"backup"})
        native=Mock(return_value=Completion("reply","gemini-4-live"))
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            a,b=gateway_providers("private",client=client,live=native)
            self.assertEqual(a.complete("hello").text,"reply")
            self.assertTrue(native.call_args.kwargs["ephemeral"])
            self.assertEqual(native.call_args.args[2],"ephemeral")
            self.assertEqual(b.complete("hello").text,"backup")
    def test_alarm_is_valid_native_wav(self):
        from foundation.notifications import alarm_wav
        from foundation.speaker import checked_wav
        self.assertEqual(len(checked_wav(alarm_wav())),96044)

    def test_gateway_research_foreign_city(self):
        from foundation.research import GatewayResearch
        import json
        def handler(r):
            self.assertEqual(json.loads(r.content),{"query":"Northeim"})
            return httpx.Response(200,json={"provider":"research","text":"City example","sources":[]})
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            self.assertEqual(GatewayResearch("private",client).search("נורטהיים")["text"],"City example")
