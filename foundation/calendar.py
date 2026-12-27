"""Opt-in Apple iCloud (CalDAV) or other approved HA calendar entity.
No calendar account credentials in Atlas, no provider prompts, no automatic writes/retries.
"""
from datetime import datetime, timedelta, timezone, time
from threading import Lock
from time import monotonic
from zoneinfo import ZoneInfo
import re
import secrets

from .home import HomeError
from .personal import clock_time


class CalendarError(Exception): pass


WEEKDAYS={"ראשון":6,"שני":0,"שלישי":1,"רביעי":2,"חמישי":3,"שישי":4,"שבת":5}
DAY_PATTERN=r"(?:היום|מחר|(?:(?:ב)?יום )?(?:ראשון|שני|שלישי|רביעי|חמישי|שישי|שבת))"


def day_date(value,base):
    if value=="today" or value=="היום":return base
    if value=="tomorrow" or value=="מחר":return base+timedelta(days=1)
    if value.startswith("ביום "):value=value[5:]
    elif value.startswith("יום "):value=value[4:]
    if value in WEEKDAYS:return base+timedelta(days=(WEEKDAYS[value]-base.weekday())%7 or 7)
    raise ValueError("Invalid day")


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
        base=(now or datetime.now(self.zone)).astimezone(self.zone).date()
        if day=="week":
            date=base;days=7-(base.weekday()+1)%7
        else:
            date=day_date(day,base);days=1
        start=datetime.combine(date,time.min,tzinfo=self.zone)
        end=datetime.combine(date+timedelta(days=days),time.min,tzinfo=self.zone)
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
        try:self.home.request("POST","/api/services/calendar/create_event",json=item[1])
        except HomeError:raise CalendarError("Calendar request outcome unknown; verify before retrying") from None
        return {"status":"submitted"}

    def intent(self,text,admin,actor=""):
        q=" ".join(text.strip().rstrip("?!.,").split())
        date_query=re.fullmatch(r"(?:מה יש(?: לי| לנו)? (?:ביומן(?: המשפחתי)? (היום|מחר|השבוע|"+DAY_PATTERN+r")|(היום|מחר|השבוע|"+DAY_PATTERN+r") ביומן(?: המשפחתי)?)|(?:תבדוק אם|האם) אני פנוי ("+DAY_PATTERN+r"))",q)
        if date_query:
            if not admin or not self.enabled:return "הגישה ליומן אינה מוגדרת לפרופיל הזה."
            day=next(v for v in date_query.groups() if v is not None)
            try:result=self.agenda("week" if day=="השבוע" else day)
            except (CalendarError,ValueError):return "לא הצלחתי לקרוא את היומן כרגע."
            events=result["events"]
            if not events:return "לא נמצאו אירועים ביומן המוגדר בטווח הזה."
            entries=[]
            for e in events[:8]:
                if len(e["start"])==10:stamp=datetime.fromisoformat(e["start"]).strftime("%d.%m")+" כל היום"
                else:stamp=datetime.fromisoformat(e["start"]).strftime("%d.%m %H:%M")
                entries.append(stamp+" — "+e["title"])
            return "ביומן המוגדר: "+"; ".join(entries)+(". קיימים אירועים נוספים." if len(events)>8 or result["truncated"] else ".")
        if q in ("אשר אירוע","אשר את האירוע","תאשר את האירוע","בטל אירוע","בטל את האירוע"):
            if not admin or not actor:return "לא ניתן לאשר אירוע בשיחה הזו."
            with self.lock:
                matches=[k for k,v in self.pending.items() if v[0]==actor and v[2]>self.clock()]
                if len(matches)!=1:return "אין אירוע אחד שממתין לאישור בשיחה הזו."
                key=matches[0]
                if q.startswith("בטל"):
                    self.pending.pop(key,None)
                    return "ביטלתי את הבקשה. היומן לא שונה."
            try:self.confirm(key,actor)
            except CalendarError:return "לא ניתן לוודא שהאירוע נוצר. בדוק ביומן לפני ניסיון נוסף."
            return "שלחתי בקשה להוספת האירוע ליומן."
        # Support either title-first or date-first with an unambiguous 24h time.
        prefix=r"(?:תוסיף|הוסף|תקבע|קבע|תיצור|צור) (?:לי )?"
        time_pattern=r" ב(?:שעה )?[- ]?(\d{1,2}):(\d{2})"
        m=re.fullmatch(prefix+r"(?:ליומן|אירוע|פגישה) ("+DAY_PATTERN+r")"+time_pattern+r" (.+)",q)
        if m:
            day,hour,minute,title=m.groups()
        else:
            m=re.fullmatch(prefix+r"((?:ליומן|אירוע|פגישה|תור) .+?) ("+DAY_PATTERN+r")"+time_pattern,q)
            if m:
                title,day,hour,minute=m.groups()
                title=re.sub(r"^(?:ליומן|אירוע) ","",title)
        if m:
            if not admin or not self.writes or not actor:return "יצירה קולית עדיין לא מחוברת ליומן הזה."
            d=day_date(day,datetime.now(self.zone).date())
            start=clock_time(d,int(hour),int(minute),self.zone)
            if not start:return "ציין שעה תקינה וחד משמעית."
            try:
                with self.lock:
                    for k,v in list(self.pending.items()):
                        if v[0]==actor:self.pending.pop(k,None)
                self.prepare(title,start,start+timedelta(hours=1),actor)
            except (CalendarError,ValueError):return "לא הוכן אירוע. בדוק שהמועד בעתיד."
            return f"הכנתי אירוע: {title}, בתאריך {start:%d.%m.%Y} בשעה {start:%H:%M}, למשך שעה. אמור אשר אירוע כדי להוסיף ליומן, או בטל אירוע."
        if re.match(prefix+r"(?:(?:ליומן|אירוע|פגישה|תור)(?: |$)|.*\bביומן\b)",q) or re.match(r"^(?:תמחק|מחק) (?:אירוע|פגישה)(?: |$)",q):
            return "כדי להוסיף אירוע אמור למשל: תוסיף ליומן מחר ב-15:00 פגישה. ציין שעה בפורמט 24 שעות. לא שיניתי את היומן."
        return None
