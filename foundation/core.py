"""Dependency-light Atlas foundation. No external traffic or home control by default."""
from dataclasses import dataclass
from contextlib import contextmanager, closing
from datetime import datetime, timezone, timedelta
from pathlib import Path
import sqlite3
import time
import math
from typing import Callable


class Unavailable(Exception):
    """Provider unavailable, with safe retry metadata (never raw provider bodies)."""
    def __init__(self, message="Provider unavailable", *, kind="transient", retry_after=None):
        super().__init__(message)
        self.kind = kind if kind in {"quota", "transient", "auth", "configuration"} else "transient"
        self.retry_after = retry_after


class TurnCancelled(Exception):
    """User ended or superseded a turn. Never fail over."""


@dataclass(frozen=True)
class Answer:
    text: str
    provider: str
    simulated: bool = False
    audio_wav: bytes | None = None


@dataclass(frozen=True)
class Completion:
    text: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    audio_wav: bytes | None = None


@dataclass(frozen=True)
class Provider:
    name: str
    daily_limit: int | None
    complete: Callable[[str], str | Completion]
    simulated: bool = True
    free_confirmed: bool = False
    native_audio: bool = False
    stream: Callable | None = None

    def __post_init__(self):
        if not self.name or (self.daily_limit is not None and self.daily_limit < 1):
            raise ValueError('Provider needs a name and a positive limit')
        if not self.simulated and not self.free_confirmed:
            raise ValueError('Live provider requires explicit free-only confirmation')


class Usage:
    def __init__(self, path: str | Path, clock=None):
        self.path = str(path)
        self.clock = clock or time.time
        with self._connect() as con:
            con.execute('CREATE TABLE IF NOT EXISTS attempts (id INTEGER PRIMARY KEY, day TEXT NOT NULL, provider TEXT NOT NULL, status TEXT NOT NULL, duration_ms INTEGER)')
            con.execute('CREATE INDEX IF NOT EXISTS attempts_day_provider ON attempts(day, provider)')
            con.execute('CREATE TABLE IF NOT EXISTS provider_health (provider TEXT PRIMARY KEY, failures INTEGER NOT NULL, retry_at REAL NOT NULL, kind TEXT NOT NULL, probe_until REAL NOT NULL DEFAULT 0)')
            cols={r[1] for r in con.execute('PRAGMA table_info(attempts)')}
            for col,kind in [('model','TEXT'),('input_tokens','INTEGER'),('output_tokens','INTEGER')]:
                if col not in cols: con.execute('ALTER TABLE attempts ADD COLUMN '+col+' '+kind)

    @contextmanager
    def _connect(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as con:
            with con: yield con

    def day(self):
        return datetime.fromtimestamp(self.clock(), timezone.utc).date().isoformat()

    def reserve(self, provider: Provider):
        # Atomic reservation: concurrent requests cannot exceed the local cap.
        with self._connect() as con:
            con.execute('BEGIN IMMEDIATE')
            day = self.day()
            count = con.execute('SELECT COUNT(*) FROM attempts WHERE day=? AND provider=?', (day, provider.name)).fetchone()[0]
            if provider.daily_limit is not None and count >= provider.daily_limit:
                return None
            now = self.clock()
            previous = con.execute('SELECT retry_at,probe_until FROM provider_health WHERE provider=?', (provider.name,)).fetchone()
            if previous:
                if max(previous) > now:
                    return None
                # One request may probe a recovering provider, including across workers.
                con.execute('UPDATE provider_health SET probe_until=? WHERE provider=?', (now+60, provider.name))
            return con.execute('INSERT INTO attempts(day,provider,status) VALUES(?,?,?)', (day, provider.name, 'reserved')).lastrowid

    def finish(self, attempt: int, status: str, duration_ms: int, completion=None, error=None):
        with self._connect() as con:
            con.execute('BEGIN IMMEDIATE')
            row = con.execute('SELECT provider FROM attempts WHERE id=? AND status=?', (attempt, 'reserved')).fetchone()
            if row is None:
                return
            name = row[0]
            con.execute('UPDATE attempts SET status=?,duration_ms=?,model=?,input_tokens=?,output_tokens=? WHERE id=? AND status=?', (status, duration_ms, completion.model if completion else None, completion.input_tokens if completion else None, completion.output_tokens if completion else None, attempt, 'reserved'))
            if status == 'success':
                con.execute('DELETE FROM provider_health WHERE provider=?', (name,))
            elif isinstance(error, Unavailable):
                prev = con.execute('SELECT failures,kind,retry_at FROM provider_health WHERE provider=?', (name,)).fetchone()
                failures = min((prev[0]+1) if prev and prev[1]==error.kind else 1, 16)
                base, ceiling = {"quota":(60,1800),"transient":(10,120),"auth":(900,3600),"configuration":(900,3600)}[error.kind]
                delay = min(base * 2**(failures-1), ceiling)
                hint = error.retry_after
                if isinstance(hint,(int,float)) and not isinstance(hint,bool) and math.isfinite(hint) and hint>0:
                    delay = max(delay, min(hint, 30*86400))
                retry_at = max(self.clock()+delay, prev[2] if prev else 0)
                con.execute('INSERT INTO provider_health VALUES(?,?,?,?,0) ON CONFLICT(provider) DO UPDATE SET failures=excluded.failures,retry_at=excluded.retry_at,kind=excluded.kind,probe_until=0', (name,failures,retry_at,error.kind))
            else:
                con.execute('UPDATE provider_health SET probe_until=0 WHERE provider=?', (name,))

    def provider_status(self, providers):
        now = self.clock()
        day = self.day()
        next_day = (datetime.fromtimestamp(now, timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)+timedelta(days=1)).timestamp()
        with self._connect() as con:
            result = []
            for p in providers:
                count = con.execute('SELECT COUNT(*) FROM attempts WHERE day=? AND provider=?', (day,p.name)).fetchone()[0]
                health = con.execute('SELECT retry_at,kind,probe_until FROM provider_health WHERE provider=?',(p.name,)).fetchone()
                availability, retry = "ready", None
                if p.daily_limit is not None and count>=p.daily_limit:
                    availability, retry = "local_limit", max(next_day,health[0] if health else 0)
                elif health:
                    retry = max(health[0], health[2])
                    availability = "probing" if health[2]>now else health[1] if health[0]>now else "recheck"
                result.append({"name":p.name,"local_daily_limit":p.daily_limit,"simulated":p.simulated,"attempts_today":count,"availability":availability,"next_retry_at":datetime.fromtimestamp(retry, timezone.utc).isoformat() if retry and retry>now else None})
            return result

    def today(self):
        return self.summary(self.day())

    def monthly(self):
        return self.summary(self.day()[:7])

    def summary(self, prefix):
        with self._connect() as con:
            rows = con.execute('SELECT provider,status,COUNT(*),AVG(duration_ms),model,SUM(input_tokens),SUM(output_tokens) FROM attempts WHERE day LIKE ? GROUP BY provider,status,model ORDER BY provider,status,model', (prefix + "%",)).fetchall()
        return [{'provider': p, 'status': s, 'count': n, 'average_ms': round(ms, 1) if ms is not None else None, 'model':model,'input_tokens':inp,'output_tokens':out} for p,s,n,ms,model,inp,out in rows]


class Router:
    def __init__(self, providers: list[Provider], usage: Usage):
        self.providers = tuple(providers)
        if len({p.name for p in providers}) != len(providers):
            raise ValueError('Duplicate provider name')
        self.usage = usage

    def ask(self, text: str, *, emit_audio=None, cancelled=lambda: False, prefer_text=False) -> Answer:
        text = text.strip()
        if not text or len(text) > 4000:
            raise ValueError('Message must contain 1–4000 characters')
        # Text-only turns (including HA Assist) should not wait for a native audio session.
        # Retain configured order within each group and keep native audio as fallback.
        providers = sorted(self.providers, key=lambda p: p.native_audio) if prefer_text else self.providers
        for provider in providers:
            if cancelled(): raise TurnCancelled()
            ticket = self.usage.reserve(provider)
            if ticket is None:
                continue
            start = time.monotonic()
            status = 'failed'
            completion = None
            error = None
            emitted = False
            def emit(pcm):
                nonlocal emitted
                if cancelled(): raise TurnCancelled()
                if emit_audio is not None:
                    emit_audio(pcm)
                    emitted = True
            try:
                result = provider.stream(text,emit,cancelled) if emit_audio is not None and provider.stream else provider.complete(text)
                if cancelled(): raise TurnCancelled()
                if isinstance(result,Completion):
                    completion=result
                    result=result.text
                if not isinstance(result, str) or not result.strip():
                    raise Unavailable('Empty response')
                status = 'success'
                return Answer(result, provider.name, provider.simulated, completion.audio_wav if completion else None)
            except TurnCancelled:
                status = 'cancelled'
                raise
            except Unavailable as exc:
                error = exc
                # Never concatenate two providers' speech after partial delivery.
                if emitted: raise Unavailable("Voice response interrupted") from None
            finally:
                self.usage.finish(ticket, status, round((time.monotonic() - start) * 1000),completion,error)
        raise Unavailable('No available provider within local budget')


def demo_reply(text: str) -> str:
    return 'זו תשובת סימולציה של אטלס בלבד. עדיין לא מחובר מודל אמיתי.'


def demo_router(path: str | Path) -> Router:
    return Router([Provider('mock-primary', 100, demo_reply), Provider('mock-backup', 100, demo_reply)], Usage(path))
