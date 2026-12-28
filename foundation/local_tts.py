"""Optional no-network Hebrew fallback voice (eSpeak NG, not neural quality)."""
import io
import os
from pathlib import Path
import struct
import subprocess
import wave


class OfflineSpeech:
    def __init__(self, executable, runner=subprocess.run):
        self.executable=Path(executable).resolve()
        if not self.executable.is_file() or not os.access(self.executable,os.X_OK):
            raise ValueError("Local eSpeak NG executable required")
        self.runner=runner

    def __call__(self,text):
        if not isinstance(text,str) or not 1<=len(text)<=1500:raise ValueError("Speech text too long")
        try:
            result=self.runner([str(self.executable),"-v","he","--stdout","--stdin"],input=text.encode("utf-8"),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True,timeout=15)
            if len(result.stdout)>6_000_000:raise ValueError("Speech audio too large")
            with wave.open(io.BytesIO(result.stdout),"rb") as w:
                rate=w.getframerate()
                if w.getnchannels()!=1 or w.getsampwidth()!=2 or not 8000<=rate<=48000:raise ValueError("Unexpected speech format")
                pcm=w.readframes(rate*60)
            samples=struct.unpack("<"+"h"*(len(pcm)//2),pcm)
            if not samples:raise ValueError("No speech produced")
            count=min(int(len(samples)*24000/rate),24000*60)
            out=bytearray(count*2)
            for i in range(count):
                pos=i*rate/24000;lo=int(pos);hi=min(lo+1,len(samples)-1)
                value=round(samples[lo]+(samples[hi]-samples[lo])*(pos-lo))
                struct.pack_into("<h",out,i*2,value)
            return bytes(out)
        except (OSError,subprocess.SubprocessError,wave.Error,EOFError,struct.error):
            raise RuntimeError("Offline speech failed") from None
