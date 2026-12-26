"""Deterministic local intents. No LLM-generated tool invocation."""
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import re
from .core import Answer
from .home import HomeError


def local_intent(text,state,home,zone):
    q=" ".join(text.strip().rstrip("?!.,").split())
    if q in ("מה השעה","מה השעה עכשיו"):
        return "עכשיו השעה "+datetime.now(ZoneInfo(zone)).strftime("%H:%M")
    if q in ("מה התאריך","איזה תאריך היום"):
        return "היום "+datetime.now(ZoneInfo(zone)).strftime("%d.%m.%Y")
    m=re.fullmatch(r"(?:תזכיר לי|תזכירי לי) בעוד (\d{1,4}) (דקה|דקות|שעה|שעות) (.+)",q)
    if m:
        n=int(m[1])*(60 if m[2] in ("שעה","שעות") else 1)
        if 1<=n<=10080:
            state.add_reminder(m[3],datetime.now(ZoneInfo(zone))+timedelta(minutes=n))
            return "קבעתי תזכורת: "+m[3]+f", בעוד {m[1]} {m[2]}."
        return "זמן התזכורת אינו נתמך."
    m=re.fullmatch(r"(?:תוסיף משימה|הוסף משימה) (.+)",q)
    if m:
        state.add_task(m[1]); return "הוספתי משימה: "+m[1]
    if q in ("מה המשימות שלי","מה המשימות","תראה לי משימות"):
        items=[t["text"] for t in state.tasks() if not t["done"]]
        return "המשימות שלך: "+", ".join(items) if items else "אין משימות פתוחות."
    if q in ("מה אתה זוכר עליי","מה אתה זוכר עלי","מה אתה זוכר"):
        memories=state.memories()
        return "אני זוכר: "+"; ".join(m["content"] for m in memories) if memories else "עוד לא שמרת אצלי זיכרונות."
    m=re.fullmatch(r"(?:תזכור ש|זכור ש|תזכור ש? )(.+)",q)
    if m:
        content=m[1].strip()
        state.remember(content[:100],content)
        return "שמרתי את זה בזיכרון המקומי."
    m=re.fullmatch(r"(?:תבטל את התזכורת|בטל תזכורת) (.+)",q)
    if m:
        items=[r for r in state.reminders() if r["text"]==m[1] and not r["ack"]]
        if len(items)==1:
            state.cancel_reminder(items[0]["id"]);return "ביטלתי את התזכורת."
        return "לא נמצאה תזכורת אחת מתאימה; אפשר לבחור במסך הניהול."
    # Exact approved aliases only. Sensitive actions require UI confirmation.
    for d in home.devices.values():
        aliases=(d.label,"ה"+d.label)
        if q in tuple(prefix+" "+alias for prefix in ("מה מצב","מה המצב של","מה הערך של") for alias in aliases):
            try: return ("בסימולציה: " if home.simulated else "")+d.label+": "+home.read(d.id)
            except HomeError: return "לא הצלחתי לבדוק את מצב המכשיר."
        actions={"תדליק":"on","הדלק":"on","תכבה":"off","כבה":"off","תפתח":"open","פתח":"open","תסגור":"close","סגור":"close"}
        for prefix,action in actions.items():
            if q in tuple(prefix+middle+alias for middle in (" "," את ") for alias in aliases):
                # Do not generate a confirmation token that cannot be shown in speech.
                if d.sensitive or not home.simulated: return "הפעולה דורשת שימוש במסך הבקרה ואישור מתאים."
                try:
                    r=home.command(d.id,action)
                    return "בסימולציה: הפעולה אושרה." if r["status"]=="verified" else "הפעולה לא אומתה."
                except HomeError:
                    return "לא ניתן לבצע את הפעולה."
    if q.startswith(("תדליק ","תכבה ","תפתח ","תסגור ","הדלק ","כבה ","פתח ","סגור ")): return "לא זיהיתי מכשיר מורשה מתאים. איזה מכשיר התכוונת?"
    if q.startswith(("תזכיר לי ","תזכירי לי ")): return "אפשר כרגע לקבוע תזכורת יחסית בדקות או שעות, או לבחור מועד מדויק במסך הניהול."
    return None
