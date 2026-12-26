"""Opt-in current weather using a configured location (no inferred location)."""
import math
import httpx
from .core import Unavailable


class Weather:
    def __init__(self,latitude=None,longitude=None,label="",client=None):
        self.label=label
        self.client=client
        self.coords=None
        if latitude is not None or longitude is not None:
            lat,lon=float(latitude),float(longitude)
            if not (math.isfinite(lat) and math.isfinite(lon) and -90<=lat<=90 and -180<=lon<=180 and label):
                raise ValueError("Invalid weather location")
            self.coords=(lat,lon)

    def answer(self):
        if self.coords is None: return "עוד לא הוגדר מיקום לתחזית מזג האוויר."
        try:
            with httpx.Client(timeout=8,follow_redirects=False,trust_env=False) as default:
                response=(self.client or default).get("https://api.open-meteo.com/v1/forecast",params={"latitude":self.coords[0],"longitude":self.coords[1],"current":"temperature_2m","daily":"precipitation_probability_max,temperature_2m_max,temperature_2m_min","forecast_days":1,"timezone":"auto"})
                response.raise_for_status()
                data=response.json()
                temp=float(data["current"]["temperature_2m"])
                high=float(data["daily"]["temperature_2m_max"][0])
                low=float(data["daily"]["temperature_2m_min"][0])
                rain=int(data["daily"]["precipitation_probability_max"][0])
                if not all(math.isfinite(x) for x in (temp,high,low)) or not 0<=rain<=100: raise ValueError()
                return f"ב{self.label} עכשיו סביב {temp:g} מעלות. היום צפויות {low:g} עד {high:g} מעלות, וסיכוי מרבי למשקעים {rain} אחוז. מקור: Open-Meteo."
        except (httpx.HTTPError,ValueError,TypeError,KeyError,IndexError):
            return "לא הצלחתי לקבל תחזית עדכנית כרגע."
