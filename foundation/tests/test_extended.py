import tempfile
import unittest
from pathlib import Path
from datetime import datetime,timezone,timedelta
import httpx
from fastapi.testclient import TestClient
from foundation.api import build_app
from foundation.core import demo_router, Router
from foundation.state import State
from foundation.home import Home,Device
from foundation.profiles import Profiles
from foundation.notifications import Notifications
from foundation.research import Research
from foundation.providers import cloud_provider


class Extended(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/"state.db"
        self.state=State(self.path)
        self.router=demo_router(self.path)
        self.tokens={"owner":"o"*40,"guest":"g"*40,"shared":"s"*40}
        self.profiles=Profiles(self.state,self.tokens["owner"],[
            {"id":"guest","label":"Guest","token":self.tokens["guest"],"home_access":True},
            {"id":"shared","label":"Shared","token":self.tokens["shared"],"home_access":False}])
        self.home=Home(self.state)
        self.client=TestClient(build_app(self.router,self.tokens["owner"],state=self.state,home=self.home,profiles=self.profiles))

    def tearDown(self):
        self.client.close();self.temp.cleanup()

    def req(self,method,path,profile="owner",body=None):
        return self.client.request(method,path,headers={"Authorization":"Bearer "+self.tokens[profile],"X-Atlas-Session":"shared-session-1234"},json=body)

    def test_private_profile_storage_and_permissions(self):
        p=self.req("POST","/v1/memories",body={"label":"private","content":"owner-only"}).json()
        self.req("POST","/v1/tasks","owner",{"text":"private task"})
        self.assertEqual(self.req("GET","/v1/memories","guest").json(),[])
        self.assertEqual(self.req("GET","/v1/tasks","guest").json(),[])
        self.assertEqual(self.req("DELETE","/v1/memories/"+p["id"],"guest").status_code,404)
        self.assertEqual(self.req("GET","/v1/usage","guest").status_code,403)
        self.assertEqual(self.req("GET","/v1/home","shared").status_code,403)
        self.assertEqual(self.req("GET","/v1/status","shared").json()["admin"],False)
        self.assertEqual(self.req("POST","/v1/home/command","shared",{"entity":"light.living_room","action":"on"}).status_code,403)
        self.assertEqual(self.req("POST","/v1/chat","shared",{"text":"תדליק את האור בסלון"}).json()["provider"],"local")
        self.assertEqual(self.home.read("light.living_room"),"off")

    def test_shopping_profile_crud_and_dedup(self):
        self.assertEqual(self.client.get("/v1/shopping").status_code,401)
        result=self.req("POST","/v1/chat",body={"text":"תוסיף חלב לרשימת הקניות"}).json()
        self.assertEqual(result["provider"],"local")
        self.assertIn("חלב",result["text"])
        items=self.req("GET","/v1/shopping").json()
        self.assertEqual(len(items),1)
        item=items[0];path="/v1/shopping/"+item["id"]
        self.assertEqual(State(self.path).shopping(),items)
        self.assertEqual(self.req("GET","/v1/shopping","guest").json(),[])
        self.assertEqual(self.req("PATCH",path,"guest",{"done":True}).status_code,404)
        self.assertEqual(self.req("DELETE",path,"guest").status_code,404)
        self.assertEqual(self.req("PATCH",path,body={"done":True}).status_code,200)
        self.assertTrue(self.state.shopping()[0]["done"])
        self.assertIn("ריקה",self.req("POST","/v1/chat",body={"text":"מה ברשימת הקניות"}).json()["text"])
        self.assertEqual(self.req("POST","/v1/shopping",body={"text":"  חלב  "}).json()["id"],item["id"])
        self.assertFalse(self.state.shopping()[0]["done"])
        self.assertEqual(self.req("POST","/v1/shopping",body={"text":"   "}).status_code,422)
        self.assertEqual(self.req("POST","/v1/chat",body={"text":"סמן שקניתי חלב"}).json()["provider"],"local")
        self.assertTrue(self.state.shopping()[0]["done"])
        self.assertEqual(self.req("DELETE",path).status_code,200)
        self.assertEqual(self.state.shopping(),[])

    def test_confirmation_bound_to_profile(self):
        r=self.req("POST","/v1/home/command","owner",{"entity":"switch.heater","action":"on"}).json()
        self.assertEqual(self.req("POST","/v1/home/confirm","guest",{"confirmation":r["confirmation"]}).status_code,422)
        self.assertEqual(self.req("POST","/v1/home/confirm","owner",{"confirmation":r["confirmation"]}).json()["status"],"verified")

    def test_preference_and_learning_opt_in(self):
        self.assertEqual(self.req("PUT","/v1/preferences","guest",{"tone":"brief","learning":True}).status_code,200)
        self.assertEqual(self.req("GET","/v1/preferences","owner").json(),{"tone":"warm","learning":False})
        r=self.req("POST","/v1/chat","guest",{"text":"אני אוהב קפה"}).json()
        self.assertIn("תזכור",r["text"])
        self.assertEqual(self.req("GET","/v1/memories","guest").json(),[])
        self.req("POST","/v1/chat","guest",{"text":"תזכור שאני אוהב קפה"})
        self.assertEqual(len(self.req("GET","/v1/memories","guest").json()),1)
        self.assertEqual(self.req("GET","/v1/memories","owner").json(),[])

    def test_notification_persistence_dedup_and_isolation(self):
        guest=self.profiles.items[1]
        r=guest.state.add_reminder("private guest note",datetime.now(timezone.utc)+timedelta(minutes=1))
        guest.state.execute("UPDATE reminders SET due=? WHERE id=?",((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(),r["id"]))
        n=Notifications(self.profiles,self.home);n.tick();n.tick()
        self.assertEqual(len(n.list(guest)),1)
        self.assertEqual(n.list(self.profiles.items[0]),[])
        self.assertTrue(n.dismiss(guest,n.list(guest)[0]["id"]))
        n.tick();self.assertEqual(n.list(guest),[])

    def test_ha_notification_has_no_private_text(self):
        r=self.state.add_reminder("private reminder",datetime.now(timezone.utc)+timedelta(minutes=1))
        self.state.execute("UPDATE reminders SET due=? WHERE id=?",((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(),r["id"]))
        calls=[]
        def handler(req):
            calls.append(req);return httpx.Response(200,json=[])
        h=Home(self.state,[Device("light.test","test","off",(),True)],httpx.Client(transport=httpx.MockTransport(handler)),"https://ha.test","token")
        n=Notifications(self.profiles,h,True);n.tick();n.tick()
        self.assertEqual(len(calls),1)
        self.assertNotIn(b"private reminder",calls[0].content)
        self.assertIn(b"notification_id",calls[0].content)

    def test_gemini_and_cloudflare_requests(self):
        seen=[]
        def handler(req):
            seen.append(req)
            if "googleapis" in req.url.host:
                return httpx.Response(200,json={"candidates":[{"content":{"parts":[{"text":"secret thinking","thought":True},{"text":"שלום"}]}}],"usageMetadata":{"promptTokenCount":20,"candidatesTokenCount":3}})
            return httpx.Response(200,json={"choices":[{"message":{"content":"hi"}}],"usage":{"prompt_tokens":3,"completion_tokens":1}})
        c=httpx.Client(transport=httpx.MockTransport(handler))
        g=cloud_provider("gemini","gemini-2.5-flash","key",2,True,c)
        cf=cloud_provider("cloudflare","@cf/openai/gpt-oss-20b","key",2,True,c,account_id="a"*32)
        self.assertEqual(Router([g],self.router.usage).ask("hello").text,"שלום")
        self.assertEqual(Router([cf],self.router.usage).ask("hello").text,"hi")
        self.assertEqual(seen[0].headers["x-goog-api-key"],"key")
        self.assertNotIn("key",str(seen[0].url))
        self.assertIn("/accounts/"+"a"*32,str(seen[1].url))
        with self.assertRaises(ValueError): cloud_provider("cloudflare","paid/model","key",4,True,c,account_id="a"*32)

    def test_research_mock_does_not_execute_markup(self):
        def handler(req):
            return httpx.Response(200,json={"query":{"search":[{"title":"Test","snippet":"<b>safe</b>"}]}})
        r=Research(True,httpx.Client(transport=httpx.MockTransport(handler))).search("test")
        self.assertEqual(r["sources"][0]["snippet"],"safe")
        self.assertEqual(r["sources"][0]["url"],"https://he.wikipedia.org/wiki/Test")
        self.assertEqual(Research().search("test")["sources"],[])

    def test_web_search_filters_untrusted_urls(self):
        from foundation.research import WebResearch
        def handler(req):
            return httpx.Response(200,json={"results":[{"title":"bad","url":"javascript:alert(1)"},{"title":"Good","url":"https://example.org/article","content":"<b>excerpt</b>"}]})
        w=WebResearch("https://search.test",client=httpx.Client(transport=httpx.MockTransport(handler)))
        result=w.search("test")
        self.assertEqual(len(result["sources"]),1)
        self.assertIn("לא מידע שאומת",result["text"])
