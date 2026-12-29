"""Small testable private Atlas HTTP client for the HA conversation adapter."""
import hashlib
import secrets
from urllib.parse import urlsplit
import asyncio
import aiohttp


def validate(url,token,allow_http=False):
    parsed=urlsplit(url)
    if parsed.scheme not in ("https","http") or not parsed.hostname or parsed.username or parsed.password or parsed.path not in ("","/") or parsed.query or parsed.fragment:
        raise ValueError("Invalid Atlas URL")
    if parsed.scheme=="http" and not allow_http:raise ValueError("HTTP needs explicit trusted-LAN approval")
    if len(token)<32:raise ValueError("Invalid Atlas token")
    return url.rstrip("/")


class AtlasClient:
    def __init__(self,session,url,token,allow_http=False):
        self.session=session;self.url=validate(url,token,allow_http);self.token=token

    def headers(self):return {"Authorization":"Bearer "+self.token}

    async def status(self):
        async with self.session.get(self.url+"/v1/status",headers=self.headers(),allow_redirects=False,timeout=aiohttp.ClientTimeout(total=10)) as r:
            r.raise_for_status()
            if r.status!=200:raise ValueError("Invalid status")
            result=await r.json()
            # Shared speaker must never use a personal/admin profile.
            if result.get("admin") is not False or result.get("shared_profile") is not True:
                raise ValueError("Use a dedicated restricted speaker profile")
            return result

    async def ask(self,text,conversation_id,device_id):
        session=hashlib.sha256((str(device_id)+":"+str(conversation_id)).encode()).hexdigest() if device_id and conversation_id else secrets.token_hex(32)
        headers={**self.headers(),"X-Atlas-Session":session}
        async with self.session.post(self.url+"/v1/chat",headers=headers,json={"text":text,"use_memory":False},allow_redirects=False,timeout=aiohttp.ClientTimeout(total=40)) as r:
            r.raise_for_status()
            if r.status!=200:raise ValueError("Invalid response")
            result=await r.json()
            if not isinstance(result.get("text"),str) or not result["text"]:raise ValueError("No response")
            return result["text"]
