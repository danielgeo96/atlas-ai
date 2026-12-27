"""HA boundary tests. No real Apple/Spotify account, credentials or music are used."""
from datetime import datetime
from unittest import TestCase
from unittest.mock import Mock
from zoneinfo import ZoneInfo
from foundation.calendar import Calendar
from foundation.home import HomeError
from foundation.music import Music

class AppleSpotifyTest(TestCase):
    def test_calendar_week_and_weekday_range(self):
        h=Mock(simulated=False)
        h.request.return_value={"service_response":{"calendar.apple":{"events":[]}}}
        c=Calendar(h,"calendar.apple")
        now=datetime(2026,12,30,12,tzinfo=ZoneInfo("Asia/Jerusalem"))
        c.agenda("week",now)
        data=h.request.call_args.kwargs["json"]
        self.assertTrue(data["start_date_time"].startswith("2026-12-30"))
        self.assertTrue(data["end_date_time"].startswith("2027-01-03"))
        c.agenda("ביום חמישי",now)
        self.assertTrue(h.request.call_args.kwargs["json"]["start_date_time"].startswith("2026-12-31"))
        self.assertIn("לא נמצאו",c.intent("מה יש לנו השבוע ביומן המשפחתי",True))
        self.assertIn("לא נמצאו",c.intent("תבדוק אם אני פנוי ביום חמישי",True))
    def test_calendar_generic_write_and_confirmation(self):
        h=Mock(simulated=False);c=Calendar(h,"calendar.apple",writes=True)
        self.assertIn("24 שעות",c.intent("תקבע לי תור לספר ביום ראשון בשעה ארבע",True,"owner:session"))
        self.assertIn("הכנתי",c.intent("תקבע לי תור לספר ביום ראשון בשעה 16:00",True,"owner:session"))
        h.request.assert_not_called()
        self.assertIn("אין אירוע",c.intent("אשר אירוע",True,"owner:other"))
        c.intent("אשר אירוע",True,"owner:session")
        self.assertEqual(h.request.call_args.args,("POST","/api/services/calendar/create_event"))
        self.assertEqual(h.request.call_args.kwargs["json"]["entity_id"],"calendar.apple")
        self.assertEqual(h.request.call_args.kwargs["json"]["summary"],"תור לספר")
        self.assertIsNone(c.intent("תקבע טיימר היום ב-15:00",True,"owner:session"))
    def test_spotify_artist_search_filters_untrusted_results(self):
        h=Mock(simulated=False)
        h.request.return_value={"service_response":{"artists":[
            {"uri":"https://untrusted.example/test"},{"uri":"library://artist/2"},{"uri":"spotify://artist/ExampleArtistId"}]}}
        m=Music(h,"media_player.homepod","entry123")
        self.assertIn("שלחתי",m.intent("תשמיע לי שירים של Example Artist",True))
        self.assertEqual(h.request.call_args_list[0].kwargs["json"],{"config_entry_id":"entry123","name":"Example Artist","media_type":"artist","limit":8})
        self.assertEqual(h.request.call_args_list[1].kwargs["json"],{"entity_id":"media_player.homepod","media_id":"spotify://artist/ExampleArtistId","media_type":"artist","enqueue":"play"})
        h.request.reset_mock()
        h.request.return_value={"service_response":{"tracks":[{"uri":"library://track/1"},{"uri":"spotify://track/test/extra"}]}}
        self.assertIn("לא מצאתי",m.intent("תנגן שיר Example",True))
        self.assertEqual(h.request.call_count,1)
    def test_music_controls_volume_and_access(self):
        h=Mock(simulated=False);m=Music(h,"media_player.homepod")
        self.assertIn("לא מחובר",m.intent("תעביר לשיר הבא",False))
        h.request.assert_not_called()
        m.intent("תעביר לשיר הבא",True)
        self.assertEqual(h.request.call_args.args[-1],"/api/services/media_player/media_next_track")
        m.intent("תגביר את הווליום",True)
        self.assertEqual(h.request.call_args.args[-1],"/api/services/media_player/volume_up")
        m.intent("שים ווליום ל-30 אחוז",True)
        self.assertEqual(h.request.call_args.kwargs["json"]["volume_level"],0.3)
        count=h.request.call_count
        self.assertIn("בין 0",m.intent("שים ווליום ל-110 אחוז",True))
        self.assertEqual(h.request.call_count,count)
        h.request.side_effect=HomeError("offline")
        self.assertIn("לא הצלחתי",m.intent("תפסיק את המוזיקה",True))
    def test_sleep_timer_cancel_and_one_shot(self):
        h=Mock(simulated=False);timers=[]
        def factory(seconds,callback):
            t=Mock();t.callback=callback;timers.append(t)
            self.assertEqual(seconds,1800)
            return t
        m=Music(h,"media_player.homepod",timer_factory=factory)
        self.assertIn("30 דקות",m.intent("תעצור את המוזיקה בעוד חצי שעה",True))
        h.request.assert_not_called()
        m.intent("בטל טיימר מוזיקה",True)
        timers[0].callback()
        h.request.assert_not_called()
        m.intent("תעצור את המוזיקה בעוד חצי שעה",True)
        timers[1].callback();timers[1].callback()
        h.request.assert_called_once_with("POST","/api/services/media_player/media_stop",json={"entity_id":"media_player.homepod"})
        m.close()
