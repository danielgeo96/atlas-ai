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


class Profiles:
    def __init__(self,primary:State,token,additional=()):
        owner=Profile("owner","מנהל",token,primary,True,True)
        self.items=[owner]
        tokens={token};ids={"owner"}
        for item in additional:
            ident=item["id"]; label=item["label"]; secret=item["token"]
            if not isinstance(ident,str) or not re.fullmatch(r"[a-z0-9_-]{1,32}",ident) or ident in ids:
                raise ValueError("Invalid profile ID")
            if not isinstance(label,str) or not 1<=len(label)<=40 or not isinstance(secret,str) or len(secret)<32 or secret in tokens:
                raise ValueError("Invalid profile credential")
            path=Path(primary.path)
            db=path.with_name(path.stem+"-profile-"+ident+".sqlite3")
            self.items.append(Profile(ident,label,secret,State(db),False,item.get("home_access") is True))
            ids.add(ident);tokens.add(secret)
        if len(self.items)>9:raise ValueError("Too many profiles")

    @classmethod
    def configured(cls,primary,token,env):
        data=json.loads(env.get("ATLAS_PROFILES","[]"))
        if not isinstance(data,list) or len(data)>8: raise ValueError("Invalid profile list")
        return cls(primary,token,data)

    def authenticate(self,authorization):
        found=None
        for profile in self.items:
            if secrets.compare_digest(authorization.encode(),("Bearer "+profile.token).encode()):found=profile
        return found
