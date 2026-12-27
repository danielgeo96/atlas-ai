"""Play only via the owner's configured Music Assistant player/library."""
import re
from .home import HomeError

class Music:
    def __init__(self,home=None,player=""):
        self.home=home;self.player=player
        if player and (not re.fullmatch(r"media_player\.[a-z0-9_]+",player) or not home or home.simulated):
            raise ValueError("Music requires a configured live player")

    def intent(self,text,allowed):
        q=" ".join(text.strip().rstrip("?!.,").split())
        stop=q in ("תפסיק את המוזיקה","תעצור את המוזיקה","עצור מוזיקה","תפסיק מוזיקה")
        m=re.fullmatch(r"(?:נגן|תנגן|שים|תשים|תפעיל|הפעל|תדליק) (?:לי )?(?:את )?(?:השיר|שיר|מוזיקה|פלייליסט|אלבום|רדיו)(?: (.+))?",q)
        if not stop and not m:return None
        if not allowed or not self.player:return "נגן המוזיקה עדיין לא מחובר לפרופיל הזה."
        if not stop and not m[1]:return "איזה שיר, אלבום או פלייליסט תרצה לשמוע?"
        try:
            if stop:
                self.home.request("POST","/api/services/media_player/media_stop",json={"entity_id":self.player})
                return "שלחתי בקשה לעצור את המוזיקה."
            title=m[1]
            # Names only; never forward a URL, provider URI, or arbitrary service command.
            if len(title)>180 or any(c in title for c in ":/\\") or any(ord(c)<32 for c in title):
                return "ציין שם שיר או אלבום, לא קישור."
            kind="playlist" if " פלייליסט " in q else "album" if " אלבום " in q else "radio" if " רדיו " in q else "track"
            self.home.request("POST","/api/services/music_assistant/play_media",json={"entity_id":self.player,"media_id":title,"media_type":kind,"enqueue":"play"})
            return "שלחתי לנגן בקשה להשמיע את "+title+"."
        except HomeError:return "לא הצלחתי להפעיל מוזיקה. בדוק שהנגן והספרייה מחוברים."
