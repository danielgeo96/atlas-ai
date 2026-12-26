import base64
import io
import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
from foundation.core import Provider, Router, Usage, Unavailable
from foundation.gemini_live import live_complete
from foundation.providers import configured_providers
from foundation.wake import WakeConfig, WakeSession

class Recovery(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now=1000
        self.path=Path(self.tmp.name)/"db"
        self.usage=Usage(self.path,lambda:self.now)

    def test_quota_fallback_failback_and_restart(self):
        calls=[]
        def primary(text):
            calls.append(text)
            if len(calls)==1:raise Unavailable(kind="quota",retry_after=90)
            return "primary"
        providers=[Provider("gemini",None,primary),Provider("groq",10,lambda t:"backup")]
        r=Router(providers,self.usage)
        self.assertEqual(r.ask("test").provider,"groq")
        self.now+=89
        self.assertEqual(Router(providers,Usage(self.path,lambda:self.now)).ask("test").provider,"groq")
        self.assertEqual(len(calls),1)
        self.now+=1
        self.assertEqual(r.ask("test").provider,"gemini")
        self.assertEqual(r.ask("again").provider,"gemini")
        self.assertEqual(self.usage.provider_status(providers)[0]["availability"],"ready")

    def test_same_probe_only_once(self):
        p=Provider("a",None,lambda t:"a")
        ticket=self.usage.reserve(p)
        self.usage.finish(ticket,"failed",1,error=Unavailable(kind="quota"))
        self.now+=60
        self.assertIsNotNone(self.usage.reserve(p))
        self.assertIsNone(self.usage.reserve(p))

    def test_cap_utc_reset(self):
        p=Provider("a",1,lambda t:"a")
        self.assertIsNotNone(self.usage.reserve(p))
        self.assertIsNone(self.usage.reserve(p))
        self.now+=86400
        self.assertIsNotNone(self.usage.reserve(p))

    def test_default_live_order(self):
        providers=configured_providers({"ATLAS_LIVE_PROVIDERS":"gemini,groq","GEMINI_API_KEY":"fake","GEMINI_FREE_ONLY_CONFIRMED":"yes","GROQ_API_KEY":"fake","GROQ_FREE_ONLY_CONFIRMED":"yes"})
        self.assertEqual([p.name for p in providers],["gemini","groq"])
        self.assertIsNone(providers[0].daily_limit)

    def test_live_wire(self):
        class Socket:
            def __init__(self):
                self.sent=[]
                self.messages=iter([{"setupComplete":{}},{"serverContent":{"outputTranscription":{"text":"שלום"},"modelTurn":{"parts":[{"inlineData":{"mimeType":"audio/pcm;rate=24000","data":base64.b64encode(b"\x00\x00"*100).decode()}}]}}},{"serverContent":{"turnComplete":True},"usageMetadata":{"promptTokenCount":9,"responseTokenCount":3}}])
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def send(self,s):self.sent.append(json.loads(s))
            def recv(self,timeout):return json.dumps(next(self.messages))
        ws=Socket()
        answer=live_complete("hi","gemini-4-live","secret","system",connector=lambda *a,**kw:ws)
        self.assertEqual(answer.text,"שלום")
        self.assertEqual(ws.sent[0]["setup"]["model"],"models/gemini-4-live")
        self.assertEqual(ws.sent[1],{"realtimeInput":{"text":"hi"}})
        with wave.open(io.BytesIO(answer.audio_wav)) as w:
            self.assertEqual((w.getframerate(),w.getnframes()),(24000,100))

    def test_wake_session(self):
        s=WakeSession(clock=lambda:self.now,config=WakeConfig(idle_seconds=20))
        self.assertEqual(s.local_transcript("מה נשמע"),("ignore",""))
        self.assertEqual(s.local_transcript("היי אטלס תדליק אור"),("wake","תדליק אור"))
        s.playback(True)
        self.assertEqual(s.local_transcript("רגע"),("interrupt",""))
        self.assertEqual(s.local_transcript("מה השעה"),("turn","מה השעה"))
        self.now+=21
        self.assertEqual(s.local_transcript("מה השעה"),("ignore",""))
        t=WakeSession(WakeConfig(name="נובה"),clock=lambda:self.now)
        self.assertEqual(t.local_transcript("שלום אטלס"),("ignore",""))
        self.assertEqual(t.local_transcript("שלום נובה"),("wake",""))
