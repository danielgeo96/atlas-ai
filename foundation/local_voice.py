"""Offline Hebrew speech gate for the future Pi satellite.

Consumes 16-kHz mono PCM from a local capture backend, with pre-roll. No network
client is imported or used. The recognizer is a locally installed whisper-cli.
"""
from collections import deque
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import wave
from .wake import WakeSession

RATE=16000
FRAME_MS=30
FRAME_BYTES=RATE*FRAME_MS//1000*2

class LocalRecognizer:
    def __init__(self, executable, model, threads=2, timeout=25, runner=subprocess.run):
        self.executable=Path(executable).resolve()
        self.model=Path(model).resolve()
        if not self.executable.is_file() or not os.access(self.executable,os.X_OK) or not self.model.is_file():
            raise ValueError("Local Whisper executable and multilingual model required")
        if self.model.name.endswith(".en.bin"):raise ValueError("Use a multilingual model")
        self.threads=max(1,min(threads,4))
        self.timeout=timeout
        self.runner=runner

    def __call__(self, pcm):
        if not pcm or len(pcm)%2 or len(pcm)>RATE*2*20:raise ValueError("Invalid PCM")
        # Prefer RAM-backed scratch; never retain recordings or transcripts.
        scratch="/dev/shm" if os.path.isdir("/dev/shm") and os.access("/dev/shm",os.W_OK) else None
        with tempfile.TemporaryDirectory(prefix="atlas-local-",dir=scratch) as tmp:
            source=Path(tmp)/"clip.wav"
            output=Path(tmp)/"result"
            with wave.open(str(source),"wb") as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(RATE);w.writeframes(pcm)
            try:
                self.runner([str(self.executable),"-m",str(self.model),"-f",str(source),"-l","he","-t",str(self.threads),"-otxt","-of",str(output),"-nt"],check=True,timeout=self.timeout,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                output=output.with_suffix(".txt")
                if output.stat().st_size>8192:raise ValueError("Invalid local transcript")
                return output.read_text(encoding="utf-8").strip()
            except (OSError,subprocess.SubprocessError,UnicodeError):
                raise RuntimeError("Local speech recognition failed") from None


class VoiceFrames:
    """Bounded local VAD with a 300-ms pre-roll; fixed 30-ms PCM frames."""
    def __init__(self, threshold=.025, start_frames=3, silence_frames=23, max_frames=500):
        self.threshold=threshold
        self.start_frames=start_frames
        self.silence_frames=silence_frames
        self.max_frames=max_frames
        self.reset()

    def reset(self):
        self.pre=deque(maxlen=10)
        self.clip=[]
        self.loud=0
        self.quiet=0
        self.voiced=0

    def feed(self,frame):
        if len(frame)!=FRAME_BYTES:raise ValueError("Expected 30-ms mono PCM")
        samples=struct.unpack("<"+"h"*(len(frame)//2),frame)
        rms=math.sqrt(sum(x*x for x in samples)/len(samples))/32768
        voiced=rms>=self.threshold
        if not self.clip:
            self.pre.append(frame)
            self.loud=self.loud+1 if voiced else 0
            if self.loud>=self.start_frames:
                self.clip=list(self.pre)
                self.voiced=self.loud
                return "start",None
            return "idle",None
        self.clip.append(frame)
        self.voiced+=int(voiced)
        self.quiet=0 if voiced else self.quiet+1
        if self.quiet>=self.silence_frames or len(self.clip)>=self.max_frames:
            result=b"".join(self.clip) if self.voiced>=8 else None
            self.reset()
            return ("end",result) if result else ("discard",None)
        return "recording",None


class LocalVoiceGate:
    """Only returns a cloud-eligible request after local wake/session validation."""
    def __init__(self,recognizer,config=None,clock=None):
        self.recognizer=recognizer
        self.session=WakeSession(config,**({"clock":clock} if clock else {}))
        self.frames=VoiceFrames()
        self.muted=False

    def mute(self,muted=True):
        self.muted=bool(muted)
        self.frames.reset()
        self.session.reset()

    def feed(self,frame):
        if self.muted:return "ignore",""
        event,clip=self.frames.feed(frame)
        if event=="start" and self.session.speaking:
            return "speech_started",""
        if event!="end":return "ignore",""
        # Raw PCM and ignored local transcripts never leave this object.
        return self.session.local_transcript(self.recognizer(clip))
