"""Explicit home control allowlist; never accepts arbitrary HA service names."""
from dataclasses import dataclass
import httpx
import re
import secrets
import unicodedata
from time import monotonic
from threading import Lock


@dataclass(frozen=True)
class Device:
    id: str
    label: str
    state: str
    commands: tuple[str,...]
    sensitive: bool=False
    voice_commands: tuple[str,...]=()
    aliases: tuple[str,...]=()


DEMO = (
    Device("light.living_room","אור בסלון","off",("on","off"),aliases=("תאורה בסלון","אורות בסלון")),
    Device("light.kitchen","אור במטבח","off",("on","off"),aliases=("תאורה במטבח","אורות במטבח")),
    Device("cover.balcony","תריס במרפסת","closed",("open","close"),aliases=("תריס מרפסת","תריס המרפסת","תריס של המרפסת")),
    Device("switch.heater","אח חשמלי","off",("on","off"),True,aliases=("האח החשמלי",)),
    Device("sensor.plant","לחות בעציץ","42",()),
    Device("binary_sensor.door","דלת כניסה","closed",()),
)
EXPECTED={"on":"on","off":"off","open":"open","close":"closed"}
SERVICES={"light":{"on":"turn_on","off":"turn_off"},"switch":{"on":"turn_on","off":"turn_off"},"cover":{"open":"open_cover","close":"close_cover"}}


def device_name(text):
    """Normalize whitespace and Hebrew vowel marks only; never fuzzy-match."""
    return " ".join("".join(ch for ch in unicodedata.normalize("NFKC",text) if not ("\u0591"<=ch<="\u05c7" and unicodedata.category(ch)=="Mn")).split()).casefold()


def state_label(ident,value):
    if value in ("unknown","unavailable"):return "לא זמין כרגע"
    if ident.startswith("binary_sensor."):
        # HA on/off depends on device_class; don't guess physical meaning.
        return {"on":"פעיל","off":"לא פעיל","open":"פתוח","closed":"סגור"}.get(value,value)
    return {"on":"דולק","off":"כבוי","open":"פתוח","closed":"סגור","opening":"בתהליך פתיחה","closing":"בתהליך סגירה"}.get(value,value)


class HomeError(Exception): pass


class Home:
    def __init__(self,state,devices=DEMO,client=None,base_url=None,token=None):
        self.store=state
        self.devices={d.id:d for d in devices}
        self.client=client
        self.base_url=base_url.rstrip("/") if base_url else None
        self.token=token
        self.pending={}
        self.lock=Lock()
        for d in devices:
            if not re.fullmatch(r"[a-z_]+\.[a-z0-9_]+",d.id):
                raise ValueError("Invalid entity ID")
            if not self.base_url:
                state.execute("INSERT OR IGNORE INTO devices VALUES(?,?)",(d.id,d.state))

    @property
    def simulated(self): return not self.base_url

    def request(self, method,path,**kwargs):
        try:
            r=self.client.request(method,self.base_url+path,headers={"Authorization":"Bearer "+self.token},**kwargs)
            r.raise_for_status()
            return r.json()
        except (httpx.HTTPError,ValueError) as e:
            raise HomeError("Home Assistant request failed") from None

    def read(self,ident):
        if ident not in self.devices: raise HomeError("Device not allowed")
        if self.simulated:
            return self.store.rows("SELECT state FROM devices WHERE id=?",(ident,))[0]["state"]
        result=self.request("GET","/api/states/"+ident)
        value=result.get("state") if isinstance(result,dict) else None
        if not isinstance(value,str): raise HomeError("Invalid state")
        return value

    def list(self):
        out=[]
        for d in self.devices.values():
            try:value=self.read(d.id)
            except HomeError:value="unavailable"
            available=value not in ("unknown","unavailable")
            out.append({"id":d.id,"label":d.label,"state":value,"state_label":state_label(d.id,value),"available":available,"commands":d.commands,"sensitive":d.sensitive})
        return out

    def command(self,ident,action,actor="owner"):
        d=self.devices.get(ident)
        if not d or action not in d.commands or action not in SERVICES.get(ident.split(".")[0],{}):
            raise HomeError("Action not allowed")
        if d.sensitive:
            with self.lock:
                self.pending={k:v for k,v in self.pending.items() if v[2]>monotonic()}
                if len(self.pending)>=100: raise HomeError("Too many pending confirmations")
                key=secrets.token_urlsafe(24)
                self.pending[key]=(ident,action,monotonic()+60,actor)
            return {"status":"confirmation_required","confirmation":key,"device":d.label,"action":action,"simulated":self.simulated}
        return self._execute(ident,action)

    def voice_command(self,ident,action):
        """Separate opt-in for simple authenticated voice light commands only."""
        d=self.devices.get(ident)
        if self.simulated or not d or not ident.startswith("light.") or action not in ("on","off") or action not in d.voice_commands or action not in d.commands:
            raise HomeError("Voice action requires confirmation")
        return self._execute(ident,action)

    def confirm(self,key,actor="owner"):
        with self.lock:
            item=self.pending.get(key)
            if not item or item[2]<monotonic() or item[3]!=actor: raise HomeError("Invalid or expired confirmation")
            self.pending.pop(key)
        return self._execute(item[0],item[1])

    def _execute(self,ident,action):
        expected=EXPECTED[action]
        if self.simulated:
            self.store.execute("UPDATE devices SET state=? WHERE id=?",(expected,ident))
        else:
            domain=ident.split(".")[0]
            self.request("POST","/api/services/"+domain+"/"+SERVICES[domain][action],json={"entity_id":ident})
        try:actual=self.read(ident)
        except HomeError:actual="unavailable"
        return {"status":"verified" if actual==expected else "unverified","device":ident,"state":actual,"simulated":self.simulated}


def configured_home(state,env):
    """Live connection requires a separately reviewed, explicitly configured list."""
    import json
    from urllib.parse import urlsplit
    if env.get("ATLAS_HA_ENABLED")!="yes": return Home(state)
    url=env.get("ATLAS_HA_URL","")
    secret=env.get("ATLAS_HA_TOKEN","")
    parsed=urlsplit(url)
    if parsed.scheme not in ("https","http") or not parsed.hostname or parsed.username or parsed.password or parsed.path not in ("","/") or parsed.query or parsed.fragment or not secret:
        raise ValueError("Invalid Home Assistant configuration")
    if parsed.scheme=="http" and env.get("ATLAS_HA_LOCAL_HTTP_CONFIRMED")!="yes":
        raise ValueError("HTTPS required unless trusted local HTTP explicitly confirmed")
    data=json.loads(env.get("ATLAS_HA_DEVICES","[]"))
    if not isinstance(data,list) or not data or len(data)>100: raise ValueError("Reviewed device list is required")
    allow_writes=env.get("ATLAS_HA_WRITES_CONFIRMED")=="yes"
    allow_voice=allow_writes and env.get("ATLAS_HA_VOICE_WRITES_CONFIRMED")=="yes"
    devices=[]
    for obj in data:
        if not isinstance(obj,dict): raise ValueError("Invalid device")
        ident=obj["id"]; label=obj["label"]
        if not isinstance(ident,str) or not isinstance(label,str) or not 1<=len(device_name(label))<=80 or any(unicodedata.category(ch).startswith("C") for ch in label): raise ValueError("Invalid device")
        aliases=obj.get("aliases",[])
        if not isinstance(aliases,list) or len(aliases)>12 or any(not isinstance(a,str) or not 1<=len(device_name(a))<=80 or any(unicodedata.category(ch).startswith("C") for ch in a) for a in aliases):
            raise ValueError("Invalid device aliases")
        commands=obj.get("commands",[])
        if not isinstance(commands,list) or any(x not in SERVICES.get(ident.split(".")[0],{}) for x in commands):
            raise ValueError("Invalid action")
        voice_commands=obj.get("voice_commands",[])
        if not isinstance(voice_commands,list) or any(x not in commands or x not in ("on","off") for x in voice_commands):
            raise ValueError("Invalid voice action")
        if voice_commands and not ident.startswith("light."):raise ValueError("Only lights can opt into voice actions")
        # UI writes always require confirmation; a separately enabled light-only
        # voice subset is the only exception. No model can select provider actions.
        devices.append(Device(ident,label,"unknown",tuple(commands) if allow_writes else (),True,tuple(voice_commands) if allow_voice else (),tuple(aliases)))
    if len({d.id for d in devices})!=len(devices): raise ValueError("Duplicate entity")
    return Home(state,devices,httpx.Client(timeout=8,follow_redirects=False,trust_env=False),url,secret)
