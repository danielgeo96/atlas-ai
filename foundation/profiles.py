"""Separate profile credentials and private databases. No self-registration."""
from dataclasses import dataclass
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
            writes=item.get("calendar_writes") is True
            if (writes and not calendar) or (any((player,entry,username,playlist)) and not all((player,entry,username))):
                raise ValueError("Incomplete personal integration")
            path=Path(primary.path)
            db=path.with_name(path.stem+"-profile-"+ident+".sqlite3")
            self.items.append(Profile(ident,label,secret,State(db),False,item.get("home_access") is True,calendar,writes,player,entry,username,playlist,todo,presence,traffic))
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
        return cls(primary,token,data,household.get("owner","מנהל"))

    def authenticate(self,authorization):
        found=None
        for profile in self.items:
            if secrets.compare_digest(authorization.encode(),("Bearer "+profile.token).encode()):found=profile
        return found
