"""Bounded Gemini Live audio turn; no raw provider errors or credentials in logs."""
import base64
import io
import json
import time
import wave
from urllib.parse import urlencode

from websockets.sync.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException
from .core import Completion, Unavailable, TurnCancelled


def failure(code=None, reason=""):
    reason=str(reason).lower()
    if code in (429, 8) or "resource_exhausted" in reason or "quota" in reason or "rate limit" in reason:
        return Unavailable("Gemini Live quota",kind="quota")
    if code in (401,403,7,16):
        return Unavailable("Gemini Live authorization",kind="auth")
    if code in (400,404,1008,3,5):
        return Unavailable("Gemini Live configuration",kind="configuration")
    return Unavailable("Gemini Live unavailable")


def wav(pcm):
    output=io.BytesIO()
    with wave.open(output,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(pcm)
    return output.getvalue()


def live_complete(text,model,key,system,connector=connect,*,emit_audio=None,cancelled=lambda:False,ephemeral=False):
    start=time.monotonic()
    deadline=start+22
    first_audio_deadline=start+7
    url="wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?"+urlencode({"key":key})
    if ephemeral:
        url="wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1alpha.GenerativeService.BidiGenerateContentConstrained?"+urlencode({"access_token":key})
    audio=bytearray();transcripts=[];usage={}
    def receive(ws):
        while True:
            if cancelled():raise TurnCancelled()
            remaining=(deadline if audio else min(deadline,first_audio_deadline))-time.monotonic()
            if remaining<=0:raise Unavailable("Gemini Live timed out")
            try:
                message=json.loads(ws.recv(timeout=min(remaining,.25) if emit_audio else remaining))
                break
            except TimeoutError:
                if not emit_audio:raise
        if "error" in message:
            e=message["error"]
            raise failure(e.get("code"),e.get("status","")+" "+e.get("message",""))
        return message
    try:
        with connector(url,open_timeout=6,close_timeout=2,max_size=1048576,proxy=None) as ws:
            ws.send(json.dumps({"setup":{"model":"models/"+model,"generationConfig":{"responseModalities":["AUDIO"]},"outputAudioTranscription":{},"systemInstruction":{"parts":[{"text":system}]}}}))
            if "setupComplete" not in receive(ws):raise Unavailable("Gemini Live setup incomplete")
            ws.send(json.dumps({"realtimeInput":{"text":text}}))
            for _ in range(512):
                m=receive(ws)
                if m.get("usageMetadata"):usage=m["usageMetadata"]
                s=m.get("serverContent") or {}
                if s.get("interrupted"):raise Unavailable("Gemini Live interrupted")
                tr=(s.get("outputTranscription") or {}).get("text","")
                if tr:transcripts.append(tr)
                for part in (s.get("modelTurn") or {}).get("parts",[]):
                    data=part.get("inlineData")
                    if not data:continue
                    if data.get("mimeType") not in ("audio/pcm;rate=24000","audio/pcm"):
                        raise Unavailable("Unexpected audio format")
                    chunk=base64.b64decode(data["data"],validate=True)
                    if len(chunk)%2 or len(audio)+len(chunk)>2_000_000:raise Unavailable("Invalid or excessive audio")
                    audio.extend(chunk)
                    if emit_audio and chunk:emit_audio(chunk)
                if s.get("turnComplete"):
                    reply="".join(transcripts).strip()
                    if not reply or not audio or len(audio)%2:raise Unavailable("Incomplete Gemini Live response")
                    def count(k):
                        x=usage.get(k)
                        return x if type(x) is int and x>=0 else None
                    return Completion(reply,model,count("promptTokenCount"),count("responseTokenCount") or count("candidatesTokenCount"),wav(audio))
            raise Unavailable("Gemini Live response incomplete")
    except InvalidStatus as e:
        error=failure(e.response.status_code)
        try:error.retry_after=float(e.response.headers.get("Retry-After",""))
        except (ValueError,TypeError):pass
        raise error from None
    except ConnectionClosed as e:
        raise failure(e.rcvd.code if e.rcvd else None,e.rcvd.reason if e.rcvd else "") from None
    except (TimeoutError,OSError,WebSocketException,ValueError,TypeError,KeyError,AttributeError):
        raise Unavailable("Gemini Live request failed") from None
