"""Consistent local SQLite backup. Keep backup private; contains personal data."""
import argparse
import os
import sqlite3
from contextlib import closing
from pathlib import Path


def backup(source, target):
    source, target=Path(source),Path(target)
    if not source.is_file(): raise FileNotFoundError(source)
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    os.close(fd)
    try:
        with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchone()[0]!="ok": raise RuntimeError("Backup failed integrity check")
    except Exception:
        target.unlink(missing_ok=True)
        raise


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("source"); p.add_argument("target"); a=p.parse_args()
    backup(a.source,a.target)
