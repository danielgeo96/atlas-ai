"""Dependency-light Atlas foundation. No external traffic or home control by default."""
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import time
from typing import Callable


class Unavailable(Exception):
    """Provider unavailable or all permitted capacity exhausted."""


@dataclass(frozen=True)
class Answer:
    text: str
    provider: str
    simulated: bool = False


@dataclass(frozen=True)
class Provider:
    name: str
    daily_limit: int
    complete: Callable[[str], str]
    simulated: bool = True

    def __post_init__(self):
        if not self.name or self.daily_limit < 1:
            raise ValueError('Provider needs a name and a positive limit')
        if not self.simulated:
            raise ValueError('Live providers are disabled in this foundation')


class Usage:
    def __init__(self, path: str | Path):
        self.path = str(path)
        with self._connect() as con:
            con.execute('CREATE TABLE IF NOT EXISTS attempts (id INTEGER PRIMARY KEY, day TEXT NOT NULL, provider TEXT NOT NULL, status TEXT NOT NULL, duration_ms INTEGER)')
            con.execute('CREATE INDEX IF NOT EXISTS attempts_day_provider ON attempts(day, provider)')

    def _connect(self):
        return sqlite3.connect(self.path, timeout=5)

    @staticmethod
    def day():
        return datetime.now(timezone.utc).date().isoformat()

    def reserve(self, provider: Provider):
        # Atomic reservation: concurrent requests cannot exceed the local cap.
        with self._connect() as con:
            con.execute('BEGIN IMMEDIATE')
            day = self.day()
            count = con.execute('SELECT COUNT(*) FROM attempts WHERE day=? AND provider=?', (day, provider.name)).fetchone()[0]
            if count >= provider.daily_limit:
                return None
            return con.execute('INSERT INTO attempts(day,provider,status) VALUES(?,?,?)', (day, provider.name, 'reserved')).lastrowid

    def finish(self, attempt: int, status: str, duration_ms: int):
        with self._connect() as con:
            con.execute('UPDATE attempts SET status=?,duration_ms=? WHERE id=? AND status=?', (status, duration_ms, attempt, 'reserved'))

    def today(self):
        with self._connect() as con:
            rows = con.execute('SELECT provider,status,COUNT(*),AVG(duration_ms) FROM attempts WHERE day=? GROUP BY provider,status ORDER BY provider,status', (self.day(),)).fetchall()
        return [{'provider': p, 'status': s, 'count': n, 'average_ms': round(ms, 1) if ms is not None else None} for p,s,n,ms in rows]


class Router:
    def __init__(self, providers: list[Provider], usage: Usage):
        self.providers = tuple(providers)
        if len({p.name for p in providers}) != len(providers):
            raise ValueError('Duplicate provider name')
        self.usage = usage

    def ask(self, text: str) -> Answer:
        text = text.strip()
        if not text or len(text) > 4000:
            raise ValueError('Message must contain 1–4000 characters')
        for provider in self.providers:
            ticket = self.usage.reserve(provider)
            if ticket is None:
                continue
            start = time.monotonic()
            status = 'failed'
            try:
                result = provider.complete(text)
                if not isinstance(result, str) or not result.strip():
                    raise Unavailable('Empty response')
                status = 'success'
                return Answer(result, provider.name, provider.simulated)
            except Unavailable:
                pass
            finally:
                self.usage.finish(ticket, status, round((time.monotonic() - start) * 1000))
        raise Unavailable('No available provider within local budget')


def demo_reply(text: str) -> str:
    return 'זו תשובת סימולציה של אטלס בלבד. עדיין לא מחובר מודל אמיתי.'


def demo_router(path: str | Path) -> Router:
    return Router([Provider('mock-primary', 100, demo_reply), Provider('mock-backup', 100, demo_reply)], Usage(path))
