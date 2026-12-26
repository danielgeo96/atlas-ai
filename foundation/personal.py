"""Explicit Hebrew task/reminder/memory commands; no model can invoke these implicitly."""
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

NUMBERS={"אחד":1,"אחת":1,"שני":2,"שתי":2,"שניים":2,"שתיים":2,"שלוש":3,"שלושה":3,"ארבע":4,"ארבעה":4,"חמש":5,"חמישה":5,"שש":6,"שישה":6,"שבע":7,"שבעה":7,"שמונה":8,"תשע":9,"תשעה":9,"עשר":10,"עשרה":10,"רבע":15,"חצי":30}
UNITS={"דקה":1,"דקות":1,"שעה":60,"שעות":60,"יום":1440,"ימים":1440}
def relative_minutes(n,unit):
    if n.isdecimal():value=int(n)
    elif n in NUMBERS:
        if n in ("רבע","חצי"):return NUMBERS[n] if unit=="שעה" else None
        value=NUMBERS[n]
    else:return None
    return value*UNITS[unit]

def clock_time(day,hour,minute,zone):
    # Reject invalid or ambiguous wall times around DST rather than silently shifting.
    if not 0<=hour<24 or not 0<=minute<60:return None
    naive=datetime.combine(day,datetime.min.time()).replace(hour=hour,minute=minute)
    c=naive.replace(tzinfo=zone)
    if c.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None)!=naive:return None
    if c.utcoffset()!=naive.replace(tzinfo=zone,fold=1).utcoffset():return None
    return c

def personal_intent(q,state,zone,now=None):
    z=ZoneInfo(zone);current=now or datetime.now(z)
    # Explicit, deterministic task completion/cancellation, exact name only.
    m=re.fullmatch(r"(?:סמן כבוצע|סמן משימה כבוצעה|סיימתי את המשימה|סיימתי משימה|בטל משימה|מחק משימה|פתח מחדש משימה) (.+)",q)
    if m:
        target=m[1]
        items=[t for t in state.tasks() if t["text"]==target]
        if len(items)!=1:return "לא נמצאה משימה אחת בשם הזה. אפשר לבחור משימה במסך הניהול."
        if q.startswith(("בטל משימה ","מחק משימה ")):
            state.delete_task(items[0]["id"]);return "מחקתי את המשימה: "+target
        done=not q.startswith("פתח מחדש משימה ")
        state.finish_task(items[0]["id"],done)
        return ("סימנתי כבוצעה: " if done else "פתחתי מחדש את המשימה: ")+target
    m=re.fullmatch(r"(?:תשכח את|שכח את|מחק זיכרון) (.+)",q)
    if m:
        target=m[1]
        items=[v for v in state.memories() if v["label"]==target or v["content"]==target]
        if len(items)!=1:return "לא נמצא זיכרון אחד בשם הזה. אפשר לבחור זיכרון במסך הניהול."
        state.delete_memory(items[0]["id"]);return "מחקתי את הזיכרון המקומי."
    single=re.fullmatch(r"(?:תזכיר לי|תזכירי לי) בעוד (דקה|שעה|יום) (.+)",q)
    if single:
        q="תזכיר לי בעוד 1 "+single[1]+" "+single[2]
    m=re.fullmatch(r"(?:תזכיר לי|תזכירי לי) בעוד (\d{1,4}|[א-ת]+) (דקה|דקות|שעה|שעות|יום|ימים) (.+)",q)
    if m:
        mins=relative_minutes(m[1],m[2])
        if mins is None or not 1<=mins<=10080:return "בחר זמן תזכורת בין דקה לשבוע."
        # Relative intervals are elapsed time, even when daylight saving changes.
        due=current.astimezone(timezone.utc)+timedelta(minutes=mins)
        state.add_reminder(m[3],due)
        return "קבעתי תזכורת: "+m[3]+", "+due.astimezone(z).strftime("%d.%m בשעה %H:%M")+"."
    m=re.fullmatch(r"(?:תזכיר לי|תזכירי לי) (היום|מחר|מחרתיים) ב(?:שעה )?[- ]?(\d{1,2}):(\d{2}) (.+)",q)
    if m:
        day=current.date()+timedelta(days={"היום":0,"מחר":1,"מחרתיים":2}[m[1]])
        due=clock_time(day,int(m[2]),int(m[3]),z)
        if due is None or due.astimezone(timezone.utc)<=current.astimezone(timezone.utc):return "השעה אינה תקינה או כבר עברה. ציין שעה עתידית בפורמט 24 שעות."
        state.add_reminder(m[4],due)
        return "קבעתי תזכורת: "+m[4]+", "+due.strftime("%d.%m בשעה %H:%M")+"."
    if q in ("מה התזכורות שלי","מה התזכורות","תראה לי תזכורות"):
        items=[r for r in state.reminders() if not r["ack"]]
        if not items:return "אין תזכורות פתוחות."
        entries=[r["text"]+" — "+datetime.fromisoformat(r["due"]).astimezone(z).strftime("%d.%m %H:%M") for r in items[:8]]
        return "התזכורות שלך: "+"; ".join(entries)+(f". ועוד {len(items)-8}." if len(items)>8 else ".")
    return None
