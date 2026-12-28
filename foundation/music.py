"""Owner-authorized Music Assistant playback; Spotify is the preferred source."""
import re
from threading import Lock, Timer
from .home import HomeError
from .personal import relative_minutes


class Music:
    TYPES={"שיר":"track","שירים":"artist","מוזיקה":"artist","פלייליסט":"playlist","אלבום":"album","רדיו":"radio"}
    CONTROLS={
        "תפסיק את המוזיקה":"media_stop","תעצור את המוזיקה":"media_stop","עצור מוזיקה":"media_stop","תפסיק מוזיקה":"media_stop",
        "תשהה את המוזיקה":"media_pause","השהה מוזיקה":"media_pause","תמשיך את המוזיקה":"media_play","המשך מוזיקה":"media_play",
        "תעביר לשיר הבא":"media_next_track","שיר הבא":"media_next_track","השיר הבא":"media_next_track",
        "תחזור לשיר הקודם":"media_previous_track","שיר קודם":"media_previous_track",
        "תגביר את הווליום":"volume_up","תגביר ווליום":"volume_up","תנמיך את הווליום":"volume_down","תנמיך ווליום":"volume_down",
    }

    def __init__(self,home=None,player="",entry_id="",timer_factory=Timer,username="",playlist=""):
        self.home=home;self.player=player;self.entry_id=entry_id;self.username=username;self.playlist=playlist
        self.peers=[]
        self.timer_factory=timer_factory;self.lock=Lock();self.timer=None;self.lease=None
        if player and (not re.fullmatch(r"media_player\.[a-z0-9_]+",player) or not home or home.simulated):
            raise ValueError("Music requires a configured live player")
        if entry_id and (not player or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}",entry_id)):
            raise ValueError("Invalid Music Assistant entry")

        if username and (not entry_id or not re.fullmatch(r"[\w .@-]{1,80}",username)):
            raise ValueError("Invalid Music Assistant user")
        if playlist and (not username or not re.fullmatch(r"spotify://playlist/[A-Za-z0-9]{1,80}",playlist)):
            raise ValueError("Invalid personal playlist")

    def _user(self):
        return {"username":self.username} if self.username else {}

    def _service(self,action,**data):
        return self.home.request("POST","/api/services/media_player/"+action,json={"entity_id":self.player,**data})

    def _cancel_locked(self):
        if self.timer:self.timer.cancel()
        self.timer=None;self.lease=None

    def close(self):
        with self.lock:self._cancel_locked()

    def _sleep(self,minutes):
        with self.lock:
            self._cancel_locked()
            lease=object();self.lease=lease
            def stop():
                # No retry after an uncertain HA response, and do not call an obsolete timer.
                with self.lock:
                    if self.lease is not lease:return
                    self.timer=None;self.lease=None
                    try:self._service("media_stop")
                    except HomeError:pass
            self.timer=self.timer_factory(minutes*60,stop)
            self.timer.daemon=True
            self.timer.start()

    def _spotify_uri(self,title,kind):
        """Resolve only approved Spotify provider URIs; never trust arbitrary result URLs."""
        response=self.home.request("POST","/api/services/music_assistant/search?return_response",
            json={"config_entry_id":self.entry_id,"name":title,"media_type":kind,"limit":8,**self._user()})
        if not isinstance(response,dict):return None
        payload=response.get("service_response")
        if not isinstance(payload,dict):return None
        results=payload.get({"artist":"artists","track":"tracks","playlist":"playlists","album":"albums","radio":"radio"}[kind],[])
        if not isinstance(results,list):return None
        for item in results[:8]:
            if not isinstance(item,dict):continue
            uri=item.get("uri")
            if isinstance(uri,str) and re.fullmatch(r"spotify://"+kind+r"/[A-Za-z0-9]{1,80}",uri):
                return uri
        return None

    def intent(self,text,allowed):
        q=" ".join(text.strip().rstrip("?!.,").split())
        q=re.sub(r" (?:ב|מ)ספוטיפיי$","",q)
        control=self.CONTROLS.get(q)
        cancel=q in ("בטל טיימר מוזיקה","תבטל את טיימר המוזיקה","תבטל את טיימר השינה")
        sleep=re.fullmatch(r"(?:תפסיק|תעצור|כבה|תכבה) (?:את )?המוזיקה בעוד (?:(\d{1,4}|חצי|רבע|[א-ת]+) )?(דקה|דקות|שעה|שעות)",q)
        volume=re.fullmatch(r"(?:תכוון|כוון|תגדיר|שים|תשים) (?:את )?(?:הווליום|ווליום|עוצמת הקול) ל[- ]?(\d{1,3})(?: ?(?:אחוז|אחוזים|%))?",q)
        m=re.fullmatch(r"(?:נגן|תנגן|השמע|תשמיע|שים|תשים|תפעיל|הפעל|תדליק) (?:לי )?(?:את )?(?:ה)?(שיר|שירים|מוזיקה|פלייליסט|אלבום|רדיו)(?: (.+))?",q)
        if not any((control,cancel,sleep,volume,m)):return None
        if not allowed or not self.player:return "נגן המוזיקה עדיין לא מחובר לפרופיל הזה."
        try:
            if cancel:
                for peer in self.peers:peer.close()
                self.close();return "ביטלתי את טיימר עצירת המוזיקה."
            if sleep:
                minutes=relative_minutes(sleep[1] or "1",sleep[2])
                if minutes is None or not 1<=minutes<=1440:return "בחר זמן בין דקה ל-24 שעות."
                for peer in self.peers:peer.close()
                self._sleep(minutes)
                return f"קבעתי עצירת מוזיקה בעוד {minutes} דקות, כל עוד אטלס פועל."
            if volume:
                level=int(volume[1])
                if not 0<=level<=100:return "בחר עוצמת קול בין 0 ל-100 אחוז."
                self._service("volume_set",volume_level=level/100)
                return f"שלחתי בקשה לעוצמת קול של {level} אחוז."
            if control:
                if control=="media_stop":
                    for peer in self.peers:peer.close()
                    self.close()
                self._service(control)
                return "שלחתי את הפקודה לנגן המוזיקה."
            title=m[2]
            if title=="שלי" or (not title and self.playlist):
                if not self.playlist:return "עדיין לא הוגדר פלייליסט אישי לפרופיל הזה."
                for peer in self.peers:peer.close()
                self.close()
                self.home.request("POST","/api/services/music_assistant/play_media",json={"entity_id":self.player,"media_id":self.playlist,"media_type":"playlist","enqueue":"play",**self._user()})
                return "שלחתי בקשה לנגן את הפלייליסט האישי שלך."
            if not title or title=="שלנו":return "איזה שיר, אמן או פלייליסט תרצה לשמוע? ציין שם."
            kind=self.TYPES.get(m[1],"track")
            if kind=="artist":title=re.sub(r"^של ","",title)
            # Names only from users. An approved Spotify URI may come from MA search.
            if not title.strip() or len(title)>180 or any(c in title for c in ":/\\") or any(ord(c)<32 for c in title):
                return "ציין שם שיר או אלבום, לא קישור."
            media_id=title
            if self.entry_id:
                media_id=self._spotify_uri(title,kind)
                if not media_id:return "לא מצאתי תוצאה מתאימה בספוטיפיי. נסה שם מדויק יותר."
            for peer in self.peers:peer.close()
            self.close()
            self.home.request("POST","/api/services/music_assistant/play_media",json={"entity_id":self.player,"media_id":media_id,"media_type":kind,"enqueue":"play",**self._user()})
            return "שלחתי לנגן בקשה להשמיע את "+title+"."
        except HomeError:return "לא הצלחתי לשלוח את הפקודה. בדוק שהנגן וספוטיפיי מחוברים."
