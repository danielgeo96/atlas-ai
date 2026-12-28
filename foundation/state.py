"""Private, durable household state. One household administrator in this release."""
from contextlib import contextmanager, closing
from datetime import datetime, timezone, timedelta
import sqlite3
import uuid
import unicodedata
from pathlib import Path
from zoneinfo import ZoneInfo


def now():
    return datetime.now(timezone.utc)


def utc(value: datetime):
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Timezone offset required")
    return value.astimezone(timezone.utc).isoformat()


class State:
    def __init__(self, path: str | Path):
        self.path = str(path)
        with self.db() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS memories(id TEXT PRIMARY KEY, label TEXT UNIQUE NOT NULL, content TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, text TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS shopping(id TEXT PRIMARY KEY, item_key TEXT UNIQUE NOT NULL, text TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS reminders(id TEXT PRIMARY KEY, text TEXT NOT NULL, due TEXT NOT NULL, ack INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY, state TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)
            cols={r[1] for r in c.execute("PRAGMA table_info(reminders)")}
            if "repeat_days" not in cols: c.execute("ALTER TABLE reminders ADD COLUMN repeat_days INTEGER NOT NULL DEFAULT 0")
            if "repeat_zone" not in cols: c.execute("ALTER TABLE reminders ADD COLUMN repeat_zone TEXT NOT NULL DEFAULT 'UTC'")
            if "kind" not in cols: c.execute("ALTER TABLE reminders ADD COLUMN kind TEXT NOT NULL DEFAULT 'reminder'")

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as c:
            c.row_factory = sqlite3.Row
            with c:
                yield c

    def rows(self, sql, args=()):
        with self.db() as c:
            return [dict(row) for row in c.execute(sql,args).fetchall()]

    def execute(self, sql, args=()):
        with self.db() as c:
            return c.execute(sql,args).rowcount

    def memories(self):
        return self.rows("SELECT * FROM memories ORDER BY label")

    def remember(self, label, content):
        label, content = label.strip(), content.strip()
        if not label or not content or len(label)>100 or len(content)>1000:
            raise ValueError("Invalid memory")
        with self.db() as c:
            c.execute("INSERT INTO memories VALUES(?,?,?) ON CONFLICT(label) DO UPDATE SET content=excluded.content",(uuid.uuid4().hex,label,content))
            return dict(c.execute("SELECT * FROM memories WHERE label=?",(label,)).fetchone())

    def delete_memory(self, ident):
        return self.execute("DELETE FROM memories WHERE id=?",(ident,))==1

    def tasks(self):
        return self.rows("SELECT id,text,done FROM tasks ORDER BY rowid")

    def add_task(self, text):
        text = text.strip()
        if not text or len(text)>500: raise ValueError("Invalid task")
        ident=uuid.uuid4().hex
        self.execute("INSERT INTO tasks(id,text) VALUES(?,?)",(ident,text))
        return {"id":ident,"text":text,"done":0}

    def finish_task(self, ident, done=True):
        return self.execute("UPDATE tasks SET done=? WHERE id=?",(int(done),ident))==1

    def delete_task(self, ident):
        return self.execute("DELETE FROM tasks WHERE id=?",(ident,))==1

    @staticmethod
    def shopping_key(text):
        if not isinstance(text,str): raise ValueError("Invalid shopping item")
        value=" ".join(unicodedata.normalize("NFKC",text).split())
        if not value or len(value)>100 or any(unicodedata.category(ch).startswith("C") for ch in value):
            raise ValueError("Invalid shopping item")
        return value.casefold()

    def shopping(self):
        return self.rows("SELECT id,text,done FROM shopping ORDER BY done,rowid")

    def add_shopping(self,text):
        key=self.shopping_key(text)
        value=" ".join(unicodedata.normalize("NFKC",text).split())
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            existing=c.execute("SELECT id FROM shopping WHERE item_key=?",(key,)).fetchone()
            if existing is None and c.execute("SELECT count(*) FROM shopping").fetchone()[0]>=100:
                raise ValueError("Shopping list full")
            c.execute("INSERT INTO shopping(id,item_key,text) VALUES(?,?,?) ON CONFLICT(item_key) DO UPDATE SET done=0",(uuid.uuid4().hex,key,value))
            return dict(c.execute("SELECT id,text,done FROM shopping WHERE item_key=?",(key,)).fetchone())

    def find_shopping(self,text):
        rows=self.rows("SELECT id,text,done FROM shopping WHERE item_key=?",(self.shopping_key(text),))
        return rows[0] if rows else None

    def finish_shopping(self,ident,done=True):
        return self.execute("UPDATE shopping SET done=? WHERE id=?",(int(done),ident))==1

    def delete_shopping(self,ident):
        return self.execute("DELETE FROM shopping WHERE id=?",(ident,))==1

    def reminders(self):
        return self.rows("SELECT * FROM reminders ORDER BY due")

    def add_reminder(self,text,due,repeat_days=0,kind="reminder",repeat_zone="UTC"):
        text=text.strip()
        if not text or len(text)>500: raise ValueError("Invalid reminder")
        stamp=utc(due)
        if due<=now(): raise ValueError("Reminder must be in the future")
        if repeat_days not in (0,1,7) or kind not in ("reminder","timer") or (kind=="timer" and repeat_days): raise ValueError("Unsupported recurrence")
        ZoneInfo(repeat_zone)
        ident=uuid.uuid4().hex
        self.execute("INSERT INTO reminders(id,text,due,repeat_days,kind,repeat_zone) VALUES(?,?,?,?,?,?)",(ident,text,stamp,repeat_days,kind,repeat_zone))
        return {"id":ident,"text":text,"due":stamp,"ack":0,"repeat_days":repeat_days,"kind":kind,"repeat_zone":repeat_zone}

    def due(self, at=None):
        return self.rows("SELECT * FROM reminders WHERE ack=0 AND due<=? ORDER BY due",(utc(at or now()),))

    def acknowledge(self, ident):
        from datetime import timedelta
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT due,repeat_days,repeat_zone FROM reminders WHERE id=? AND ack=0",(ident,)).fetchone()
            if row is None: return False
            if row["repeat_days"]:
                due=datetime.fromisoformat(row["due"])
                if due>now(): return False
                due=next_recurrence(due, row["repeat_days"], row["repeat_zone"], now())
                c.execute("UPDATE reminders SET due=? WHERE id=?",(utc(due),ident))
            else:
                c.execute("UPDATE reminders SET ack=1 WHERE id=?",(ident,))
            return True

    def cancel_reminder(self, ident):
        return self.execute("DELETE FROM reminders WHERE id=?",(ident,))==1

    def setting(self, key, default=""):
        rows=self.rows("SELECT value FROM settings WHERE key=?",(key,))
        return rows[0]["value"] if rows else default

    def set_setting(self,key,value):
        self.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(key,value))


def next_recurrence(due,days,zone,after):
    """Keep wall time in the configured zone. Skip nonexistent DST times.
    For ambiguous times, use the first occurrence only."""
    z=ZoneInfo(zone)
    local=due.astimezone(z)
    wall=local.replace(tzinfo=None)
    after_local=after.astimezone(z).replace(tzinfo=None)
    elapsed=max(0,(after_local.date()-wall.date()).days)
    step=timedelta(days=days)
    candidate=wall+step*max(1,elapsed//days)
    for _ in range(5):
        tentative=candidate.replace(tzinfo=z,fold=0)
        instant=tentative.astimezone(timezone.utc)
        if instant.astimezone(z).replace(tzinfo=None)==candidate and instant>after:
            return instant
        candidate+=step
    raise ValueError("Could not calculate recurrence")
