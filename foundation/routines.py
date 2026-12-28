"""Profile-local daily routines and a specifically assigned HA to-do list."""
from datetime import datetime,timedelta,timezone
import re
from zoneinfo import ZoneInfo
from .home import HomeError
from .personal import clock_time

class Routines:
    def __init__(self,state,home,entity="",zone="Asia/Jerusalem",dog_state=None,dog="", home_access=False):
        self.state=state;self.home=home;self.entity=entity;self.zone=ZoneInfo(zone)
        self.dog_state=dog_state;self.dog=dog;self.home_access=home_access
        if entity and (not re.fullmatch(r"todo\.[a-z0-9_]+",entity) or home.simulated):
            raise ValueError("Personal reminders need an explicitly assigned live todo entity")

    def intent(self,text,calendar,weather):
        q=" ".join(text.strip().rstrip("?!.,").split())
        m=re.fullmatch(r"(?:תזכיר לי|קבע לי|תגדיר לי) תדריך בוקר כל יום ב(?:שעה )?[- ]?(\d{1,2}):(\d{2})",q)
        if m:
            now=datetime.now(self.zone)
            due=clock_time(now.date(),int(m[1]),int(m[2]),self.zone)
            if due and due<=now:due=clock_time(now.date()+timedelta(days=1),int(m[1]),int(m[2]),self.zone)
            if not due:return "בחר שעה תקינה לתדריך הבוקר."
            for item in self.state.reminders():
                if item["text"]=="תדריך בוקר" and item["repeat_days"]==1 and not item["ack"]:
                    self.state.cancel_reminder(item["id"])
            self.state.add_reminder("תדריך בוקר",due,repeat_days=1,repeat_zone=self.zone.key)
            return "קבעתי תזכורת יומית לתדריך הבוקר בשעה "+due.strftime("%H:%M")+". אמור תדריך בוקר כדי לשמוע אותו."
        if q in ("מצב לילה","מצב שקט","תעבור למצב שקט","תענה בקצרה"):
            self.state.set_setting("tone","brief")
            return "אענה בקצרה. עוצמת הרמקול והאזעקות לא השתנו."
        if q in ("מצב רגיל","בטל מצב שקט","בטל מצב לילה"):
            self.state.set_setting("tone","warm")
            return "חזרתי לסגנון השיחה הרגיל."
        if q in ("מה מצב הבית","בדוק את הבית","תבדוק מה לא מחובר","בדיקת הבית"):
            if not self.home_access:return "אין לפרופיל הזה הרשאה לבדוק את הבית."
            if self.home.simulated:return "הבית החכם עדיין בסימולציה; לא בדקתי מכשירים אמיתיים."
            try:devices=self.home.list()
            except HomeError:return "לא הצלחתי לבדוק את הבית כרגע."
            offline=[d["label"] for d in devices if not d["available"]]
            return f"בדקתי {len(devices)} מכשירים מורשים. "+("לא זמינים: "+", ".join(offline[:12]) if offline else "כולם זמינים כרגע.")+" זו בדיקת חיבור בלבד."
        if q in ("בוקר טוב","תדריך בוקר","מה צפוי לי היום","מה יש לי היום"):
            parts=["בוקר טוב! הנה מה שמחכה לך היום."]
            if calendar.enabled:
                parts.append(calendar.intent("מה יש לי ביומן היום",True))
            else:parts.append("היומן האישי עדיין לא מחובר.")
            tasks=[t["text"] for t in self.state.tasks() if not t["done"]]
            parts.append("משימות פתוחות: "+", ".join(tasks[:5]) if tasks else "אין משימות מקומיות פתוחות.")
            try:
                forecast=weather.intent("מה מזג האוויר היום")
                if forecast:parts.append(forecast)
            except (ValueError,HomeError):pass
            return " ".join(parts)
        m=re.fullmatch(r"(?:תוסיף|הוסף) (?:ל(?:אפל )?רשימת התזכורות שלי|לתזכורות באפל|לתזכורות שלי) (.+)",q)
        listing=q in ("מה בתזכורות של אפל","מה בתזכורות באפל","מה ברשימת התזכורות שלי","מה התזכורות באפל")
        if m or listing:
            if not self.entity:return "רשימת התזכורות האישית באפל עדיין לא מחוברת."
            try:
                if m:
                    if not 1<=len(m[1])<=250:return "ציין תזכורת קצרה."
                    self.home.request("POST","/api/services/todo/add_item",json={"entity_id":self.entity,"item":m[1]})
                    return "שלחתי בקשה להוסיף את התזכורת לרשימה האישית שלך."
                result=self.home.request("POST","/api/services/todo/get_items?return_response",json={"entity_id":self.entity,"status":["needs_action"]})
                items=result["service_response"][self.entity]["items"]
                if not isinstance(items,list):raise ValueError()
                names=[i["summary"][:250] for i in items[:10] if isinstance(i,dict) and isinstance(i.get("summary"),str)]
                return "התזכורות שלך: "+"; ".join(names) if names else "אין תזכורות פתוחות ברשימה המוגדרת."
            except (HomeError,KeyError,ValueError,TypeError):
                return "לא הצלחנו לאמת את התוצאה ברשימת התזכורות. בדוק באפל לפני ניסיון נוסף."
        if self.dog_state and self.dog:
            dog=re.escape(self.dog)
            if re.fullmatch(r"(?:האכלתי|נתתי אוכל ל) ?"+dog,q):
                self.dog_state.set_setting("dog_last_food",datetime.now(self.zone).isoformat())
                return "שמרתי את שעת ההאכלה האחרונה."
            if re.fullmatch(r"(?:טיילתי עם|יצאתי עם) "+dog,q):
                self.dog_state.set_setting("dog_last_walk",datetime.now(self.zone).isoformat())
                return "שמרתי את שעת הטיול האחרון."
            if re.fullmatch(r"(?:מתי (?:הכלב|"+dog+r") (?:אכל|יצא|טייל)|מה מצב הכלב)",q):
                parts=[]
                for key,label in (("dog_last_food","האכלה אחרונה"),("dog_last_walk","טיול אחרון")):
                    value=self.dog_state.setting(key)
                    try:stamp=datetime.fromisoformat(value).astimezone(self.zone).strftime("%d.%m %H:%M")
                    except ValueError:stamp="לא נרשם"
                    parts.append(label+": "+stamp)
                return ". ".join(parts)+"."
        return None
