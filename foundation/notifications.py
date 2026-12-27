"""Persistent due-event inbox; optional explicitly enabled generic HA notification."""
from contextlib import contextmanager
from datetime import datetime,timezone,timedelta
from threading import Event,Thread
import hashlib
import io
import math
import re
import struct
import wave


def alarm_wav():
    # Short neutral notification tone, generated locally; not a song.
    out=io.BytesIO()
    with wave.open(out,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000)
        data=bytearray()
        for i in range(24000*2):
            t=i/24000
            envelope=min(1,(t%0.5)*50,max(0,(0.28-t%0.5)*50))
            data.extend(struct.pack("<h",int(4500*envelope*math.sin(2*math.pi*740*t))))
        w.writeframes(data)
    return out.getvalue()

def stamp():return datetime.now(timezone.utc).isoformat()


class Notifications:
    def __init__(self,profiles,home,enabled=False,speaker=None,mobile_services=None,briefing=None):
        self.profiles=profiles
        self.home=home
        self.enabled=enabled and not home.simulated
        self.speaker=speaker
        self.briefing=briefing
        self.mobile_services=mobile_services or {}
        services=[v for v in self.mobile_services.values() if v]
        if len(services)!=len(set(services)) or any(not re.fullmatch(r"notify\.mobile_app_[a-z0-9_]+",s) for s in services) or (services and home.simulated):
            raise ValueError("Private phone services must be distinct and explicitly configured")
        self.stop_event=Event()
        self.thread=None
        for p in profiles.items:
            p.state.execute("""CREATE TABLE IF NOT EXISTS notification_events(
            id TEXT PRIMARY KEY, reminder_id TEXT NOT NULL, due TEXT NOT NULL, text TEXT NOT NULL,
            created TEXT NOT NULL, dismissed INTEGER NOT NULL DEFAULT 0, delivered INTEGER NOT NULL DEFAULT 0,
            attempts INTEGER NOT NULL DEFAULT 0, next_attempt TEXT NOT NULL DEFAULT '')""")
            if "alarm_sent" not in {r["name"] for r in p.state.rows("PRAGMA table_info(notification_events)")}:
                p.state.execute("ALTER TABLE notification_events ADD COLUMN alarm_sent INTEGER NOT NULL DEFAULT 0")
            for column in ("mobile_sent","briefing_sent"):
                if column not in {r["name"] for r in p.state.rows("PRAGMA table_info(notification_events)")}:
                    p.state.execute("ALTER TABLE notification_events ADD COLUMN "+column+" INTEGER NOT NULL DEFAULT 0")

    def tick(self):
        for p in self.profiles.items:
            state=p.state
            # Acknowledged/cancelled or superseded recurring occurrences should
            # disappear from the inbox even when no HA notifications are enabled.
            state.execute("""UPDATE notification_events SET dismissed=1 WHERE dismissed=0 AND NOT EXISTS (
                SELECT 1 FROM reminders r WHERE r.id=notification_events.reminder_id
                AND r.due=notification_events.due AND r.ack=0)""")
            for r in state.due():
                ident=hashlib.sha256((p.id+":"+r["id"]+":"+r["due"]).encode()).hexdigest()[:32]
                state.execute("INSERT OR IGNORE INTO notification_events(id,reminder_id,due,text,created) VALUES(?,?,?,?,?)",(ident,r["id"],r["due"],r["text"],stamp()))
            if (p.admin or p.id=="shared") and self.speaker and self.speaker.enabled:
                # Reserve before submitting: never repeat automatically after a timeout.
                cutoff=(datetime.now(timezone.utc)-timedelta(minutes=5)).isoformat()
                for event in state.rows("""SELECT n.id FROM notification_events n JOIN reminders r ON r.id=n.reminder_id
                    WHERE n.dismissed=0 AND n.alarm_sent=0 AND n.due>=? AND r.kind='timer' AND r.ack=0 AND r.due=n.due LIMIT 3""",(cutoff,)):
                    if state.execute("UPDATE notification_events SET alarm_sent=1 WHERE id=? AND alarm_sent=0",(event["id"],)):
                        try:self.speaker.play(alarm_wav())
                        except Exception:pass
            service=self.mobile_services.get(p.id)
            if service:
                cutoff=(datetime.now(timezone.utc)-timedelta(minutes=30)).isoformat()
                for event in state.rows("SELECT id FROM notification_events WHERE dismissed=0 AND mobile_sent=0 AND due>=? LIMIT 5",(cutoff,)):
                    if state.execute("UPDATE notification_events SET mobile_sent=1 WHERE id=? AND mobile_sent=0 AND dismissed=0",(event["id"],)):
                        try:self.home.request("POST","/api/services/notify/"+service.split(".",1)[1],json={"title":"Atlas","message":"יש תזכורת שמחכה לך באטלס."})
                        except Exception:pass
            if p.admin and self.briefing and self.briefing.enabled and state.setting("public_briefing")=="yes":
                cutoff=(datetime.now(timezone.utc)-timedelta(minutes=5)).isoformat()
                day=datetime.now(timezone.utc).date().isoformat()
                for event in state.rows("""SELECT n.id FROM notification_events n JOIN reminders r ON r.id=n.reminder_id
                    WHERE n.dismissed=0 AND n.briefing_sent=0 AND n.due>=? AND r.kind='reminder' AND r.repeat_days=1
                    AND r.text='תדריך בוקר' AND r.ack=0 AND r.due=n.due LIMIT 1""",(cutoff,)):
                    if state.setting("last_public_briefing_day")==day:break
                    if state.execute("UPDATE notification_events SET briefing_sent=1 WHERE id=? AND briefing_sent=0 AND dismissed=0",(event["id"],)):
                        state.set_setting("last_public_briefing_day",day)
                        try:self.briefing.play()
                        except Exception:pass
            if self.enabled and p.admin:
                # The shared HA frontend must never receive private reminder content.
                for event in state.rows("SELECT * FROM notification_events WHERE dismissed=0 AND delivered=0 AND attempts<5 AND next_attempt<=? LIMIT 10",(stamp(),)):
                    if not any(r["id"]==event["reminder_id"] and r["due"]==event["due"] for r in state.due()):
                        state.execute("UPDATE notification_events SET dismissed=1 WHERE id=?",(event["id"],));continue
                    n=event["attempts"]+1
                    retry=(datetime.now(timezone.utc)+timedelta(seconds=min(300,10*2**n))).isoformat()
                    reserved=state.execute("UPDATE notification_events SET attempts=?,next_attempt=? WHERE id=? AND attempts=? AND delivered=0",(n,retry,event["id"],event["attempts"]))
                    if not reserved:continue
                    try:
                        self.home.request("POST","/api/services/persistent_notification/create",json={"notification_id":"atlas_"+event["id"],"title":"Atlas","message":"יש תזכורת שמחכה לך באטלס."})
                        state.execute("UPDATE notification_events SET delivered=1 WHERE id=?",(event["id"],))
                    except Exception:
                        # Retry with bounded backoff; fixed notification_id prevents duplicate cards.
                        pass

    def list(self,profile):return profile.state.rows("SELECT id,reminder_id,due,text,created,delivered FROM notification_events WHERE dismissed=0 ORDER BY created DESC LIMIT 100")
    def dismiss(self,profile,ident):return profile.state.execute("UPDATE notification_events SET dismissed=1 WHERE id=? AND dismissed=0",(ident,))==1

    def start(self):
        self.stop_event.clear()
        def run():
            while not self.stop_event.is_set():
                try:self.tick()
                except Exception:pass
                self.stop_event.wait(5)
        self.thread=Thread(target=run,daemon=True,name="atlas-reminders")
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=10)
