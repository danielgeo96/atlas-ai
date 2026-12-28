"""Public scheduled briefing; never reads an email, calendar, task or private profile."""
import io
import wave
from datetime import datetime
from .local_tts import OfflineSpeech
from .home import HomeError
from .speaker import SpeakerError, MAX_BYTES

def configured_briefing_speech(env):
    if env.get("ATLAS_PUBLIC_BRIEFING_CONFIRMED")!="yes":return None
    return OfflineSpeech("/usr/bin/espeak-ng")

def pcm_wav(pcm):
    # Limit to ~40 seconds, within the speaker's existing bounded audio lease.
    pcm=pcm[:(MAX_BYTES-44)//2*2]
    if not pcm or len(pcm)%2:raise ValueError("Invalid PCM")
    out=io.BytesIO()
    with wave.open(out,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(pcm)
    return out.getvalue()

class BriefingSpeaker:
    def __init__(self,home,speaker,weather,speech=None):
        self.home=home;self.speaker=speaker;self.weather=weather;self.speech=speech
        self.enabled=bool(speech and speaker.enabled and not home.simulated)
    def intent(self,text,profile):
        q=" ".join(text.strip().rstrip("?!.,").split())
        if q not in ("הפעל תדריך קולי בבית","בטל תדריך קולי בבית"):return None
        if not profile.admin:return "רק מנהל הבית יכול לקבוע תדריך ברמקול המשותף."
        if q.startswith("בטל"):
            profile.state.set_setting("public_briefing","no");return "ביטלתי השמעה אוטומטית של תדריך ציבורי."
        if not self.enabled:return "תדריך קולי דורש רמקול מחובר ואישור השמעה ציבורית בהתקנה."
        profile.state.set_setting("public_briefing","yes")
        return "הפעלתי תדריך ציבורי בשעת תזכורת הבוקר שלך. הוא כולל ברכה ותחזית בלבד; יומן, משימות ומיילים נשארים פרטיים."
    def play(self):
        if not self.enabled:return "disabled"
        try:
            raw=self.home.request("GET","/api/states/"+self.speaker.entity)
            if raw.get("state") not in ("idle","off","standby"):return "busy_or_unavailable"
            forecast=self.weather.intent("מה מזג האוויר היום")
            text="בוקר טוב! שיהיה יום נעים. "+(forecast[:350] if isinstance(forecast,str) else "אין תחזית זמינה כרגע.")+" לתדריך האישי פתח את אטלס."
            pcm=self.speech(text)
            # Do not interrupt a new media session that began during synthesis.
            raw=self.home.request("GET","/api/states/"+self.speaker.entity)
            if raw.get("state") not in ("idle","off","standby"):return "busy_or_unavailable"
            self.speaker.play(pcm_wav(pcm))
            return "submitted"
        except (HomeError,SpeakerError,ValueError,RuntimeError,AttributeError):return "unverified"
