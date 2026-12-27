"""Experimental Pi microphone/speaker client. Run explicitly on a trusted device.
Requires a local multilingual whisper.cpp model, sounddevice/PortAudio and an
echo-cancelled input. No microphone data is sent to Atlas, only accepted text.
"""
import base64
import json
import os
import queue
import secrets
import threading
from urllib.parse import urlsplit
import httpx
from .local_voice import FRAME_BYTES, RATE, LocalRecognizer, LocalVoiceGate
from .local_tts import OfflineSpeech


class SatelliteClient:
    def __init__(self,url,token,client=None):
        u=urlsplit(url)
        if not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ("","/") or (u.scheme!="https" and not (u.scheme=="http" and u.hostname in ("localhost","127.0.0.1","::1"))):
            raise ValueError("Use a trusted HTTPS Atlas URL or loopback HTTP")
        if len(token)<32:raise ValueError("Restricted Atlas profile token required")
        self.url=url.rstrip("/")
        self.token=token
        self.client=client
        self.new_session()

    def require_shared(self):
        with httpx.Client(timeout=8,trust_env=False,follow_redirects=False) as default:
            response=(self.client or default).get(self.url+"/v1/status",headers={"Authorization":"Bearer "+self.token})
            response.raise_for_status()
            status=response.json()
            if status.get("shared_profile") is not True or status.get("admin") is not False:
                raise ValueError("Use the dedicated shared satellite profile")
    def new_session(self):
        self.session=secrets.token_hex(16)

    def turn(self,text,play,cancelled):
        headers={"Authorization":"Bearer "+self.token,"X-Atlas-Session":self.session}
        result=None
        heard=False
        with httpx.Client(timeout=httpx.Timeout(30,connect=5),trust_env=False,follow_redirects=False) as default:
            client=self.client or default
            with client.stream("POST",self.url+"/v1/chat/stream",headers=headers,json={"text":text,"use_memory":False,"voice_response":True}) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    if cancelled.is_set():return None
                    if len(line)>2_000_000:raise ValueError("Oversized voice event")
                    if not line:continue
                    e=json.loads(line)
                    if e["type"]=="audio":
                        chunk=base64.b64decode(e["pcm"],validate=True)
                        if not chunk or len(chunk)%2 or len(chunk)>1048576:raise ValueError("Invalid PCM")
                        if result is not None:raise ValueError("Late audio")
                        play(chunk,cancelled);heard=True
                    elif e["type"]=="final":
                        if result is not None:raise ValueError("Duplicate final event")
                        result=e["answer"]
                    elif e["type"]=="error":
                        raise RuntimeError("Voice response unavailable")
            if not cancelled.is_set() and result is None:raise RuntimeError("Incomplete voice stream")
        return (result,heard) if not cancelled.is_set() else None


def main():
    # Installed only on a microphone-equipped Pi, not required by the core API.
    import sounddevice as sd
    recognizer=LocalRecognizer(os.environ["ATLAS_WHISPER_CLI"],os.environ["ATLAS_WHISPER_MODEL"])
    gate=LocalVoiceGate(recognizer)
    tts=OfflineSpeech(os.environ["ATLAS_ESPEAK_CLI"]) if os.environ.get("ATLAS_ESPEAK_CLI") else None
    api=SatelliteClient(os.environ["ATLAS_SATELLITE_URL"],os.environ["ATLAS_SATELLITE_TOKEN"])
    api.require_shared()
    frames=queue.Queue(maxsize=100)
    done=queue.Queue()
    active=None
    playback_lock=threading.Lock()
    slots=threading.BoundedSemaphore(3)
    def input_frame(indata,frame_count,time_info,status):
        if len(indata)!=FRAME_BYTES:return
        try:frames.put_nowait(bytes(indata))
        except queue.Full:
            try:frames.get_nowait()
            except queue.Empty:pass
            try:frames.put_nowait(bytes(indata))
            except queue.Full:pass
    def worker(request_api,text,cancel):
        try:
            def play(pcm,stop):
                # Small writes limit already-queued audio on interruption.
                for i in range(0,len(pcm),960):
                    with playback_lock:
                        if stop.is_set():return
                        output.write(pcm[i:i+960])
            if text is None:
                if tts and not cancel.is_set():play(tts("כן?"),cancel)
                return
            result=request_api.turn(text,play,cancel)
            if result and not result[1] and not cancel.is_set():
                if tts:play(tts(result[0]["text"][:1500]),cancel)
                else:print("Response received; configure optional offline fallback voice.",flush=True)
        except Exception:
            if not cancel.is_set():print("Voice turn unavailable.",flush=True)
        finally:done.put(cancel);slots.release()
    print("Atlas local wake standby; Ctrl+C closes microphone.",flush=True)
    try:
        with sd.RawOutputStream(samplerate=24000,channels=1,dtype="int16",blocksize=480,device=os.environ.get("ATLAS_AUDIO_OUTPUT") or None) as output, sd.RawInputStream(samplerate=RATE,channels=1,dtype="int16",blocksize=FRAME_BYTES//2,device=os.environ.get("ATLAS_AUDIO_INPUT") or None,callback=input_frame):
            while True:
                try:
                    while True:
                        finished=done.get_nowait()
                        if finished is active:
                            active=None;gate.session.playback(False)
                except queue.Empty:pass
                try:frame=frames.get(timeout=.1)
                except queue.Empty:continue
                try:event,text=gate.feed(frame)
                except (RuntimeError,ValueError):
                    print("Local speech recognition failed.",flush=True);continue
                if event=="speech_started":
                    if active:active.set()
                    continue
                if event=="end":
                    if active:active.set()
                    active=None;gate.session.reset();api.new_session();continue
                if event=="wake":
                    if active:active.set()
                    api.new_session()
                    print("Wake accepted.",flush=True)
                if (event in ("wake","turn","interrupt") and text) or (event=="wake" and tts):
                    if active:active.set()
                    # Snapshot session per request; never let an old thread reuse a new session.
                    request_api=SatelliteClient(api.url,api.token)
                    request_api.session=api.session
                    if not slots.acquire(blocking=False):
                        active=None;gate.session.playback(False)
                        print("Voice service busy; please try again.",flush=True);continue
                    active=threading.Event()
                    gate.session.playback(True)
                    # Worker receives its own client/session and cancellation flag.
                    threading.Thread(target=worker,args=(request_api,text or None,active),daemon=True).start()
    except KeyboardInterrupt:
        pass
    finally:
        gate.mute()
        if active:active.set()


if __name__=="__main__":
    main()
