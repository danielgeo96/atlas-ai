"""Opt-in STT/TTS adapters. Audio is held in memory only."""
import os
import re
from xml.sax.saxutils import escape
import httpx
from .core import Unavailable, Provider
from datetime import datetime, timezone


class Voice:
    def __init__(self,state,usage,env=None,client=None,gateway_token=""):
        self.state,self.usage=state,usage
        self.env=os.environ if env is None else env
        self.client=client
        self.stt_enabled=self.env.get("GROQ_FREE_ONLY_CONFIRMED")=="yes" and bool(self.env.get("GROQ_API_KEY"))
        self.gateway_token=gateway_token
        self.gateway_pcm=bool(gateway_token and not self.stt_enabled)
        self.stt_enabled=self.stt_enabled or self.gateway_pcm
        self.tts_enabled=self.env.get("AZURE_F0_CONFIRMED")=="yes" and bool(self.env.get("AZURE_SPEECH_KEY"))
        self.region=self.env.get("AZURE_SPEECH_REGION","")
        if self.tts_enabled and not re.fullmatch(r"[a-z0-9]+",self.region): raise ValueError("Invalid Azure region")
        self.voice=self.env.get("AZURE_VOICE","he-IL-AvriNeural")
        if self.voice not in ("he-IL-AvriNeural","he-IL-HilaNeural"): raise ValueError("Unknown voice")

    def post(self,url,**kwargs):
        try:
            with httpx.Client(timeout=20,follow_redirects=False,trust_env=False) as default:
                r=(self.client or default).post(url,**kwargs)
                r.raise_for_status()
                return r
        except httpx.HTTPError: raise Unavailable("Speech provider unavailable") from None

    def transcribe(self,raw,fmt,multilingual=False):
        formats={"audio/webm":("clip.webm","audio/webm"),"audio/mp4":("clip.m4a","audio/mp4"),"audio/wav":("clip.wav","audio/wav"),"audio/ogg":("clip.ogg","audio/ogg")}
        fmt=fmt.split(";")[0].lower()
        if not self.stt_enabled: raise Unavailable("Speech recognition not configured")
        if fmt not in formats or not 1<=len(raw)<=2_000_000: raise ValueError("Unsupported audio")
        if self.gateway_pcm:
            if fmt!="audio/wav" or not 16044<=len(raw)<=384044:raise ValueError("Gateway needs 0.5–12 seconds PCM WAV")
            r=self.post("https://atlas-token-serivce.daniel96geo.workers.dev/v1/transcribe",headers={"Authorization":"Bearer "+self.gateway_token,"Content-Type":"audio/wav",**({"X-Atlas-Language":"auto"} if multilingual else {})},content=raw)
            try:
                data=r.json()
                if data.get("provider")!="groq-stt" or not isinstance(data.get("text"),str) or not data["text"].strip() or (multilingual and data.get("language_mode")!="auto"):raise ValueError()
                return data["text"]
            except (ValueError,TypeError,AttributeError):raise Unavailable("No recognized speech") from None
        ticket=self.usage.reserve(Provider("groq-whisper",40,lambda _: ""))
        if ticket is None: raise Unavailable("Local speech request cap reached")
        status="failed"
        import time
        start=time.monotonic()
        try:
            name,mime=formats[fmt]
            r=self.post("https://api.groq.com/openai/v1/audio/transcriptions",headers={"Authorization":"Bearer "+self.env["GROQ_API_KEY"]},data={"model":"whisper-large-v3-turbo","response_format":"json",**({} if multilingual else {"language":"he"})},files={"file":(name,raw,mime)})
            text=r.json().get("text")
            if not isinstance(text,str) or not text.strip(): raise Unavailable("No recognized speech")
            status="success"
            return text
        except (ValueError,TypeError,AttributeError): raise Unavailable("Invalid speech response") from None
        finally: self.usage.finish(ticket,status,round((time.monotonic()-start)*1000))

    def speak(self,text):
        if not self.tts_enabled: raise Unavailable("Speech synthesis not configured")
        if not 1<=len(text)<=1500: raise ValueError("Text too long")
        # Conservatively count UTF-16 code units; keep well below the F0 monthly limit.
        units=len(text.encode("utf-16-le"))//2
        month=datetime.now(timezone.utc).strftime("%Y-%m")
        key="tts_chars_"+month
        with self.state.db() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT value FROM settings WHERE key=?",(key,)).fetchone()
            used=int(row[0]) if row else 0
            if used+units>200000: raise Unavailable("Local monthly speech cap reached")
            c.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(key,str(used+units)))
        ssml=f'<speak version="1.0" xml:lang="he-IL"><voice name="{self.voice}">{escape(text)}</voice></speak>'
        return self.post(f"https://{self.region}.tts.speech.microsoft.com/cognitiveservices/v1",headers={"Ocp-Apim-Subscription-Key":self.env["AZURE_SPEECH_KEY"],"Content-Type":"application/ssml+xml","X-Microsoft-OutputFormat":"audio-24khz-48kbitrate-mono-mp3","User-Agent":"Atlas"},content=ssml.encode()).content
