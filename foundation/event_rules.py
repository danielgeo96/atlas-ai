"""Private event reminders and narrowly scoped, explicitly confirmed light automations.

No LLM-generated code, arbitrary actions, GPS coordinates, or HA automation writes.
Only observed transitions while running qualify; reconnect/restart establishes a baseline.
"""
from datetime import datetime, timezone, timedelta
from threading import Event, Lock, Thread
from time import monotonic
import math
import re
import secrets
from .home import HomeError, device_name


class EventRules:
    def __init__(self,home,state,*,home_access=False,admin=False,presence="",automation=False,clock=monotonic):
        self.home=home;self.state=state;self.home_access=home_access;self.admin=admin
        self.presence=presence;self.automation=automation and admin;self.clock=clock
        self.lock=Lock();self.pending={};self.baselines={};self.stop_event=Event();self.thread=None
        if presence and (not home_access or home.simulated or not re.fullmatch(r"person\.[a-z0-9_]+",presence)):
            raise ValueError("Invalid private presence mapping")
        state.execute("""CREATE TABLE IF NOT EXISTS event_rules(
            id TEXT PRIMARY KEY, entity TEXT NOT NULL, mode TEXT NOT NULL, value TEXT NOT NULL,
            action TEXT NOT NULL, target TEXT NOT NULL, message TEXT NOT NULL, description TEXT NOT NULL,
            repeat INTEGER NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
            last_fire TEXT NOT NULL DEFAULT '', result TEXT NOT NULL DEFAULT '')""")

    def _device(self,name):
        matches=[d for d in self.home.devices.values() if device_name(name) in {device_name(a) for a in (d.label,*d.aliases)}]
        return matches[0] if len(matches)==1 else None

    def _trigger(self,text):
        if text in ("אגיע הביתה","אני מגיע הביתה","אני מגיעה הביתה","אחזור הביתה","אני חוזר הביתה","אני חוזרת הביתה"):
            return (self.presence,"presence","home","כשאגיע הביתה") if self.presence else None
        if text in ("אצא מהבית","אני יוצא מהבית","אני יוצאת מהבית","אעזוב את הבית"):
            return (self.presence,"presence","away","כשאצא מהבית") if self.presence else None
        m=re.fullmatch(r"(.+?) (?:הופך ל|הופכת ל)?(פעיל|פעילה|לא פעיל|לא פעילה|דולק|דולקת|כבוי|כבויה)",text)
        if m:
            d=self._device(m[1])
            if not d or not d.id.startswith(("binary_sensor.","light.")):return None
            value="off" if m[2] in ("לא פעיל","לא פעילה","כבוי","כבויה") else "on"
            return d.id,"equals",value,d.label+" "+m[2]
        m=re.fullmatch(r"(.+?) (?:יורד|יורדת|נמוך|נמוכה|עולה|גבוה|גבוהה) (מתחת|מעל) ל[- ]?(-?\d+(?:\.\d+)?)",text)
        if m:
            d=self._device(m[1])
            try:value=float(m[3])
            except ValueError:return None
            if not d or not d.id.startswith("sensor.") or not math.isfinite(value) or abs(value)>1e8:return None
            return d.id, "below" if m[2]=="מתחת" else "above",str(value),d.label+" "+m[2]+" ל-"+str(value)
        return None

    def _allowed(self,rule):
        if not self.home_access or self.home.simulated:return False
        entity=rule["entity"];mode=rule["mode"];value=rule["value"]
        if mode=="presence":
            valid=bool(self.presence and entity==self.presence and value in ("home","away"))
        elif mode=="equals":
            valid=entity in self.home.devices and entity.startswith(("binary_sensor.","light.")) and value in ("on","off")
        elif mode in ("below","above"):
            try:valid=entity in self.home.devices and entity.startswith("sensor.") and math.isfinite(float(value)) and abs(float(value))<=1e8
            except (ValueError,TypeError):valid=False
        else:valid=False
        if not valid:return False
        if rule["action"]=="remind":return bool(1<=len(rule["message"])<=250)
        if rule["action"] in ("on","off") and self.automation and not entity.startswith("light."):
            d=self.home.devices.get(rule["target"])
            return bool(d and d.id.startswith("light.") and d.id!=entity and rule["action"] in d.commands and rule["action"] in d.voice_commands)
        return False

    def list(self):
        return self.state.rows("SELECT id,description,enabled,repeat,last_fire,result FROM event_rules ORDER BY rowid DESC")

    def delete(self,ident):
        with self.lock:
            self.baselines.pop(ident,None)
            return self.state.execute("DELETE FROM event_rules WHERE id=?",(ident,))==1

    def intent(self,text,session):
        q=" ".join(text.strip().rstrip("?!.,").split())
        if q in ("מה האוטומציות שלי","מה כללי הבית שלי","מה תזכורות האירועים שלי","הצג כללים"):
            rows=self.list()
            return "הכללים שלך: "+"; ".join(r["id"]+" "+r["description"]+(" (פעיל)" if r["enabled"] else " (הסתיים)") for r in rows[:20]) if rows else "אין כללים שמורים."
        m=re.fullmatch(r"(?:בטל|מחק) (?:כלל|אוטומציה) ([a-f0-9]{8})",q)
        if m:return "מחקתי את הכלל." if self.delete(m[1]) else "לא נמצא כלל כזה בפרופיל שלך."
        if q in ("אשר כלל","אשר אוטומציה","בטל כלל","בטל אוטומציה"):
            with self.lock:
                draft=self.pending.pop(session,None) if session else None
                if not draft or draft[0]<=self.clock():return "אין כלל שממתין לאישור בשיחה הזו."
                if q.startswith("בטל"):return "ביטלתי את הטיוטה."
                rule=draft[1]
                if not self._allowed(rule):return "ההרשאה לכלל אינה זמינה."
                if len(self.list())>=20:return "ניתן לשמור עד 20 כללים. מחק כלל ישן."
                ident=secrets.token_hex(4)
                self.state.execute("""INSERT INTO event_rules(id,entity,mode,value,action,target,message,description,repeat)
                    VALUES(?,?,?,?,?,?,?,?,?)""",(ident,*(rule[k] for k in ("entity","mode","value","action","target","message","description","repeat"))))
                return "שמרתי את הכלל "+ident+". הוא יופעל רק במעבר מתאים שיזוהה בזמן שהמערכת פעילה."
        automation=q.startswith(("צור אוטומציה ","תיצור אוטומציה ","תגדיר אוטומציה "))
        reminder=bool(re.match(r"^(?:תזכיר לי|הזכר לי) (?:בכל פעם )?(?:כש|כאשר)",q))
        if not automation and not reminder:return None
        with self.lock:self.pending.pop(session,None)
        if not self.home_access or self.home.simulated:return "כללים לפי אירועים דורשים בית חכם מחובר והרשאה לפרופיל."
        if automation and not self.automation:return "יצירת אוטומציות תאורה דורשת הרשאה נפרדת של מנהל הבית."
        if not session:return "יש לפתוח שיחה מאומתת לפני יצירת כלל."
        # Comma separates the condition from the requested action, preventing ambiguous parsing.
        if automation:
            body=re.sub(r"^(?:צור|תיצור|תגדיר) אוטומציה (?:ש)?(?:כאשר|כש)","",q)
        else:
            body=re.sub(r"^(?:תזכיר לי|הזכר לי) (?:בכל פעם )?(?:כאשר|כש)","",q)
        condition,sep,action=body.partition(",")
        if not sep and reminder:
            # Very common arrival phrasing can be understood without punctuation.
            for phrase in ("אגיע הביתה","אחזור הביתה","אצא מהבית","אעזוב את הבית"):
                if body.startswith(phrase+" "):condition,sep,action=phrase,",",body[len(phrase)+1:];break
        trigger=self._trigger(condition.strip()) if sep else None
        if not trigger:return "לא זיהיתי תנאי מורשה. למשל: תזכיר לי כשאגיע הביתה, להוציא את הכלב. נדרשת ישות נוכחות אישית מחוברת."
        entity,mode,value,label=trigger
        rule={"entity":entity,"mode":mode,"value":value,"target":"","message":"","action":"remind","repeat":int("בכל פעם" in q[:30]),"description":""}
        action=action.strip()
        if automation:
            command=re.fullmatch(r"(תדליק|הדלק|תכבה|כבה) (?:את )?(.+)",action)
            if not command:return "אוטומציה קולית תומכת רק בהדלקה או כיבוי של אור מורשה."
            target=self._device(command[2])
            rule.update(action="on" if command[1] in ("תדליק","הדלק") else "off",target=target.id if target else "",repeat=1,description=label+" — "+(action[:110]))
        else:
            rule.update(message=action,description=label+" — תזכורת: "+action[:150])
        if not self._allowed(rule):return "הכלל אינו מורשה או שהפעולה אינה נתמכת."
        with self.lock:
            self.pending={k:v for k,v in self.pending.items() if v[0]>self.clock()}
            if len(self.pending)>=50 and session not in self.pending:return "יש יותר מדי טיוטות. נסה שוב בעוד דקה."
            self.pending[session]=(self.clock()+60,rule)
        return "הכנתי כלל: "+rule["description"]+(". בכל פעם." if rule["repeat"] else ". פעם אחת.")+" אמור אשר כלל תוך דקה, או בטל כלל."

    def _read(self,entity,mode):
        try:
            if mode=="presence":
                raw=self.home.request("GET","/api/states/"+entity)
                value=raw.get("state") if isinstance(raw,dict) else None
            else:value=self.home.read(entity)
            return value if isinstance(value,str) and value not in ("unknown","unavailable","") else None
        except HomeError:return None

    @staticmethod
    def _match(rule,value):
        if value is None:return None
        if rule["mode"]=="presence":return (value=="home") if rule["value"]=="home" else (value!="home")
        if rule["mode"]=="equals":return value==rule["value"] if value in ("on","off") else None
        try:
            actual=float(value);target=float(rule["value"])
            if not math.isfinite(actual):return None
            return actual<target if rule["mode"]=="below" else actual>target
        except (ValueError,TypeError):return None

    def tick(self):
        if self.home.simulated or not self.home_access:return
        cache={}
        for rule in self.state.rows("SELECT * FROM event_rules WHERE enabled=1 LIMIT 20"):
            if self.stop_event.is_set():break
            if not self._allowed(rule):continue
            key=(rule["entity"],rule["mode"]=="presence")
            if key not in cache:cache[key]=self._read(rule["entity"],rule["mode"])
            active=self._match(rule,cache[key])
            with self.lock:
                ident=rule["id"]
                previous=self.baselines.get(ident)
                self.baselines[ident]=active
                if active is not True or previous is not False:continue
                try:last=datetime.fromisoformat(rule["last_fire"]) if rule["last_fire"] else None
                except ValueError:last=None
                now=datetime.now(timezone.utc)
                if last and now-last<timedelta(seconds=60):continue
                if not self._allowed(rule):continue
                # Claim the observed transition before sending a side effect. Do not retry
                # an uncertain write; deletion/disable wins before a claim.
                claimed=self.state.execute("UPDATE event_rules SET last_fire=?,result='reserved',enabled=? WHERE id=? AND enabled=1 AND last_fire=?",
                    (now.isoformat(),rule["repeat"],ident,rule["last_fire"]))
                if not claimed:continue
                try:
                    if rule["action"]=="remind":
                        self.state.add_reminder(rule["message"],now+timedelta(seconds=5))
                        result="reminder_created"
                    else:
                        response=self.home.voice_command(rule["target"],rule["action"])
                        result="verified" if response.get("status")=="verified" else "unverified"
                except (HomeError,ValueError):result="unverified"
                self.state.execute("UPDATE event_rules SET result=? WHERE id=?",(result,ident))

    def start(self):
        if self.home.simulated or not self.home_access:return
        self.stop_event.clear()
        self.baselines.clear()
        def run():
            while not self.stop_event.is_set():
                try:self.tick()
                except Exception:pass
                self.stop_event.wait(30)
        self.thread=Thread(target=run,daemon=True,name="atlas-event-rules")
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=10)
