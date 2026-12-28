"""Opt-in current weather using a configured location (no inferred location)."""
import math
import httpx
import re


class Weather:
    def __init__(self,latitude=None,longitude=None,label="",client=None):
        self.label=label.strip() if isinstance(label,str) else ""
        self.client=client
        self.coords=None
        if latitude not in (None,"") or longitude not in (None,"") or self.label:
            try:lat,lon=float(latitude),float(longitude)
            except (TypeError,ValueError):raise ValueError("Invalid weather location") from None
            if not (math.isfinite(lat) and math.isfinite(lon) and -90<=lat<=90 and -180<=lon<=180 and self.label and len(self.label)<=100):
                raise ValueError("Invalid weather location")
            self.coords=(lat,lon)

    def intent(self,text):
        q=" ".join(text.strip().rstrip("?!.,").split())
        # Only weather-specific questions, never arbitrary messages containing weather.
        if not re.match(r"^(?:(?:מה|איך) (?:יהיה )?מזג (?:ה)?אוויר|מה התחזית|(?:האם )?יהיה גשם|(?:כדאי|צריך) לקחת מטרייה)(?: |$)",q):
            return None
        # No arbitrary city inference: only the configured location, today/tomorrow.
        base=r"(?:(?:מה|איך) (?:יהיה )?מזג (?:ה)?אוויר|מה התחזית|(?:האם )?יהיה גשם|(?:כדאי|צריך) לקחת מטרייה)"
        location=r"(?: ב"+re.escape(self.label)+r")" if self.label else r"(?!)"
        m=re.fullmatch(base+r"(?: (היום|מחר|עכשיו))?(?:"+location+r")?",q)
        if not m and self.label:
            m=re.fullmatch(base+location+r"(?: (היום|מחר|עכשיו))?",q)
        if not m:return "כרגע אני יכול לבדוק תחזית להיום ולמחר רק במיקום שהוגדר."
        return self.answer(tomorrow=m[1]=="מחר")

    def answer(self,tomorrow=False):
        if self.coords is None: return "עוד לא הוגדר מיקום לתחזית מזג האוויר."
        try:
            with httpx.Client(timeout=8,follow_redirects=False,trust_env=False) as default:
                response=(self.client or default).get("https://api.open-meteo.com/v1/forecast",params={"latitude":self.coords[0],"longitude":self.coords[1],"current":"temperature_2m","daily":"precipitation_probability_max,temperature_2m_max,temperature_2m_min","forecast_days":2 if tomorrow else 1,"timezone":"auto"})
                response.raise_for_status()
                data=response.json()
                i=1 if tomorrow else 0
                temp=None if tomorrow else float(data["current"]["temperature_2m"])
                high=float(data["daily"]["temperature_2m_max"][i])
                low=float(data["daily"]["temperature_2m_min"][i])
                rain=int(data["daily"]["precipitation_probability_max"][i])
                if not all(math.isfinite(x) for x in (high,low) if x is not None) or (temp is not None and not math.isfinite(temp)) or low>high or not 0<=rain<=100: raise ValueError()
                prefix=f"מחר ב{self.label}" if tomorrow else f"ב{self.label} עכשיו סביב {temp:g} מעלות. היום"
                return f"{prefix} צפויות {low:g} עד {high:g} מעלות, וסיכוי מרבי למשקעים {rain} אחוז. מקור: Open-Meteo."
        except (httpx.HTTPError,ValueError,TypeError,KeyError,IndexError):
            return "לא הצלחתי לקבל תחזית עדכנית כרגע."
