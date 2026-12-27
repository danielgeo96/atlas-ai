"""Fresh search snippets and explicitly assigned private HA travel sensor.
No model sees the private traffic or briefing contents; no paid API assumed.
"""
from datetime import datetime,timezone,timedelta
import math
import re
from .home import HomeError

class DailyInfo:
    def __init__(self,state,home,web,traffic=""):
        self.state=state;self.home=home;self.web=web;self.traffic=traffic
        if traffic and (home.simulated or not re.fullmatch(r"sensor\.[a-z0-9_]+",traffic)):
            raise ValueError("Invalid private trip sensor")

    def travel(self):
        if not self.traffic:return "זמן נסיעה אישי עדיין לא חובר."
        try:
            raw=self.home.request("GET","/api/states/"+self.traffic)
            duration=float(raw["state"])
            unit=raw["attributes"]["unit_of_measurement"]
            stamp=datetime.fromisoformat(raw["last_updated"])
            if stamp.tzinfo is None or not math.isfinite(duration) or duration<0:raise ValueError()
            age=datetime.now(timezone.utc)-stamp
            if age>timedelta(minutes=30) or age<timedelta(minutes=-2):return "נתון זמן הנסיעה אינו עדכני כרגע."
            if unit in ("min","minutes","minute","דקות"):minutes=duration
            elif unit in ("h","hours","hour"):minutes=duration*60
            elif unit in ("s","seconds","second"):minutes=duration/60
            else:raise ValueError()
            if minutes>1440:raise ValueError()
            return f"זמן הנסיעה במסלול האישי שהוגדר: כ-{round(minutes)} דקות, לפי החיישן המעודכן ב-Home Assistant."
        except (HomeError,ValueError,TypeError,KeyError,OverflowError):return "לא הצלחתי לקבל זמן נסיעה עדכני."

    def news(self):
        # Fixed query; never include private profile information or personal calendar.
        if not self.web.enabled:return {"text":"חדשות עדכניות דורשות חיבור למנוע החיפוש החינמי שהוגדר.","sources":[]}
        return self.web.search("חדשות ישראל היום כותרות עדכניות",news=True)

    def intent(self,text):
        q=" ".join(text.strip().rstrip("?!.,").split())
        if q in ("תוסיף חדשות לתדריך הבוקר","הוסף חדשות לתדריך הבוקר"):
            if not self.web.enabled:return {"text":"מנוע החיפוש עדיין לא חובר. לא הפעלתי חדשות אוטומטיות.","sources":[]}
            self.state.set_setting("briefing_news","yes")
            return {"text":"הוספתי תוצאות חיפוש חדשות לתדריך האישי שלך.","sources":[]}
        if q in ("תסיר חדשות מתדריך הבוקר","הסר חדשות מתדריך הבוקר"):
            self.state.set_setting("briefing_news","no")
            return {"text":"הסרתי חדשות מהתדריך האישי.","sources":[]}
        if q in ("מה החדשות היום","מה חדש בארץ","תן לי חדשות","תן לי כותרות","מה הכותרות היום","מה החדשות"):
            return self.news()
        if q in ("כמה זמן הנסיעה שלי","מה מצב התנועה במסלול שלי","כמה זמן לוקח לי להגיע לעבודה","מה זמן הנסיעה שלי"):
            return {"text":self.travel(),"sources":[]}
        return None

    def briefing(self):
        parts=[];sources=[]
        if self.traffic:parts.append(self.travel())
        if self.state.setting("briefing_news")=="yes":
            result=self.news();parts.append(result["text"]);sources=result["sources"]
        return {"text":" ".join(parts),"sources":sources} if parts else None
