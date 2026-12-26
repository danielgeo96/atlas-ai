"""Local wake/session policy. Feed only transcripts from an on-device recognizer.
This is not a recognition model or speaker-authentication mechanism.
"""
import re
import os
import time
from dataclasses import dataclass


def normalize(text):
    return " ".join(re.sub(r"[^\w\s]"," ",text.casefold()).split())


@dataclass(frozen=True)
class WakeConfig:
    name: str = "אטלס"
    greetings: tuple = ("היי","הי","שלום")
    idle_seconds: float = 25

    def __post_init__(self):
        if not normalize(self.name) or len(self.name)>64 or not 1<=self.idle_seconds<=300:
            raise ValueError("Invalid wake configuration")

    @classmethod
    def from_env(cls, env=None):
        env=os.environ if env is None else env
        return cls(name=env.get("ATLAS_ASSISTANT_NAME","אטלס"),idle_seconds=float(env.get("ATLAS_VOICE_IDLE_SECONDS","25")))

    @property
    def phrases(self):
        return tuple(sorted({normalize(self.name),*(normalize(g+" "+self.name) for g in self.greetings)},key=len,reverse=True))


class WakeSession:
    def __init__(self,config=None,clock=time.monotonic):
        self.config=config or WakeConfig.from_env()
        self.clock=clock
        self.until=0
        self.speaking=False

    @property
    def active(self):
        return self.speaking or self.clock()<self.until

    def reset(self):
        self.until=0
        self.speaking=False

    def playback(self,started):
        self.speaking=bool(started)
        self.until=self.clock()+self.config.idle_seconds

    def local_transcript(self,text):
        """Return (event, text); never send an ignored transcript to the cloud."""
        q=normalize(text)
        if not q:return "ignore",""
        if self.active:
            if q in ("סיים שיחה","להתראות","סיום שיחה"):
                self.reset();return "end",""
            interrupt=self.speaking
            self.speaking=False
            self.until=self.clock()+self.config.idle_seconds
            if q in ("עצור","תעצור","רגע","שקט"):
                return "interrupt",""
            return "interrupt" if interrupt else "turn",text.strip()
        for phrase in self.config.phrases:
            if q==phrase or q.startswith(phrase+" "):
                self.until=self.clock()+self.config.idle_seconds
                # Match normalized words, but pass the original remainder so
                # times (08:30), decimals, names and punctuation survive.
                words=list(re.finditer(r"\w+",text))
                end=words[len(phrase.split())-1].end()
                return "wake",text[end:].lstrip(" \t\r\n,.:;!?־-")
        return "ignore",""
