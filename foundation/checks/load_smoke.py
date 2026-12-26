"""Bounded local-only concurrent load and restart test; never contacts a provider."""
import json
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median

from foundation.core import Provider, Router, Usage, Unavailable


def run(requests=160, workers=12):
    with tempfile.TemporaryDirectory() as directory:
        path=Path(directory)/"load.sqlite"
        usage=Usage(path)
        calls=[Provider("primary-mock",30,lambda _: "mock"),Provider("backup-mock",30,lambda _: "mock")]
        router=Router(calls,usage)
        def turn(i):
            begin=time.monotonic()
            try:status=router.ask("synthetic "+str(i)).provider
            except Unavailable:status="blocked"
            return status,round((time.monotonic()-begin)*1000,2)
        start=time.monotonic()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results=list(pool.map(turn,range(requests)))
        counts=Counter(k for k,_ in results)
        assert counts["primary-mock"]==30 and counts["backup-mock"]==30
        assert counts["blocked"]==requests-60
        usage_after=Usage(path)
        assert sum(r["count"] for r in usage_after.today())==60
        try:Router(calls,usage_after).ask("restart probe")
        except Unavailable:pass
        else:raise AssertionError("Restart allowed an extra request")
        lat=sorted(ms for _,ms in results)
        return {"simulation_only":True,"requests":requests,"parallel_workers":workers,"outcomes":dict(counts),
                "wall_ms":round((time.monotonic()-start)*1000,1),"median_ms":median(lat),
                "p95_ms":lat[min(len(lat)-1,int(.95*len(lat)))],"caps_preserved_after_restart":True}

if __name__=="__main__":
    print(json.dumps(run(),ensure_ascii=False))
