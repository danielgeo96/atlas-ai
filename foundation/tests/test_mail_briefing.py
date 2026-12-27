"""Privacy and mocked transport tests: no real email, push or audio services."""
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock
from datetime import datetime,timezone,timedelta
from fastapi.testclient import TestClient
from foundation.api import build_app
from foundation.core import demo_router
from foundation.state import State
from foundation.profiles import Profiles
from foundation.mailbox import Mailbox
from foundation.notifications import Notifications
from foundation.briefing_speaker import BriefingSpeaker

class NewFeatures(TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/"db"
        self.state=State(self.path)
        self.token="a"*40
        self.home=Mock(simulated=False,devices={})
    def tearDown(self):self.temp.cleanup()
    def mock_mail(self):
        client=Mock()
        client.login.return_value=("OK",[])
        client.select.return_value=("OK",[b"25"])
        client.response.return_value=("UIDVALIDITY",[b"123"])
        client.fetch.return_value=("OK",[(b"25 (UID 75 FLAGS () BODY[HEADER.FIELDS (FROM SUBJECT DATE)]<0> {28}",b"From: Sender <sender@example.test>\r\nSubject: Private subject\r\n\r\n"),b")"])
        client.uid.return_value=("OK",[(b"25 (UID 75 BODY[]<0> {20}",b"Subject: Private subject\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nPrivate body"),b")"])
        return client
    def test_mail_readonly_and_session(self):
        client=self.mock_mail();factory=Mock(return_value=client)
        m=Mailbox("gmail","test@example.test","test-password",factory=factory)
        result=m.intent("מה המיילים האחרונים שלי","session")
        self.assertIn("Private subject",result)
        self.assertEqual(factory.call_args.args,("imap.gmail.com",993))
        client.select.assert_called_once_with("INBOX",readonly=True)
        client.fetch.assert_called_once_with("6:25","(UID FLAGS BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)]<0.8192>)")
        self.assertIn("תחילה",m.intent("תציג מייל 1","different"))
        self.assertIn("Private body",m.intent("תציג מייל 1","session"))
        client.uid.assert_called_once_with("FETCH","75","(UID BODY.PEEK[]<0.65536>)")
        client.store.assert_not_called()
        client.response.return_value=("UIDVALIDITY",[b"124"])
        self.assertIn("השתנתה",m.intent("תציג מייל 1","session"))
    def test_mail_profiles_separate(self):
        profiles=Profiles(self.state,self.token,[{"id":"partner","label":"Test partner","token":"b"*40,"mail_provider":"icloud","mail_username":"second@example.test","mail_password":"second-pass"}])
        client=self.mock_mail();factory=Mock(return_value=client)
        app=build_app(demo_router(self.path),self.token,state=self.state,home=self.home,profiles=profiles,mail_provider="gmail",mail_username="first@example.test",mail_password="first-pass",mail_factory=factory)
        with TestClient(app) as c:
            def ask(token,text):return c.post("/v1/chat",headers={"Authorization":"Bearer "+token,"X-Atlas-Session":"shared-session-1234"},json={"text":text}).json()
            self.assertEqual(ask("b"*40,"מה המיילים האחרונים שלי")["provider"],"local")
            client.login.assert_called_with("second@example.test","second-pass")
            self.assertIn("תחילה",ask(self.token,"תציג מייל 1")["text"])
            ask(self.token,"מה המיילים האחרונים שלי")
            client.login.assert_called_with("first@example.test","first-pass")
        with self.assertRaises(ValueError):build_app(demo_router(self.path),self.token,state=self.state,home=self.home,profiles=profiles,mail_provider="icloud",mail_username="second@example.test",mail_password="first-pass")
    def test_mobile_push_generic_and_once(self):
        profiles=Profiles(self.state,self.token,[{"id":"partner","label":"Test partner","token":"b"*40}])
        partner=profiles.items[1].state
        due=(datetime.now(timezone.utc)-timedelta(seconds=5)).isoformat()
        partner.execute("INSERT INTO reminders(id,text,due,ack) VALUES(?,?,?,0)",("test","Private reminder",due))
        n=Notifications(profiles,self.home,mobile_services={"partner":"notify.mobile_app_second"})
        n.tick();n.tick()
        self.home.request.assert_called_once_with("POST","/api/services/notify/mobile_app_second",json={"title":"Atlas","message":"יש תזכורת שמחכה לך באטלס."})
        self.assertEqual(n.list(profiles.items[0]),[])
        self.assertEqual(n.list(profiles.items[1])[0]["text"],"Private reminder")
    def test_public_briefing_stays_public_and_skips_playing(self):
        profiles=Profiles(self.state,self.token)
        speaker=Mock(enabled=True,entity="media_player.shared")
        weather=Mock();weather.intent.return_value="תחזית לדוגמה"
        speech=Mock(return_value=b"\0\0"*800)
        b=BriefingSpeaker(self.home,speaker,weather,speech)
        self.assertIn("הפעלתי",b.intent("הפעל תדריך קולי בבית",profiles.items[0]))
        self.home.request.return_value={"state":"playing"}
        self.assertEqual(b.play(),"busy_or_unavailable")
        speech.assert_not_called()
        self.home.request.return_value={"state":"idle"}
        due=(datetime.now(timezone.utc)-timedelta(seconds=5)).isoformat()
        self.state.execute("INSERT INTO reminders(id,text,due,ack,repeat_days) VALUES(?,?,?,0,1)",("test","תדריך בוקר",due))
        self.state.add_task("SECRET")
        n=Notifications(profiles,self.home,speaker=speaker,briefing=b)
        n.tick();n.tick()
        speaker.play.assert_called_once()
        self.assertNotIn("SECRET",speech.call_args.args[0])
        self.assertIn("תחזית לדוגמה",speech.call_args.args[0])
    def test_shared_pairing_and_internal_peer(self):
        profiles=Profiles.configured(self.state,self.token,{"ATLAS_PROFILES":"[]"},{"owner":"Test owner","partner":"Test partner"})
        shared=next(p for p in profiles.items if p.id=="shared")
        self.assertFalse(shared.admin)
        self.assertNotEqual(shared.token,self.token)
        app=build_app(demo_router(self.path),self.token,state=self.state,home=self.home,profiles=profiles,ingress_only=True,assist_peer_ip="172.30.32.1")
        with TestClient(app,client=("172.30.32.1",12345)) as c:
            headers={"Authorization":"Bearer "+shared.token,"X-Atlas-Session":"shared-session-1234"}
            self.assertTrue(c.get("/v1/status",headers=headers).json()["shared_profile"])
            self.assertIn("משותף",c.post("/v1/chat",headers=headers,json={"text":"מי אני"}).json()["text"])
            self.assertEqual(c.get("/v1/memories",headers=headers).status_code,403)
            self.assertEqual(c.get("/v1/status",headers={"Authorization":"Bearer "+self.token}).status_code,403)
        with self.assertRaises(ValueError):Profiles(self.state,self.token,[{"id":"shared","label":"Shared","token":"z"*40,"calendar_entity":"calendar.secret"}])
    def test_translation_transcription_uses_auto_only_in_session(self):
        voice=Mock(stt_enabled=True,tts_enabled=False,gateway_pcm=False)
        voice.transcribe.return_value="Guten Morgen"
        app=build_app(demo_router(self.path),self.token,state=self.state,home=self.home,voice=voice)
        with TestClient(app) as c:
            headers={"Authorization":"Bearer "+self.token,"X-Atlas-Session":"shared-session-1234"}
            c.post("/v1/voice/transcribe",headers={**headers,"Content-Type":"audio/wav"},content=b"test")
            voice.transcribe.assert_called_with(b"test","audio/wav")
            c.post("/v1/chat",headers=headers,json={"text":"הפעל מצב תרגום בין עברית לגרמנית"})
            c.post("/v1/voice/transcribe",headers={**headers,"Content-Type":"audio/wav"},content=b"test")
            voice.transcribe.assert_called_with(b"test","audio/wav",multilingual=True)
            c.post("/v1/chat",headers=headers,json={"text":"בטל מצב תרגום"})
            c.post("/v1/voice/transcribe",headers={**headers,"Content-Type":"audio/wav"},content=b"test")
            voice.transcribe.assert_called_with(b"test","audio/wav")
