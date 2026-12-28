"""One authorized free-only synthetic audio turn, no private text or log content."""
import os
import tempfile
from pathlib import Path
from foundation.core import Router, Usage, Unavailable
from foundation.providers import configured_providers

def main():
    key=os.environ.get("GEMINI_API_KEY")
    if not key or os.environ.get("GEMINI_FREE_ONLY_CONFIRMED")!="yes":
        raise SystemExit("STOP: missing confirmed free-only account")
    env={"ATLAS_LIVE_PROVIDERS":"gemini","GEMINI_FREE_ONLY_CONFIRMED":"yes","GEMINI_API_KEY":key,"GEMINI_MODEL":"gemini-4-live","GEMINI_DAILY_LIMIT":"1"}
    with tempfile.TemporaryDirectory() as tmp:
        usage=Usage(Path(tmp)/"db")
        router=Router(configured_providers(env),usage)
        try:
            a=router.ask("ענה במשפט אחד קצר בעברית: מה שלומך היום?")
        except Unavailable:
            print("Gemini Live unavailable:",usage.provider_status(router.providers)[0]["availability"])
            raise SystemExit(1) from None
        assert a.audio_wav and a.audio_wav[:4]==b"RIFF"
        assert any("א"<=c<="ת" for c in a.text)
        assert usage.today()[0]["count"]==1
        print("PASS: real Hebrew Gemini Live transcript and WAV, one request.",usage.today()[0])
if __name__=="__main__":main()
