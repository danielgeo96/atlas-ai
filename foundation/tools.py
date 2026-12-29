"""Deterministic local intents. No LLM-generated tool invocation."""
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import re
from .core import Answer
from .home import HomeError,device_name,state_label
from .personal import personal_intent


def local_intent(text,state,home,zone):
    q=" ".join(text.strip().rstrip("?!.,").split())
    if q in ("מה השעה","מה השעה עכשיו"):
        return "עכשיו השעה "+datetime.now(ZoneInfo(zone)).strftime("%H:%M")
    if q in ("מה התאריך","איזה תאריך היום"):
        return "היום "+datetime.now(ZoneInfo(zone)).strftime("%d.%m.%Y")
    personal=personal_intent(q,state,zone)
    if personal is not None:return personal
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
    result=home_intent(q,home)
    if result is not None:return result
    if q.startswith(("תזכיר לי ","תזכירי לי ")): return "אפשר לקבוע תזכורת בעוד דקות, שעות או ימים, או לומר למשל: תזכיר לי מחר ב-08:30 לשתות מים."
    return None

# Match only whole commands and configured device names. No LLM action dispatch.
HOME_VERBS={
    "תדליק":"on","הדלק":"on","תדליקי":"on","הדלקי":"on",
    "תכבה":"off","כבה":"off","תכבי":"off","כבי":"off",
    "תפתח":"open","פתח":"open","תפתחי":"open","פתחי":"open",
    "תסגור":"close","סגור":"close","תסגרי":"close","סגרי":"close",
    "להדליק":"on","לכבות":"off","לפתוח":"open","לסגור":"close",
}
def home_intent(q,home):
    q=device_name(q)
    q=re.sub(r"^בבקשה[, ]+","",q)
    q=re.sub(r"[, ]+בבקשה$","",q)
    # Bound the grammar to explicit command wrappers; never infer a device or action.
    q=re.sub(r"^(?:אתה יכול|את יכולה|אפשר|תוכל|תוכלי)(?: בבקשה)? ", "תוכל ", q)
    action=None;target=None
    # Polite infinitives are accepted only after an explicit request.
    cmd=re.fullmatch(r"(?:תוכל |תוכלי )?("+ "|".join(HOME_VERBS)+r") (?:את )?(.+)",q)
    if cmd and (not cmd[1].startswith("ל") or q.startswith(("תוכל ","תוכלי "))):
        action=HOME_VERBS[cmd[1]];target=cmd[2]
    else:
        m=re.fullmatch(r"(?:מה מצב|מה המצב של|מה הערך של) (.+)",q)
        if m:target=m[1]
        else:
            m=re.fullmatch(r"האם (.+) (?:דולק|דולקת|כבוי|כבויה|פתוח|פתוחה|סגור|סגורה)",q)
            if m:target=m[1]
    if target is None:return None
    matches=[]
    for d in home.devices.values():
        names={device_name(a) for a in (d.label,*d.aliases)}
        names|={"ה"+a for a in names if not a.startswith("ה")}
        if target in names:matches.append(d)
    if len(matches)>1:return "מצאתי יותר ממכשיר אחד בשם הזה. ציין שם מדויק."
    if not matches:
        if action:return "לא זיהיתי מכשיר מורשה מתאים. איזה מכשיר התכוונת?"
        return None
    d=matches[0]
    prefix="בסימולציה: " if home.simulated else ""
    if action is None:
        try:return prefix+d.label+": "+state_label(d.id,home.read(d.id))+"."
        except HomeError:return "לא הצלחתי לבדוק את מצב המכשיר."
    if action not in d.commands:return "הפעולה אינה מורשית למכשיר הזה."
    try:
        if not home.simulated:
            if action not in d.voice_commands:return "הפעולה דורשת שימוש במסך הבקרה ואישור מתאים."
            r=home.voice_command(d.id,action)
        else:
            if d.sensitive:return "הפעולה דורשת שימוש במסך הבקרה ואישור מתאים."
            r=home.command(d.id,action)
        if r["status"]=="verified":
            verb={"on":"הדלקתי","off":"כיביתי","open":"פתחתי","close":"סגרתי"}[action]
            return prefix+verb+" את "+d.label+"."
        return prefix+"שלחתי בקשה, אבל מצב המכשיר לא אומת."
    except HomeError:return "לא ניתן לבצע את הפעולה."
