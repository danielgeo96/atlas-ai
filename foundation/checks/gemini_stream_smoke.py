"""One authorized free-only synthetic streamed turn. Logs metrics only."""
import os
import tempfile
import time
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
        r=Router(configured_providers(env),usage)
        began=time.monotonic();chunks=[]
        def emit(pcm):chunks.append((time.monotonic(),len(pcm)))
        try:r.ask("ענה בעברית בשני משפטים קצרים על השמש.",emit_audio=emit)
        except Unavailable:
            print("Gemini streaming unavailable:",usage.provider_status(r.providers)[0]["availability"])
            raise SystemExit(1) from None
        assert chunks and sum(n for _,n in chunks)>0
        assert usage.today()[0]["count"]==1
        print("PASS: streamed native PCM; first_chunk_ms=",round((chunks[0][0]-began)*1000),"total_ms=",round((time.monotonic()-began)*1000),"chunks=",len(chunks))
if __name__=="__main__":main()
