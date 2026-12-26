"""Opt-in Home Assistant media player bridge, for an allowlisted HomePod.

No remote audio URL supplied by users, no cloud data store, no automatic playback.
An expiring in-memory WAV is fetched only by the configured trusted HA peer.
"""
from dataclasses import dataclass
from ipaddress import ip_address
from urllib.parse import urlsplit
import io
import re
import secrets
import time
import wave
from threading import Lock, Timer
from .home import HomeError

MAX_BYTES=2_000_000
TTL_SECONDS=90

class SpeakerError(Exception):pass

@dataclass
class Clip:
    token:str
    wav:bytes
    expires:float
    reads:int=0


def checked_wav(raw):
    if not 44<=len(raw)<=MAX_BYTES:raise SpeakerError("Invalid WAV length")
    try:
        with wave.open(io.BytesIO(raw),"rb") as w:
            if w.getnchannels()!=1 or w.getsampwidth()!=2 or w.getframerate()!=24000 or w.getcomptype()!="NONE":
                raise SpeakerError("Only Atlas native mono 24 kHz PCM WAV is supported")
            n=w.getnframes()
            if n<1 or n>1_000_000 or len(w.readframes(n))!=n*2:raise SpeakerError("Invalid WAV frames")
    except (wave.Error,EOFError,ValueError):raise SpeakerError("Invalid WAV") from None
    return bytes(raw)

class HomePod:
    def __init__(self,home=None,entity="",media_base="",fetch_ip="",clock=time.monotonic):
        self.home=home;self.entity=entity;self.clock=clock
        self.clip=None;self.timer=None;self.lock=Lock();self.command_lock=Lock()
        self.enabled=bool(home and entity)
        if not self.enabled:return
        if home.simulated or not re.fullmatch(r"media_player\.[a-z0-9_]+",entity):raise ValueError("Invalid speaker configuration")
        u=urlsplit(media_base)
        if u.scheme not in ("http","https") or not u.hostname or u.username or u.password or u.path not in ("","/") or u.query or u.fragment:
            raise ValueError("Invalid internal audio URL")
        if u.hostname=="localhost":raise ValueError("Internal media host required")
        try:
            host=ip_address(u.hostname)
            if not host.is_private or host.is_loopback or host.is_unspecified or host.is_multicast:raise ValueError("Internal media host required")
        except ValueError:
            # Supervisor internal DNS names are single labels; .local is also local.
            if not re.fullmatch(r"[a-z0-9-]+(?:\.local)?",u.hostname,re.I) or "." not in u.hostname and not re.search(r"[a-z]",u.hostname,re.I):
                raise ValueError("Internal media host required") from None
        # Exact allowlisted internal peer; no public addresses or arbitrary destination URL.
        peer=ip_address(fetch_ip)
        if not peer.is_private or peer.is_loopback or peer.is_unspecified or peer.is_multicast:
            raise ValueError("Internal Home Assistant fetch IP required")
        self.fetch_ip=str(peer);self.media_base=media_base.rstrip("/")

    def allowed_peer(self,peer):
        return self.enabled and peer==self.fetch_ip

    def _erase(self):
        with self.lock:
            self.clip=None
            if self.timer:self.timer.cancel();self.timer=None

    def _expire(self,token):
        with self.lock:
            if self.clip and self.clip.token==token:self.clip=None;self.timer=None

    def play(self,raw):
        if not self.enabled:raise SpeakerError("HomePod unavailable")
        raw=checked_wav(raw)
        token=secrets.token_urlsafe(24)
        with self.command_lock:
            with self.lock:
                if self.timer:self.timer.cancel()
                self.clip=Clip(token,raw,self.clock()+TTL_SECONDS)
                self.timer=Timer(TTL_SECONDS,self._expire,args=(token,));self.timer.daemon=True;self.timer.start()
            try:self.home.request("POST","/api/services/media_player/play_media",json={"entity_id":self.entity,"media_content_id":self.media_base+"/v1/speaker/media/"+token,"media_content_type":"music"})
            except HomeError:
                self._erase()
                raise SpeakerError("Home Assistant rejected playback") from None
        return {"status":"submitted","device":self.entity}

    def fetch(self,token,peer,head=False):
        if not self.allowed_peer(peer) or not re.fullmatch(r"[A-Za-z0-9_-]{20,64}",token):return None
        with self.lock:
            c=self.clip
            if not c:return None
            if c.expires<=self.clock() or c.reads>=3:
                self.clip=None;return None
            if not secrets.compare_digest(token,c.token):return None
            if not head:c.reads+=1
            return c.wav

    def stop(self):
        if not self.enabled:raise SpeakerError("HomePod unavailable")
        with self.command_lock:
            self._erase()
            try:self.home.request("POST","/api/services/media_player/media_stop",json={"entity_id":self.entity})
            except HomeError:raise SpeakerError("Home Assistant rejected stop") from None
        return {"status":"submitted","device":self.entity}

def configured_speaker(home,env):
    if env.get("ATLAS_SPEAKER_CONFIRMED")!="yes":return HomePod()
    if not env.get("ATLAS_SPEAKER_ENTITY"):raise ValueError("Speaker entity required")
    return HomePod(home,env.get("ATLAS_SPEAKER_ENTITY",""),env.get("ATLAS_SPEAKER_MEDIA_BASE",""),env.get("ATLAS_SPEAKER_FETCH_IP",""))
