"""Private household preset; no names in source or public assets."""
import json
import re
import httpx

PROFILE_URL="https://atlas-token-serivce.daniel96geo.workers.dev/v1/profile"
WEATHER_URL="https://atlas-token-serivce.daniel96geo.workers.dev/v1/weather"

def validate(data):
    if not isinstance(data,dict):return {}
    return {k:v for k,v in data.items() if k in ("owner","partner","dog","home_city") and isinstance(v,str) and 1<=len(v)<=50 and re.fullmatch(r"[\w .'-]+",v) and not any(c.isdigit() or c=="_" for c in v)}

def load_profile(state,token="",client=None):
    if token:
        try:
            with httpx.Client(timeout=8,follow_redirects=False,trust_env=False) as default:
                r=(client or default).get(PROFILE_URL,headers={"Authorization":"Bearer "+token})
                r.raise_for_status()
                result=validate(r.json())
                if result:
                    state.set_setting("household_preset",json.dumps(result,ensure_ascii=False))
                    return result
        except (httpx.HTTPError,ValueError,TypeError):pass
    try:return validate(json.loads(state.setting("household_preset","{}")))
    except (ValueError,TypeError):return {}

def household_intent(text,p):
    q=" ".join(text.strip().rstrip("?!.,").split())
    for key,queries,prefix in (
        ("owner",("איך קוראים לי","מה שמי","מה השם שלי","מי אני"),"קוראים לך "),
        ("partner",("איך קוראים לאשתי","מה שמה של אשתי","מה השם של אשתי","מי אשתי"),"לאשתך קוראים "),
        ("dog",("איך קוראים לכלב שלי","מה שם הכלב שלי","מה השם של הכלב שלי"),"לכלב שלך קוראים ")):
        if q in queries and p.get(key):return prefix+p[key]+"."
    return None

def household_context(p):
    return ". ".join(label+p[key] for key,label in (("owner","שם המשתמש: "),("partner","שם אשתו: "),("dog","שם הכלב: "),("home_city","עיר הבית: ")) if p.get(key))

class CityWeather:
    """Only explicit city and day are sent to the existing weather service."""
    def __init__(self,token,home_city="",client=None):
        self.token=token;self.home_city=home_city;self.client=client
    def intent(self,text):
        q=" ".join(text.strip().rstrip("?!.,").split())
        q=re.sub(r"^(?:תגיד לי|תאמר לי|תבדוק לי|תוכל להגיד לי|אתה יכול להגיד לי|אתה יכול לבדוק לי|אפשר לדעת) ","",q)
        m=re.fullmatch(r"(?:(?:מה|איך) (?:יהיה |הולך להיות )?(?:ה)?מזג (?:ה)?אוו?יר|מה התחזית|(?:האם )?יהיה גשם)(?: (.*))?",q)
        if not m:return None
        rest=m[1] or ""
        days=[part for part in rest.split() if part in ("היום","מחר","עכשיו","והיום","ומחר","ועכשיו")]
        if len(days)>1:return "בחר יום אחד: היום או מחר."
        day="tomorrow" if "מחר" in days else "today"
        rest=re.sub(r"\b(?:היום|מחר|עכשיו)\b","",rest).strip()
        city=rest[1:].strip() if rest.startswith("ב") else self.home_city if not rest else ""
        if not city or not re.fullmatch(r"[^\W\d_][\w .׳'״-]{0,49}",city) or any(c.isdigit() or c=="_" for c in city):
            return "באיזו עיר לבדוק את התחזית להיום או למחר?"
        # Normalize common Hebrew transcription variants for this public city only.
        if re.fullmatch(r"פתח (?:תקוויה|תיקווה|תקוה|תקווה|תיקוה)",city):
            city="פתח תקווה"
        try:
            with httpx.Client(timeout=12,follow_redirects=False,trust_env=False) as default:
                r=(self.client or default).post(WEATHER_URL,headers={"Authorization":"Bearer "+self.token},json={"city":city,"day":day})
                r.raise_for_status();data=r.json()
                if data.get("provider")=="weather" and isinstance(data.get("text"),str):return data["text"][:1500]
        except (httpx.HTTPError,ValueError,TypeError,AttributeError):pass
        return "לא הצלחתי לקבל תחזית עדכנית כרגע."
