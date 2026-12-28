"""Explicit, no-key encyclopedia research. Not a general-purpose web search engine."""
import re
import html
import httpx
from urllib.parse import quote


class Research:
    def __init__(self,enabled=False,client=None):
        self.enabled=enabled
        self.client=client

    def search(self,query):
        query=query.strip()
        if not self.enabled:return {"text":"חיפוש בוויקיפדיה עדיין לא הופעל.","sources":[]}
        if not 1<=len(query)<=150:raise ValueError("Invalid research query")
        try:
            with httpx.Client(timeout=8,follow_redirects=False,trust_env=False) as default:
                r=(self.client or default).get("https://he.wikipedia.org/w/api.php",params={"action":"query","list":"search","srsearch":query,"srlimit":3,"format":"json","utf8":1},headers={"User-Agent":"AtlasHomeAssistant/0.1 (personal, user initiated encyclopedia lookup)"})
                r.raise_for_status()
                raw=r.json()["query"]["search"][:3]
                sources=[]
                for x in raw:
                    title=x["title"]
                    snippet=html.unescape(re.sub(r"<[^>]*>","",x.get("snippet","")))[:400]
                    if not isinstance(title,str):continue
                    sources.append({"title":title,"snippet":snippet,"url":"https://he.wikipedia.org/wiki/"+quote(title.replace(" ","_"),safe="")})
                return {"text":"מצאתי בויקיפדיה: "+"; ".join(x["title"]+": "+x["snippet"] for x in sources) if sources else "לא נמצאו תוצאות.", "sources":sources}
        except (httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError):
            return {"text":"לא הצלחתי לחפש בוויקיפדיה כרגע.","sources":[]}


class GatewayResearch:
    """Existing bounded encyclopedia service (English for foreign names)."""
    enabled=True
    def __init__(self,token,client=None):
        self.token=token;self.client=client
    def search(self,query):
        query=query.strip()
        if not 2<=len(query)<=120:raise ValueError("Invalid research query")
        aliases={"נורטהיים":"Northeim","נורתהיים":"Northeim","נורתייים":"Northeim","נורתיים":"Northeim","הנובר":"Hanover","ברלין":"Berlin","מינכן":"Munich"}
        query=aliases.get(query.replace("׳","").replace("'",""),query)
        try:
            with httpx.Client(timeout=12,follow_redirects=False,trust_env=False) as default:
                r=(self.client or default).post("https://atlas-token-serivce.daniel96geo.workers.dev/v1/research",headers={"Authorization":"Bearer "+self.token},json={"query":query})
                r.raise_for_status();data=r.json()
                if data.get("provider")=="research" and isinstance(data.get("text"),str):
                    return {"text":data["text"][:1500],"sources":data.get("sources",[])[:3]}
        except (httpx.HTTPError,ValueError,TypeError,AttributeError):pass
        return {"text":"לא הצלחתי לחפש בוויקיפדיה כרגע.","sources":[]}


class WebResearch:
    """Optional reviewed SearXNG JSON endpoint. No public instances assumed."""
    def __init__(self,url=None,allow_http=False,client=None):
        from urllib.parse import urlsplit
        self.url=url.rstrip("/") if url else None
        self.client=client
        if self.url:
            p=urlsplit(self.url)
            if p.scheme not in ("https","http") or not p.hostname or p.username or p.password or p.query or p.fragment or p.path not in ("","/"):
                raise ValueError("Invalid search service URL")
            if p.scheme=="http" and not allow_http:raise ValueError("Explicit local HTTP approval required")
    @property
    def enabled(self):return self.url is not None
    def search(self,query,news=False):
        from urllib.parse import urlsplit
        query=query.strip()
        if not self.url:return {"text":"חיפוש אינטרנט כללי טרם הוגדר.","sources":[]}
        if not 1<=len(query)<=150:raise ValueError("Invalid search query")
        try:
            with httpx.Client(timeout=10,follow_redirects=False,trust_env=False) as default:
                params={"q":query,"format":"json","language":"he","safesearch":1}
                if news:params.update(categories="news",time_range="day")
                r=(self.client or default).get(self.url+"/search",params=params)
                r.raise_for_status()
                sources=[]
                for x in r.json()["results"][:8]:
                    u=urlsplit(x["url"])
                    if u.scheme!="https" or not u.hostname or u.username or u.password:continue
                    title=html.unescape(re.sub(r"<[^>]*>","",x["title"]))[:180]
                    snippet=html.unescape(re.sub(r"<[^>]*>","",x.get("content","")))[:300]
                    sources.append({"title":title,"snippet":snippet,"url":x["url"]})
                    if len(sources)>=3:break
                return {"text":("תוצאות חדשות מהחיפוש ביממה האחרונה (זמן הפרסום לא אומת): " if news else "אלה תוצאות חיפוש, לא מידע שאומת מול הדפים: ")+"; ".join(s["title"]+": "+s["snippet"] for s in sources) if sources else "לא נמצאו תוצאות מתאימות.","sources":sources}
        except (httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError):
            return {"text":"חיפוש האינטרנט אינו זמין כרגע.","sources":[]}
