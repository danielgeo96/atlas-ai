"""Opt-in per-profile IMAP preview. TLS, read-only mailbox, no SMTP and no cloud prompt."""
from email import policy
from email.parser import BytesParser
import imaplib
import re
import ssl
from threading import Lock
from time import monotonic
from contextlib import contextmanager
import unicodedata

HOSTS={"gmail":"imap.gmail.com","icloud":"imap.mail.me.com"}

def clean(value,limit=250):
    return " ".join("".join(c for c in str(value or "") if not unicodedata.category(c).startswith("C") or c in "\n\t").split())[:limit]

class Mailbox:
    def __init__(self,provider="",username="",password="",factory=imaplib.IMAP4_SSL,clock=monotonic):
        self.provider=provider;self.username=username;self.password=password;self.factory=factory;self.clock=clock
        self.enabled=bool(provider or username or password)
        if self.enabled and (provider not in HOSTS or not re.fullmatch(r"[^\s@]{1,100}@[^\s@]{1,150}",username) or not 8<=len(password)<=256 or any(ord(c)<32 for c in password)):
            raise ValueError("Invalid private mail configuration")
        self.lock=Lock();self.lists={}
    @contextmanager
    def connect(self):
        client=self.factory(HOSTS[self.provider],993,ssl_context=ssl.create_default_context(),timeout=8)
        try:
            if client.login(self.username,self.password)[0]!="OK":raise ValueError("Login failed")
            kind,count=client.select("INBOX",readonly=True)
            if kind!="OK":raise ValueError("Mailbox unavailable")
            count=int(count[0])
            validity=client.response("UIDVALIDITY")[1][0]
            if not isinstance(validity,bytes) or not validity.isdigit() or count<0:raise ValueError("Mailbox identity unavailable")
            yield client,count,validity
        finally:
            try:client.logout()
            except (OSError,imaplib.IMAP4.error):pass
    def recent(self,session,unread=False):
        with self.connect() as (client,count,validity):
            if count==0:return "אין מיילים בתיבת הדואר."
            # Inspect only the most recent 20 messages, not an unbounded search.
            typ,rows=client.fetch(f"{max(1,count-19)}:{count}","(UID FLAGS BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)]<0.8192>)")
            if typ!="OK":raise ValueError("Fetch failed")
            items=[]
            for row in rows:
                if not isinstance(row,tuple) or len(row)!=2 or not isinstance(row[0],bytes) or not isinstance(row[1],bytes):continue
                meta,raw=row
                uid=re.search(rb"\bUID (\d+)\b",meta)
                flags=re.search(rb"\bFLAGS \(([^)]*)\)",meta)
                if not uid or not flags or len(raw)>8192:continue
                seen=b"\\Seen" in flags[1].split()
                if unread and seen:continue
                msg=BytesParser(policy=policy.default).parsebytes(raw,headersonly=True)
                items.append((uid[1].decode("ascii"),clean(msg.get("From"),100),clean(msg.get("Subject"),140) or "ללא נושא",seen))
            items=list(reversed(items))[:8]
            if session:
                with self.lock:
                    self.lists={k:v for k,v in self.lists.items() if v[0]>self.clock()}
                    if len(self.lists)<50 or session in self.lists:self.lists[session]=(self.clock()+300,validity,[i[0] for i in items])
            if not items:return "לא נמצאו הודעות מתאימות בין 20 ההודעות האחרונות."
            return "מתוך 20 המיילים האחרונים: "+"; ".join(f"{n}. {i[1]} — {i[2]}"+("" if i[3] else " (לא נקרא)") for n,i in enumerate(items,1))+". אפשר לבקש הצגת מייל לפי מספר במשך חמש דקות."
    def preview(self,number,session):
        with self.lock:
            entry=self.lists.get(session)
            if not entry or entry[0]<=self.clock() or not 1<=number<=len(entry[2]):return "בקש תחילה את המיילים האחרונים באותה שיחה."
            validity,uid=entry[1],entry[2][number-1]
        with self.connect() as (client,_,current):
            if current!=validity:return "תיבת הדואר השתנתה. בקש שוב את רשימת המיילים."
            typ,rows=client.uid("FETCH",uid,"(UID BODY.PEEK[]<0.65536>)")
            if typ!="OK":raise ValueError("Fetch failed")
            raw=next((x[1] for x in rows if isinstance(x,tuple) and len(x)==2 and isinstance(x[0],bytes) and re.search(rb"\bUID "+uid.encode()+rb"\b",x[0]) and isinstance(x[1],bytes) and len(x[1])<=65536),None)
            if raw is None:return "המייל אינו זמין עוד."
            msg=BytesParser(policy=policy.default).parsebytes(raw)
            body=msg.get_body(preferencelist=("plain",))
            text=""
            if body is not None and body.get_content_disposition()!="attachment":
                content=body.get_content()
                if isinstance(content,str):text=clean(content,1000)
            return "נושא: "+clean(msg.get("Subject"),140)+". תצוגה מקדימה בלבד: "+(text or "לא נמצאה גרסת טקסט פשוט; פתח את המייל באפליקציה.")+" לא הועבר למודל."
    def intent(self,text,session):
        q=" ".join(text.strip().rstrip("?!.,").split())
        unread=q in ("מה המיילים שלא קראתי","יש לי מיילים חדשים","מה המיילים החדשים שלי","סכם לי מיילים חדשים")
        recent=q in ("מה המיילים האחרונים שלי","תראה לי את המיילים שלי","תקריא לי את המיילים האחרונים","סכם לי את המיילים")
        m=re.fullmatch(r"(?:הצג|תציג|תקריא|סכם|קרא) (?:לי )?מייל (?:מספר )?([1-8])",q)
        if not (unread or recent or m):return None
        if not self.enabled:return "תיבת המייל האישית שלך עדיין לא חוברה."
        if not session:return "פתח שיחה מאומתת לפני קריאת מיילים."
        try:
            return self.preview(int(m[1]),session) if m else self.recent(session,unread)
        except (OSError,ValueError,TypeError,AttributeError,LookupError,imaplib.IMAP4.error,UnicodeError):
            return "לא הצלחתי לקרוא את המיילים כרגע. בדוק חיבור והרשאות, ללא שינוי בתיבה."
