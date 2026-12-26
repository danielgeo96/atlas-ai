"""Cloud adapters, disabled by default; only explicit, confirmed free accounts."""
import os
import re
import httpx
from .core import Provider, Unavailable, Completion

URLS={
    "groq":"https://api.groq.com/openai/v1/chat/completions",
    "openrouter":"https://openrouter.ai/api/v1/chat/completions",
}
GROQ_MODELS={"openai/gpt-oss-120b","openai/gpt-oss-20b"}
SYSTEM="אתה אטלס, עוזר אישי חם ונעים. דבר בעברית ברורה וקצרה. אל תטען שביצעת פעולה או בדקת מידע עדכני. אין לך כלי ביצוע או חיפוש בשלב זה."


def cloud_provider(name,model,key,limit,confirmed,client=None):
    if name not in URLS or not confirmed or not key or not 1<=limit<=1000:
        raise ValueError("Cloud access requires explicitly confirmed free-only account and cap")
    if name=="openrouter" and not re.fullmatch(r"[a-zA-Z0-9_./-]+:free",model):
        raise ValueError("Only explicit :free model permitted")
    if name=="groq" and model not in GROQ_MODELS: raise ValueError("Model not allowlisted")
    def complete(text):
        payload={"model":model,"messages":[{"role":"system","content":SYSTEM},{"role":"user","content":text}],"max_tokens":500}
        if name=="openrouter": payload["provider"]={"allow_fallbacks":False}
        try:
            with httpx.Client(timeout=12,follow_redirects=False,trust_env=False) as default:
                r=(client or default).post(URLS[name],headers={"Authorization":"Bearer "+key},json=payload)
                r.raise_for_status()
                result=r.json()
                value=result["choices"][0]["message"]["content"]
                if not isinstance(value,str) or not value.strip(): raise ValueError()
                usage=result.get("usage") or {}
                def count(k):
                    x=usage.get(k)
                    return x if isinstance(x,int) and not isinstance(x,bool) and x>=0 else None
                return Completion(value,model,count("prompt_tokens"),count("completion_tokens"))
        except (httpx.HTTPError,ValueError,TypeError,KeyError,IndexError):
            raise Unavailable("Cloud request failed") from None
    return Provider(name,limit,complete,simulated=False,free_confirmed=True)


def configured_providers(env=None):
    env=os.environ if env is None else env
    names=[x.strip() for x in env.get("ATLAS_LIVE_PROVIDERS","").split(",") if x.strip()]
    return [cloud_provider(n,env.get(n.upper()+"_MODEL",""),env.get(n.upper()+"_API_KEY",""),int(env.get(n.upper()+"_DAILY_LIMIT","30")),env.get(n.upper()+"_FREE_ONLY_CONFIRMED")=="yes") for n in names]
