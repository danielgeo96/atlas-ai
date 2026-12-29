"""Reuse existing authenticated Atlas cloud gateway; keys never leave it."""
import httpx
from .core import Provider, Completion, Unavailable, TurnCancelled
from .gemini_live import live_complete, failure
from .providers import SYSTEM

BASE="https://atlas-token-serivce.daniel96geo.workers.dev/"

def gateway_providers(token,assistant_name="אטלס",client=None,live=live_complete):
    system=SYSTEM.replace("אתה אטלס","אתה "+assistant_name)
    def post(path,**kwargs):
        try:
            with httpx.Client(timeout=4 if path=="" else 12,follow_redirects=False,trust_env=False) as default:
                r=(client or default).post(BASE+path,headers={"Authorization":"Bearer "+token},**kwargs)
                if not r.is_success:raise failure(r.status_code)
                data=r.json()
                if not isinstance(data,dict):raise ValueError("Invalid gateway response")
                return data
        except (httpx.HTTPError,ValueError,TypeError,AttributeError):raise Unavailable("Atlas gateway unavailable") from None
    def primary(text,emit=None,cancelled=lambda:False):
        if cancelled():raise TurnCancelled()
        data=post("")
        key=data.get("token")
        if not isinstance(key,str) or not key or len(key)>4096:raise Unavailable("No temporary token")
        if cancelled():raise TurnCancelled()
        return live(text,"gemini-4-live",key,system,emit_audio=emit,cancelled=cancelled,ephemeral=True)
    def backup(text):
        # The existing gateway allows 1,000 characters, preserve the current
        # question at the end and avoid raw credentials or other configuration.
        result=post("v1/fallback",json={"text":text[-1000:],"name":assistant_name,"tone":"warm"})
        if result.get("provider") not in ("groq","openrouter") or not isinstance(result.get("text"),str):
            raise Unavailable("Gateway backup unavailable")
        return Completion(result["text"],str(result.get("model","gateway"))[:100])
    return [Provider("gemini-gateway",None,primary,simulated=False,free_confirmed=True,native_audio=True,stream=primary),
            Provider("backup-gateway",60,backup,simulated=False,free_confirmed=True)]

