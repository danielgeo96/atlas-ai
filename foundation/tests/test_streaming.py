import base64
import json
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from foundation.api import build_app
from foundation.core import Completion, Provider, Router, Usage, Unavailable, TurnCancelled
from foundation.local_voice import FRAME_BYTES, LocalVoiceGate, LocalRecognizer
from foundation.wake import WakeConfig

class Streaming(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.usage=Usage(Path(self.tmp.name)/"db")

    def test_partial_audio_then_failure_never_falls_back(self):
        def stream(text,emit,cancel):
            emit(b"\x00\x00")
            raise Unavailable(kind="quota")
        backup=[]
        r=Router([Provider("first",10,lambda t:"a",stream=stream),Provider("backup",10,lambda t:backup.append(t) or "b")],self.usage)
        chunks=[]
        with self.assertRaises(Unavailable):r.ask("hi",emit_audio=chunks.append)
        self.assertEqual(chunks,[b"\x00\x00"]);self.assertFalse(backup)

    def test_cancel_does_not_penalize_or_fallback(self):
        cancelled=[False]
        def stream(text,emit,cancel):
            cancelled[0]=True
            emit(b"\x00\x00")
        r=Router([Provider("a",10,lambda t:"a",stream=stream),Provider("b",10,lambda t:"b")],self.usage)
        with self.assertRaises(TurnCancelled):r.ask("hi",emit_audio=lambda _:None,cancelled=lambda:cancelled[0])
        self.assertEqual(self.usage.today()[0]["status"],"cancelled")
        self.assertEqual(self.usage.provider_status(r.providers)[0]["availability"],"ready")

    def test_stream_api_auth_pcm_and_final(self):
        def stream(text,emit,cancel):
            emit(b"\x00\x01")
            return Completion("שלום","mock")
        r=Router([Provider("mock",10,lambda t:"שלום",stream=stream)],self.usage)
        with TestClient(build_app(r,"x"*40)) as c:
            self.assertEqual(c.post("/v1/chat/stream",json={"text":"שלום"}).status_code,401)
            result=c.post("/v1/chat/stream",json={"text":"שלום"},headers={"Authorization":"Bearer "+"x"*40})
            self.assertEqual(result.status_code,200)
            events=[json.loads(l) for l in result.text.splitlines()]
            self.assertEqual(events,[{"type":"audio","pcm":base64.b64encode(b"\x00\x01").decode()},{"type":"final","answer":{"text":"שלום","provider":"mock","simulated":True}}])

    def test_gate_local_only_and_mute(self):
        texts=iter(["סתם שיחה","שלום אטלס מה נשמע","מה השעה"])
        calls=[]
        g=LocalVoiceGate(lambda pcm:calls.append(pcm) or next(texts),WakeConfig())
        quiet=bytes(FRAME_BYTES);loud=b"\x00\x40"*(FRAME_BYTES//2)
        def turn():
            events=[]
            for f in [quiet]*10+[loud]*12+[quiet]*23:
                e=g.feed(f)
                if e[0]!="ignore":events.append(e)
            return events
        self.assertEqual(turn(),[])
        self.assertEqual(turn(),[("wake","מה נשמע")])
        self.assertEqual(turn(),[("turn","מה השעה")])
        self.assertTrue(all(x.startswith(quiet) for x in calls))
        g.mute()
        self.assertEqual(turn(),[]);self.assertEqual(len(calls),3)

    def test_recognizer_local_cli_and_scratch_cleanup(self):
        d=Path(self.tmp.name);exe=d/"whisper-cli";exe.write_text("");exe.chmod(0o700);model=d/"ggml-tiny.bin";model.write_bytes(b"mock")
        seen=[]
        def run(args,**kw):
            self.assertIn("he",args)
            self.assertTrue(Path(args[args.index("-f")+1]).is_file())
            output=Path(args[args.index("-of")+1]+".txt");output.write_text("שלום אטלס")
            seen.append(output.parent)
        self.assertEqual(LocalRecognizer(exe,model,runner=run)(bytes(FRAME_BYTES)),"שלום אטלס")
        self.assertFalse(seen[0].exists())

    def test_satellite_transmits_only_accepted_text(self):
        import httpx
        from threading import Event
        from foundation.satellite import SatelliteClient
        requests=[]
        def handler(req):
            requests.append(json.loads(req.content))
            return httpx.Response(200,text='{"type":"audio","pcm":"AAE="}\n{"type":"final","answer":{"text":"שלום"}}\n')
        with httpx.Client(transport=httpx.MockTransport(handler)) as c:
            sat=SatelliteClient("http://127.0.0.1:8000","x"*40,c)
            played=[]
            answer,heard=sat.turn("מה נשמע",lambda chunk,stop:played.append(chunk),Event())
            self.assertEqual(requests,[{"text":"מה נשמע","use_memory":False,"voice_response":True}])
            self.assertTrue(heard);self.assertEqual(played,[b"\x00\x01"])
            self.assertEqual(answer,{"text":"שלום"})
            with self.assertRaises(ValueError):SatelliteClient("http://192.168.1.1","x"*40,c)

    def test_offline_speech_stdin_and_resample(self):
        import io
        import wave
        from types import SimpleNamespace
        from foundation.local_tts import OfflineSpeech
        d=Path(self.tmp.name);exe=d/"espeak-ng";exe.write_text("");exe.chmod(0o700)
        data=io.BytesIO()
        with wave.open(data,"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(b"\x00\x01"*160)
        def run(args,**kw):
            self.assertEqual(kw["input"],"שלום".encode())
            self.assertIn("--stdin",args)
            return SimpleNamespace(stdout=data.getvalue())
        self.assertEqual(len(OfflineSpeech(exe,runner=run)("שלום")),480)
