"""Cross-profile boundary: mock devices, no real accounts or credentials."""
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock
from fastapi.testclient import TestClient
from foundation.api import build_app
from foundation.core import demo_router
from foundation.state import State
from foundation.profiles import Profiles
from foundation.calendar import Calendar
from foundation.music import Music

class Accounts(TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        path=Path(self.temp.name)/"atlas.db"
        self.state=State(path)
        self.home=Mock(simulated=False,devices={})
        self.tokens={"owner":"o"*40,"partner":"p"*40,"guest":"g"*40}
        self.member={"id":"partner","label":"Test partner","token":self.tokens["partner"],"home_access":True,
            "calendar_entity":"calendar.second","calendar_writes":True,"music_player":"media_player.shared",
            "music_entry_id":"entry","music_username":"second","music_playlist":"spotify://playlist/SecondID","todo_entity":"todo.second"}
        self.guest={"id":"guest","label":"Guest","token":self.tokens["guest"]}
        self.profiles=Profiles(self.state,self.tokens["owner"],[self.member,self.guest])
        self.client=TestClient(build_app(demo_router(path),self.tokens["owner"],state=self.state,home=self.home,
            profiles=self.profiles,calendar=Calendar(self.home,"calendar.first",True),
            music=Music(self.home,"media_player.shared","entry",username="first",playlist="spotify://playlist/FirstID"),
            todo_entity="todo.first",household={"dog":"Pet"}))
    def tearDown(self):
        self.client.close();self.temp.cleanup()
    def req(self,method,path,profile,body=None):
        return self.client.request(method,path,headers={"Authorization":"Bearer "+self.tokens[profile],"X-Atlas-Session":"shared-session-1234"},json=body)
    def chat(self,profile,text):
        r=self.req("POST","/v1/chat",profile,{"text":text});self.assertEqual(r.status_code,200);return r.json()["text"]
    def test_calendar_separation(self):
        self.home.request.return_value={"service_response":{"calendar.second":{"events":[]}}}
        self.assertIn("לא נמצאו",self.chat("partner","מה יש לי ביומן היום"))
        self.assertEqual(self.home.request.call_args.kwargs["json"]["entity_id"],"calendar.second")
        self.assertEqual(self.req("GET","/v1/calendar","guest").status_code,403)
        self.assertIn("הכנתי",self.chat("partner","תקבע לי תור לספר ביום ראשון בשעה 16:00"))
        count=self.home.request.call_count
        self.assertIn("אין אירוע",self.chat("owner","אשר אירוע"))
        self.assertEqual(self.home.request.call_count,count)
        self.chat("partner","אשר אירוע")
        self.assertEqual(self.home.request.call_args.kwargs["json"]["entity_id"],"calendar.second")
    def test_music_personal_playlists_and_search(self):
        self.assertIn("האישי",self.chat("partner","תנגן שירים שלי"))
        self.assertEqual(self.home.request.call_args.kwargs["json"]["username"],"second")
        self.assertEqual(self.home.request.call_args.kwargs["json"]["media_id"],"spotify://playlist/SecondID")
        self.chat("owner","תנגן שירים שלי")
        self.assertEqual(self.home.request.call_args.kwargs["json"]["username"],"first")
        self.home.request.return_value={"service_response":{"tracks":[{"uri":"spotify://track/Test123"}]}}
        self.chat("partner","תנגן שיר Example")
        for call in self.home.request.call_args_list[-2:]:
            self.assertEqual(call.kwargs["json"]["username"],"second")
        count=self.home.request.call_count
        self.assertIn("לא מחובר",self.chat("guest","תנגן שירים שלי"))
        self.assertEqual(self.home.request.call_count,count)
    def test_todo_and_dog(self):
        self.chat("partner","תוסיף לתזכורות באפל לקנות חלב")
        self.assertEqual(self.home.request.call_args.kwargs["json"]["entity_id"],"todo.second")
        self.chat("owner","תוסיף לתזכורות באפל לקנות קפה")
        self.assertEqual(self.home.request.call_args.kwargs["json"]["entity_id"],"todo.first")
        count=self.home.request.call_count
        self.assertIn("לא מחוברת",self.chat("guest","תוסיף לתזכורות באפל לקנות חלב"))
        self.assertEqual(self.home.request.call_count,count)
        self.chat("partner","האכלתי Pet")
        self.assertIn("האכלה אחרונה",self.chat("owner","מה מצב הכלב"))
        self.assertTrue(self.state.setting("dog_last_food"))
    def test_incomplete_mapping_rejected(self):
        member=dict(self.member,music_username="")
        with self.assertRaises(ValueError):Profiles(self.state,self.tokens["owner"],[member])
    def test_duplicate_mapping_rejected(self):
        with self.assertRaises(ValueError):
            build_app(demo_router(self.state.path),self.tokens["owner"],state=self.state,home=self.home,
                profiles=self.profiles,calendar=Calendar(self.home,"calendar.second",True))
    def test_auto_partner_provisioned_and_persisted(self):
        env={"ATLAS_PROFILES":"[]"}
        first=Profiles.configured(self.state,self.tokens["owner"],env,{"owner":"Test owner","partner":"Test partner"})
        second=Profiles.configured(self.state,self.tokens["owner"],env,{"owner":"Test owner","partner":"Test partner"})
        self.assertEqual(first.items[1].token,second.items[1].token)
        self.assertEqual(len(first.items[1].token),48)
        self.assertFalse(first.items[1].admin)
        self.assertEqual(first.items[0].label,"Test owner")
        self.assertEqual(self.req("GET","/v1/household/pairing","guest").status_code,403)
        self.assertEqual(self.req("GET","/v1/household/pairing","owner").json()["token"],self.tokens["partner"])
    def test_device_alert_transition(self):
        from foundation.alerts import Alerts
        from foundation.home import Device
        self.home.devices={"sensor.plant":Device("sensor.plant","Plant","44",())}
        a=Alerts(self.home,self.state,[{"entity":"sensor.plant","mode":"below","value":20}])
        self.home.read.return_value="10";a.tick();a.tick()
        self.assertEqual(len(self.state.reminders()),1)
        self.home.read.return_value="30";a.tick()
        self.home.read.return_value="10";a.tick()
        self.assertEqual(len(self.state.reminders()),2)
        with self.assertRaises(ValueError):Alerts(self.home,self.state,[{"entity":"sensor.other","mode":"below","value":20}])
    def test_briefing_schedule_is_private_and_replaced(self):
        self.chat("partner","קבע לי תדריך בוקר כל יום ב-08:00")
        self.chat("partner","קבע לי תדריך בוקר כל יום ב-09:00")
        self.assertEqual(len(self.profiles.items[1].state.reminders()),1)
        self.assertEqual(self.profiles.items[1].state.reminders()[0]["repeat_days"],1)
        self.assertEqual(self.state.reminders(),[])
        self.chat("partner","מצב שקט")
        self.assertEqual(self.profiles.items[1].state.setting("tone"),"brief")
        self.assertNotEqual(self.state.setting("tone"),"brief")
        self.assertIn("אין לפרופיל",self.chat("guest","מה מצב הבית"))
        self.home.list.return_value=[{"label":"Test lamp","available":False}]
        self.assertIn("Test lamp",self.chat("owner","מה מצב הבית"))
