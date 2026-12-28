"""Separate profile credentials and private databases. No self-registration."""
from dataclasses import dataclass, field
from pathlib import Path
import json
import re
import secrets
from .state import State


@dataclass(frozen=True)
class Profile:
    id:str
    label:str
    token:str
    state:State
    admin:bool=False
    home_access:bool=False
    calendar_entity:str=""
    calendar_writes:bool=False
    music_player:str=""
    music_entry_id:str=""
    music_username:str=""
    music_playlist:str=""
    todo_entity:str=""
    presence_entity:str=""
    traffic_entity:str=""
    mail_provider:str=""
    mail_username:str=""
    mail_password:str=field(default="",repr=False)
    mobile_notify:str=""


class Profiles:
    def __init__(self,primary:State,token,additional=(),owner_label="מנהל"):
        owner=Profile("owner",owner_label,token,primary,True,True)
        self.items=[owner]
        tokens={token};ids={"owner"}
        for item in additional:
            ident=item["id"]; label=item["label"]; secret=item["token"]
            if not isinstance(ident,str) or not re.fullmatch(r"[a-z0-9_-]{1,32}",ident) or ident in ids:
                raise ValueError("Invalid profile ID")
            if not isinstance(label,str) or not 1<=len(label)<=40 or not isinstance(secret,str) or len(secret)<32 or secret in tokens:
                raise ValueError("Invalid profile credential")
            def option(key,pattern):
                value=item.get(key,"")
                if not isinstance(value,str) or (value and not re.fullmatch(pattern,value)):
                    raise ValueError("Invalid profile integration")
                return value
            calendar=option("calendar_entity",r"calendar\.[a-z0-9_]+")
            player=option("music_player",r"media_player\.[a-z0-9_]+")
            entry=option("music_entry_id",r"[a-zA-Z0-9_-]{1,80}")
            username=option("music_username",r"[\w .@-]{1,80}")
            playlist=option("music_playlist",r"spotify://playlist/[A-Za-z0-9]{1,80}")
            todo=option("todo_entity",r"todo\.[a-z0-9_]+")
            presence=option("presence_entity",r"person\.[a-z0-9_]+")
            traffic=option("traffic_entity",r"sensor\.[a-z0-9_]+")
            if (presence or traffic) and item.get("home_access") is not True:raise ValueError("Personal HA mapping requires home access")
            mail_provider=option("mail_provider",r"gmail|icloud")
            mail_username=option("mail_username",r"[^\s@]{1,100}@[^\s@]{1,150}")
            mail_password=item.get("mail_password","")
            if not isinstance(mail_password,str):raise ValueError("Invalid mail password")
            mobile_notify=option("mobile_notify",r"notify\.mobile_app_[a-z0-9_]+")
            if ident=="shared" and any((calendar,player,todo,presence,traffic,mail_provider,mail_username,mail_password,mobile_notify)):
                raise ValueError("Shared profile cannot have personal accounts")
            writes=item.get("calendar_writes") is True
            if (writes and not calendar) or (any((player,entry,username,playlist)) and not all((player,entry,username))):
                raise ValueError("Incomplete personal integration")
            path=Path(primary.path)
            db=path.with_name(path.stem+"-profile-"+ident+".sqlite3")
            self.items.append(Profile(ident,label,secret,State(db),False,item.get("home_access") is True,calendar,writes,player,entry,username,playlist,todo,presence,traffic,mail_provider,mail_username,mail_password,mobile_notify))
            ids.add(ident);tokens.add(secret)
        if len(self.items)>9:raise ValueError("Too many profiles")

    @classmethod
    def configured(cls,primary,token,env,household=None):
        data=json.loads(env.get("ATLAS_PROFILES","[]"))
        if not isinstance(data,list) or len(data)>8: raise ValueError("Invalid profile list")
        household=household or {}
        partner=household.get("partner")
        if partner:
            existing=next((x for x in data if isinstance(x,dict) and x.get("id")=="partner"),None)
            if existing is None and len(data)<8:
                existing={"id":"partner","label":partner,"home_access":True}
                data.append(existing)
            if existing is not None and not existing.get("token"):
                generated=primary.setting("partner_pairing_token")
                if not generated:
                    generated=secrets.token_urlsafe(36)
                    primary.set_setting("partner_pairing_token",generated)
                existing["token"]=generated
                existing.setdefault("label",partner)
        if household:
            shared=next((x for x in data if isinstance(x,dict) and x.get("id")=="shared"),None)
            if shared is None and len(data)<8:
                shared={"id":"shared","label":"רמקול משותף","home_access":True}
                data.append(shared)
            if shared is not None and not shared.get("token"):
                generated=primary.setting("shared_pairing_token")
                if not generated:
                    generated=secrets.token_urlsafe(36)
                    primary.set_setting("shared_pairing_token",generated)
                shared["token"]=generated
                shared.setdefault("label","רמקול משותף")
        return cls(primary,token,data,household.get("owner","מנהל"))

    def authenticate(self,authorization):
        found=None
        for profile in self.items:
            if secrets.compare_digest(authorization.encode(),("Bearer "+profile.token).encode()):found=profile
        return found
