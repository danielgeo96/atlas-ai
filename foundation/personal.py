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
    # Shopping list is profile-local, deduplicated, and never a model action.
    if q in ("מה ברשימת הקניות","מה ברשימת הקניות שלי","תראה לי את רשימת הקניות","מה צריך לקנות","רשימת קניות"):
        items=[x["text"] for x in state.shopping() if not x["done"]]
        if not items:return "רשימת הקניות שלך ריקה."
        return "ברשימת הקניות: "+", ".join(items[:12])+(f". ועוד {len(items)-12} פריטים." if len(items)>12 else ".")
    m=re.fullmatch(r"(?:תוסיף|הוסף|תוסיפי|הוסיפי) (?:לרשימת הקניות|לקניות) (.+)",q) or re.fullmatch(r"(?:תוסיף|הוסף|תוסיפי|הוסיפי) (.+) (?:לרשימת הקניות|לקניות)",q)
    if m:
        try:item=state.add_shopping(m[1])
        except ValueError:return "לא הוספתי פריט. ציין פריט קצר או פנה מקום ברשימת הקניות."
        return "הפריט ברשימת הקניות: "+item["text"]+"."
    m=re.fullmatch(r"(?:מחק מרשימת הקניות|תמחק מרשימת הקניות|הסר מרשימת הקניות|סמן שקניתי|פתח מחדש פריט קניות) (.+)",q)
    if m:
        try:item=state.find_shopping(m[1])
        except ValueError:item=None
        if not item:return "לא נמצא פריט מתאים ברשימת הקניות."
        if q.startswith(("מחק ","תמחק ","הסר ")):
            state.delete_shopping(item["id"]);return "הסרתי מרשימת הקניות: "+item["text"]+"."
        done=not q.startswith("פתח מחדש")
        state.finish_shopping(item["id"],done);return ("סימנתי כנקנה: " if done else "החזרתי לרשימת הקניות: ")+item["text"]+"."
    # Incomplete explicit shopping requests stay local rather than leaking to a model.
    if re.match(r"^(?:תוסיף|הוסף|תוסיפי|הוסיפי|מחק|תמחק|הסר|סמן|פתח מחדש) .*?(?:רשימת הקניות|שקניתי|פריט קניות)(?: |$)",q):
        return "ציין פריט אחד, למשל: תוסיף חלב לרשימת הקניות."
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
    # Timers remain in the durable local reminder inbox and do not need a model.
    m=re.fullmatch(r"(?:שים|תשים|הפעל|תפעיל|קבע|תגדיר) (?:לי )?טיימר ל[ -]?(\d{1,5}|[א-ת]+) (שניות|שנייה|שניה|דקות|דקה|שעות|שעה)(?: (?:בשם|ל) (.+))?",q)
    if m:
        n=m[1];unit=m[2];label=m[3] or "טיימר"
        if unit in ("שניות","שנייה","שניה"):
            value=int(n) if n.isdecimal() else NUMBERS.get(n,0)
        else:
            mins=relative_minutes(n,unit)
            value=60*mins if mins is not None else 0
        if not 1<=value<=86400:return "בחר טיימר בין שנייה ל-24 שעות."
        due=current.astimezone(timezone.utc)+timedelta(seconds=value)
        state.add_reminder(label,due,kind="timer")
        return f"הפעלתי טיימר ל-{value} שניות: {label}."
    m=re.fullmatch(r"(?:בטל|תבטל) טיימר(?: (.+))?",q)
    if m:
        items=[r for r in state.reminders() if r["kind"]=="timer" and not r["ack"] and (not m[1] or r["text"]==m[1])]
        if len(items)!=1:return "לא נמצא טיימר אחד מתאים. ציין שם מדויק."
        state.cancel_reminder(items[0]["id"]);return "ביטלתי את הטיימר."
    if q in ("מה הטיימרים שלי","מה הטיימרים","כמה זמן נשאר בטיימר"):
        items=[r for r in state.reminders() if r["kind"]=="timer" and not r["ack"]]
        if not items:return "אין טיימרים פעילים."
        return "טיימרים: "+"; ".join(f'{r["text"]} — {max(0,int((datetime.fromisoformat(r["due"])-current.astimezone(timezone.utc)).total_seconds()))} שניות' for r in items[:8])
    if re.match(r"^(?:שים|תשים|הפעל|תפעיל|קבע|תגדיר) (?:לי )?טיימר",q):return "אפשר לומר למשל: שים טיימר ל-5 דקות."
    m=re.fullmatch(r"(?:תזכיר לי|תזכירי לי) (כל יום|כל שבוע) ב(?:שעה )?[- ]?(\d{1,2}):(\d{2}) (.+)",q)
    if m:
        repeat=1 if m[1]=="כל יום" else 7
        due=clock_time(current.date(),int(m[2]),int(m[3]),z)
        if not due:return "ציין שעה תקינה בפורמט 24 שעות."
        if due.astimezone(timezone.utc)<=current.astimezone(timezone.utc):
            due=clock_time(current.date()+timedelta(days=repeat),int(m[2]),int(m[3]),z)
        if due is None:return "מועד התזכורת אינו חד משמעי; בחר שעה אחרת."
        state.add_reminder(m[4],due,repeat_days=repeat,repeat_zone=zone)
        return "קבעתי תזכורת חוזרת: "+m[4]+", "+m[1]+" בשעה "+due.strftime("%H:%M")+"."
    q=re.sub(r"^(תזכיר לי|תזכירי לי) עוד ",r"\1 בעוד ",q)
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
        items=[r for r in state.reminders() if not r["ack"] and r["kind"]!="timer"]
        if not items:return "אין תזכורות פתוחות."
        entries=[r["text"]+" — "+datetime.fromisoformat(r["due"]).astimezone(z).strftime("%d.%m %H:%M") for r in items[:8]]
        return "התזכורות שלך: "+"; ".join(entries)+(f". ועוד {len(items)-8}." if len(items)>8 else ".")
    return None
