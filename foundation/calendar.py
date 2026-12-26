"""Opt-in Google Calendar access through an explicitly approved HA calendar entity.
No Google credentials in Atlas, no provider prompts, no automatic writes/retries.
"""
from datetime import datetime, timedelta, timezone, time
from threading import Lock
from time import monotonic
from zoneinfo import ZoneInfo
import re
import secrets

from .home import HomeError


class CalendarError(Exception): pass


class Calendar:
    def __init__(self,home=None,entity="",writes=False,zone="Asia/Jerusalem",clock=monotonic):
        self.home=home
        self.entity=entity
        self.zone=ZoneInfo(zone)
        self.clock=clock
        self.pending={}
        self.lock=Lock()
        if entity and (not re.fullmatch(r"calendar\.[a-z0-9_]+",entity) or not home or home.simulated):
            raise ValueError("Calendar requires an explicitly configured live HA entity")
        if writes and not entity:raise ValueError("Calendar writes require a calendar entity")
        self.enabled=bool(entity)
        self.writes=bool(writes and entity)

    def agenda(self,day="today",now=None):
        if not self.enabled:raise CalendarError("Calendar not configured")
        if day not in ("today","tomorrow"):raise ValueError("Invalid day")
        date=(now or datetime.now(self.zone)).astimezone(self.zone).date()+timedelta(days=day=="tomorrow")
        start=datetime.combine(date,time.min,tzinfo=self.zone)
        end=datetime.combine(date+timedelta(days=1),time.min,tzinfo=self.zone)
        try:
            result=self.home.request("POST","/api/services/calendar/get_events?return_response",
                json={"entity_id":self.entity,"start_date_time":start.isoformat(),"end_date_time":end.isoformat()})
            events=result["service_response"][self.entity]["events"]
            if not isinstance(events,list):raise ValueError()
            out=[]
            for event in events[:20]:
                title=event["summary"];a=event["start"];b=event["end"]
                if not all(isinstance(x,str) for x in (title,a,b)):raise ValueError()
                # HA returns date-only strings for all-day events or ISO timestamps.
                def date_or_time(x):
                    parsed=datetime.fromisoformat(x)
                    if len(x)==10:return parsed.date().isoformat()
                    if parsed.tzinfo is None:raise ValueError()
                    return parsed.astimezone(self.zone).isoformat()
                out.append({"title":title[:180],"start":date_or_time(a),"end":date_or_time(b)})
            return {"events":out,"truncated":len(events)>20}
        except (HomeError,KeyError,TypeError,ValueError,AttributeError):
            raise CalendarError("Calendar unavailable") from None

    def prepare(self,title,start,end,actor):
        if not self.writes:raise CalendarError("Calendar writes not enabled")
        title=title.strip()
        now=datetime.now(timezone.utc)
        if not 1<=len(title)<=180 or any(ord(c)<32 for c in title) or start.tzinfo is None or end.tzinfo is None:
            raise ValueError("Invalid event")
        if not now<start<=now+timedelta(days=365) or not start<end<=start+timedelta(days=7):
            raise ValueError("Invalid event time")
        data={"entity_id":self.entity,"summary":title,"start_date_time":start.isoformat(),"end_date_time":end.isoformat()}
        with self.lock:
            self.pending={k:v for k,v in self.pending.items() if v[2]>self.clock()}
            if len(self.pending)>=50:raise CalendarError("Too many pending events")
            key=secrets.token_urlsafe(24)
            self.pending[key]=(actor,data,self.clock()+120)
        return {"status":"confirmation_required","confirmation":key,"title":title,"start":start.isoformat(),"end":end.isoformat()}

    def confirm(self,key,actor):
        if not self.writes:raise CalendarError("Calendar writes not enabled")
        with self.lock:
            item=self.pending.get(key)
            if not item or item[0]!=actor or item[2]<=self.clock():raise CalendarError("Invalid confirmation")
            self.pending.pop(key)
        # Do not retry writes after a timeout, because the upstream may have created it.
        try:self.home.request("POST","/api/services/google/create_event",json=item[1])
        except HomeError:raise CalendarError("Calendar request outcome unknown; verify before retrying") from None
        return {"status":"submitted"}

    def intent(self,text,admin):
        q=" ".join(text.strip().rstrip("?!.,").split())
        dates={"מה יש לי ביומן היום":"today","מה יש ביומן היום":"today","מה יש לי היום ביומן":"today",
               "מה יש לי ביומן מחר":"tomorrow","מה יש ביומן מחר":"tomorrow","מה יש לי מחר ביומן":"tomorrow"}
        if q in dates:
            if not admin or not self.enabled:return "הגישה ליומן אינה מוגדרת לפרופיל הזה."
            try:result=self.agenda(dates[q])
            except CalendarError:return "לא הצלחתי לקרוא את היומן כרגע."
            events=result["events"]
            if not events:return "לא נמצאו אירועים ביומן המוגדר ליום הזה."
            entries=[]
            for e in events[:8]:
                stamp="כל היום" if len(e["start"])==10 else datetime.fromisoformat(e["start"]).strftime("%H:%M")
                entries.append(stamp+" — "+e["title"])
            return "ביומן: "+"; ".join(entries)+(". קיימים אירועים נוספים." if len(events)>8 or result["truncated"] else ".")
        if re.match(r"^(?:תוסיף|הוסף|תקבע|קבע|תיצור|צור|תמחק|מחק) (?:אירוע|פגישה)(?: |$)",q):
            return "יצירת אירוע דורשת פתיחת מסך היומן ואישור מפורש. לא שיניתי את היומן."
        return None
