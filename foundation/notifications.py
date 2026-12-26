"""Persistent due-event inbox; optional explicitly enabled generic HA notification."""
from contextlib import contextmanager
from datetime import datetime,timezone,timedelta
from threading import Event,Thread
import hashlib


def stamp():return datetime.now(timezone.utc).isoformat()


class Notifications:
    def __init__(self,profiles,home,enabled=False):
        self.profiles=profiles
        self.home=home
        self.enabled=enabled and not home.simulated
        self.stop_event=Event()
        self.thread=None
        for p in profiles.items:
            p.state.execute("""CREATE TABLE IF NOT EXISTS notification_events(
            id TEXT PRIMARY KEY, reminder_id TEXT NOT NULL, due TEXT NOT NULL, text TEXT NOT NULL,
            created TEXT NOT NULL, dismissed INTEGER NOT NULL DEFAULT 0, delivered INTEGER NOT NULL DEFAULT 0,
            attempts INTEGER NOT NULL DEFAULT 0, next_attempt TEXT NOT NULL DEFAULT '')""")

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
