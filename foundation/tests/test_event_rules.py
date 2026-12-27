"""Private household event rules and info; no actual home or provider actions."""
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock
from datetime import datetime,timezone,timedelta
from fastapi.testclient import TestClient
from foundation.state import State
from foundation.home import Device,HomeError
from foundation.event_rules import EventRules
from foundation.api import build_app
from foundation.core import demo_router
from foundation.profiles import Profiles
from foundation.daily_info import DailyInfo
from foundation.translation import Translation

class EventTests(TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/"atlas.db"
        self.state=State(self.path)
        self.home=Mock(simulated=False,devices={
            "binary_sensor.door":Device("binary_sensor.door","חיישן הדלת","off",()),
            "sensor.plant":Device("sensor.plant","לחות בעציץ","30",()),
            "light.living":Device("light.living","אור בסלון","off",("on","off"),True,("on","off")),
            "switch.heater":Device("switch.heater","אח","off",("on",),True),
        })
        self.session="session-owner"
        self.manager=EventRules(self.home,self.state,home_access=True,admin=True,presence="person.first",automation=True)
    def tearDown(self):
        self.temp.cleanup()
    def create(self,command):
        self.assertIn("הכנתי",self.manager.intent(command,self.session))
        self.assertIn("שמרתי",self.manager.intent("אשר כלל",self.session))
        return self.manager.list()[0]["id"]
    def test_arrival_one_time_and_baseline(self):
        self.create("תזכיר לי כשאגיע הביתה להוציא את הכלב")
        self.home.request.return_value={"state":"home","attributes":{"latitude":1}}
        self.manager.tick()
        self.assertEqual(self.state.reminders(),[])
        self.home.request.return_value={"state":"Work"}
        self.manager.tick()
        self.home.request.return_value={"state":"home"}
        self.manager.tick();self.manager.tick()
        self.assertEqual(len(self.state.reminders()),1)
        self.assertEqual(self.state.reminders()[0]["text"],"להוציא את הכלב")
        self.assertEqual(self.manager.list()[0]["enabled"],0)
        self.assertEqual(self.home.request.call_args.args,("GET","/api/states/person.first"))
    def test_loss_and_restart_do_not_trigger(self):
        self.create("תזכיר לי כאשר חיישן הדלת פעיל, לבדוק")
        self.home.read.return_value="off";self.manager.tick()
        self.home.read.side_effect=HomeError("offline");self.manager.tick()
        self.home.read.side_effect=None;self.home.read.return_value="on";self.manager.tick()
        self.assertEqual(self.state.reminders(),[])
        restarted=EventRules(self.home,self.state,home_access=True,admin=True,presence="person.first",automation=True)
        restarted.tick()
        self.assertEqual(self.state.reminders(),[])
        self.home.read.return_value="off";restarted.tick()
        self.home.read.return_value="on";restarted.tick()
        self.assertEqual(len(self.state.reminders()),1)
    def test_light_requires_confirm_and_no_retry(self):
        self.assertIn("הכנתי",self.manager.intent("צור אוטומציה כשאגיע הביתה, תדליק את אור בסלון",self.session))
        self.assertIn("אין כלל",self.manager.intent("אשר כלל","different-session"))
        self.home.voice_command.assert_not_called()
        self.assertIn("שמרתי",self.manager.intent("אשר אוטומציה",self.session))
        self.assertIn("אינו מורשה",self.manager.intent("צור אוטומציה כשאגיע הביתה, תדליק את אח",self.session))
        self.home.request.return_value={"state":"not_home"};self.manager.tick()
        self.home.request.return_value={"state":"home"}
        self.home.voice_command.side_effect=HomeError("uncertain")
        self.manager.tick();self.manager.tick()
        self.home.voice_command.assert_called_once_with("light.living","on")
        self.assertEqual(self.manager.list()[0]["result"],"unverified")
        self.home.request.return_value={"state":"not_home"};self.manager.tick()
        self.home.request.return_value={"state":"home"};self.manager.tick()
        self.assertEqual(self.home.voice_command.call_count,1) # cooldown
    def test_threshold_and_guest_permissions(self):
        self.create("תזכיר לי כשלחות בעציץ יורדת מתחת ל-20, להשקות")
        self.home.read.return_value="25";self.manager.tick()
        self.home.read.return_value="10";self.manager.tick()
        self.assertEqual(self.state.reminders()[0]["text"],"להשקות")
        guest=EventRules(self.home,self.state,home_access=False)
        self.assertIn("דורשים",guest.intent("תזכיר לי כשאגיע הביתה, לבדוק",self.session))
    def test_expiration_and_deletion(self):
        seconds=[1]
        manager=EventRules(self.home,self.state,home_access=True,clock=lambda:seconds[0])
        manager.intent("תזכיר לי כאשר חיישן הדלת פעיל, לבדוק","session")
        seconds[0]=62
        self.assertIn("אין כלל",manager.intent("אשר כלל","session"))
        ident=self.create("תזכיר לי כאשר חיישן הדלת פעיל, לבדוק")
        self.assertTrue(self.manager.delete(ident))
        self.assertEqual(self.manager.list(),[])
    def test_api_cross_profile_and_translation_suppression(self):
        token="a"*40;partner="b"*40
        profiles=Profiles(self.state,token,[{"id":"partner","label":"Test partner","token":partner,"home_access":True,"presence_entity":"person.second"}])
        client=TestClient(build_app(demo_router(self.path),token,state=self.state,home=self.home,profiles=profiles,presence_entity="person.first",automation_enabled=True))
        def req(method,path,secret=token,body=None):
            return client.request(method,path,headers={"Authorization":"Bearer "+secret,"X-Atlas-Session":"shared-session-1234"},json=body)
        cmd=lambda text,secret=token:req("POST","/v1/chat",secret,{"text":text}).json()["text"]
        self.assertIn("הכנתי",cmd("תזכיר לי כשאגיע הביתה, לקנות חלב",partner))
        self.assertIn("אין כלל",cmd("אשר כלל"))
        self.assertIn("שמרתי",cmd("אשר כלל",partner))
        rule=req("GET","/v1/event-rules",partner).json()[0]
        self.assertEqual(req("GET","/v1/event-rules").json(),[])
        self.assertEqual(req("DELETE","/v1/event-rules/"+rule["id"]).status_code,404)
        self.assertIn("הפעלתי",cmd("הפעל מצב תרגום בין עברית לגרמנית"))
        self.assertIn("דורש מודל",cmd("תדליק את אור בסלון"))
        self.home.voice_command.assert_not_called()
        self.assertIn("יצאתי",cmd("בטל מצב תרגום"))
        client.close()
    def test_presence_mapping_not_shared_and_unique(self):
        profiles=Profiles(self.state,"a"*40,[{"id":"other","label":"Other","token":"b"*40,"home_access":True,"presence_entity":"person.first"}])
        with self.assertRaises(ValueError):build_app(demo_router(self.path),"a"*40,state=self.state,home=self.home,profiles=profiles,presence_entity="person.first")

class DailyTranslationTests(TestCase):
    def test_traffic_stale_and_fresh(self):
        with tempfile.TemporaryDirectory() as d:
            state=State(Path(d)/"db");home=Mock(simulated=False);web=Mock(enabled=True)
            info=DailyInfo(state,home,web,"sensor.route")
            home.request.return_value={"state":"25","attributes":{"unit_of_measurement":"min"},"last_updated":datetime.now(timezone.utc).isoformat()}
            self.assertIn("25",info.travel())
            home.request.return_value["last_updated"]=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()
            self.assertIn("אינו עדכני",info.travel())
            self.assertIn("הוספתי",info.intent("תוסיף חדשות לתדריך הבוקר")["text"])
            web.search.return_value={"text":"Mock headlines","sources":[]}
            self.assertIn("Mock headlines",info.briefing()["text"])
            web.search.assert_called_once_with("חדשות ישראל היום כותרות עדכניות",news=True)
    def test_translation_no_session_and_expiry(self):
        now=[0];t=Translation(clock=lambda:now[0])
        self.assertIn("לפתוח",t.intent("הפעל מצב תרגום בין עברית לגרמנית","")[0])
        self.assertIn("הפעלתי",t.intent("הפעל מצב תרגום בין עברית לגרמנית","a")[0])
        self.assertEqual(t.intent("תדליק את האור","b"),(None,None))
        self.assertIn("Translate between Hebrew and German",t.intent("תדליק את האור","a")[1])
        now[0]=301
        self.assertIn("הסתיים",t.intent("תדליק את האור","a")[0])
