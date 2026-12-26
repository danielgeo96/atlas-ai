"""Optional CI browser smoke test on a local simulated server."""
import os
import subprocess
import tempfile
import time
import urllib.request
from playwright.sync_api import sync_playwright, expect


def main():
    with tempfile.TemporaryDirectory() as d:
        env={**os.environ,"ATLAS_TOKEN":"x"*40,"ATLAS_DB":d+"/state.db","ATLAS_LIVE_PROVIDERS":"","ATLAS_HA_ENABLED":"no","GROQ_FREE_ONLY_CONFIRMED":"no","AZURE_F0_CONFIRMED":"no"}
        proc=subprocess.Popen(["python","-m","uvicorn","foundation.api:create_app","--factory","--host","127.0.0.1","--port","18888"],env=env)
        try:
            for _ in range(50):
                try:
                    urllib.request.urlopen("http://127.0.0.1:18888/health",timeout=1).close()
                    break
                except OSError:
                    time.sleep(.2)
            else:
                raise RuntimeError("Server startup failed")
            with sync_playwright() as p:
                b=p.chromium.launch(headless=True,executable_path=os.environ.get("ATLAS_CHROMIUM_PATH") or None)
                page=b.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
                errors=[]
                page.on("pageerror",lambda e: errors.append(str(e)))
                page.goto("http://127.0.0.1:18888/")
                page.locator("#token").fill("x"*40)
                page.locator("#connect").click()
                page.locator("#devices").get_by_text("אור בסלון",exact=False).wait_for(timeout=10000)
                page.locator("#message").fill("תדליק את התאורה בסלון")
                page.locator("#send").click()
                page.locator("#devices").get_by_text("אור בסלון · דולק",exact=True).wait_for(timeout=10000)
                page.locator("#message").fill("תוסיף משימה בדיקה")
                page.locator("#send").click()
                page.locator("#tasks").get_by_text("בדיקה",exact=False).wait_for(timeout=10000)
                page.locator("#message").fill("תוסיף חלב לרשימת הקניות")
                page.locator("#send").click()
                page.locator("#shopping").get_by_text("חלב",exact=True).wait_for(timeout=10000)
                page.locator("#shopping").get_by_role("button",name="נקנה").click()
                page.locator("#shopping").get_by_text("✓ חלב",exact=True).wait_for(timeout=10000)
                assert page.locator("#calendarCard").is_hidden()
                page.locator("#message").fill("שים טיימר ל-5 דקות בשם תה")
                page.locator("#send").click()
                page.locator("#reminders").get_by_text("טיימר: תה",exact=False).wait_for(timeout=10000)
                page.locator("#clearContext").click()
                expect(page.locator("#chat")).to_be_empty(timeout=10000)
                page.locator("#memoryLabel").fill("פרט")
                page.locator("#memoryText").fill("בדיקה")
                page.locator("#addMemory").click()
                page.locator("#memories").get_by_text("פרט: בדיקה").wait_for(timeout=10000)
                assert not errors,errors
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                b.close()
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__=="__main__": main()
