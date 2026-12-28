"""Read-only host diagnostics, optional local app options validation; no secrets printed."""
import argparse
import json
import os
import platform
import shutil
from pathlib import Path


def report(data_dir,options=None):
    arch=platform.machine().lower()
    ram_mb=None
    try:
        line=next(x for x in Path("/proc/meminfo").read_text().splitlines() if x.startswith("MemAvailable:"))
        ram_mb=int(line.split()[1])//1024
    except (OSError,StopIteration,ValueError,IndexError):pass
    free_mb=shutil.disk_usage(data_dir).free//(1024*1024)
    result={"arch":arch,"supported_arch":arch in ("aarch64","arm64","x86_64","amd64"),
            "available_ram_mb":ram_mb,"free_disk_mb":free_mb,"python":platform.python_version(),
            "data_writable":os.access(data_dir,os.W_OK),"options_validated":False,
            "note":"Read-only snapshot; actual HA resource use and microphone performance require device measurement."}
    if options:
        from foundation.addon_start import options_env
        try:
            raw=json.loads(Path(options).read_text(encoding="utf-8"))
            env=options_env(raw)
            result["options_validated"]=True
            result["simulation_only"]=not bool(env["ATLAS_LIVE_PROVIDERS"])
            result["home_enabled"]=env["ATLAS_HA_ENABLED"]=="yes"
        except (ValueError,TypeError,KeyError,OSError):
            result["options_error"]="Configuration rejected; review it locally. No values printed."
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--data-dir",default=".");p.add_argument("--options",help="Local private options JSON (not printed)")
    a=p.parse_args();print(json.dumps(report(a.data_dir,a.options)))
