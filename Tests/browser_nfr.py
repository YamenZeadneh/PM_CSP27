"""Browser/reflow and axe-core checks on actual app pages with synthetic sessions.

Chromium and WebKit are engine proxies, not evidence of branded Chrome/Safari.
Use official browser channels or real devices for the final acceptance matrix.
"""
import base64
import json
import os
import time
from pathlib import Path

from itsdangerous import TimestampSigner
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8000"
AXE = str(Path("node_modules/axe-core/axe.min.js").resolve())

def cookie(email):
    payload = base64.b64encode(json.dumps({"email":email,"expires":int(time.time())+1800}).encode())
    return TimestampSigner(os.environ["SESSION_SECRET"]).sign(payload).decode()

def scan(page, title, failures):
    if not page.evaluate('Boolean(window.axe)'):
        page.add_script_tag(path=AXE)
    result = page.evaluate("""async () => await axe.run(document, {
      runOnly: {type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}
    })""")
    for v in result["violations"]:
        failures.append(f"{title}: {v['id']} {v['impact']} {len(v['nodes'])} nodes")
    if page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1"):
        failures.append(f"{title}: horizontal document overflow")
    print(title, "axe violations:", len(result["violations"]))

def run():
    failures = []
    with sync_playwright() as p:
        for name, engine, channel in [("Chrome",p.chromium,"chrome"),("Edge",p.chromium,"msedge"),
                                      ("Firefox",p.firefox,None),("WebKit (not Safari)",p.webkit,None)]:
            kwargs = {"headless":True}
            if channel: kwargs["channel"] = channel
            with engine.launch(**kwargs) as browser:
                print(name, browser.version)
                for width in (360, 1280):
                    for role, email in [("customer","student1@uni.edu"),("kitchen","kitchen@uni.edu"),
                                         ("cashier","cashier@uni.edu"),("manager","manager@uni.edu"),("admin","admin@uni.edu")]:
                        ctx=browser.new_context(viewport={"width":width,"height":800}, bypass_csp=True) # audit tool injection only
                        ctx.add_cookies([{"name":"cq_session","value":cookie(email),"url":BASE}])
                        page=ctx.new_page()
                        page.on("pageerror",lambda err: failures.append(f"{name}/{width}/{role}: {err}"))
                        page.goto(BASE + ("/index.html" if role=="customer" else "/staff.html"))
                        page.locator("#app").wait_for(state="visible")
                        if role=="customer": page.locator("#menuBox .dish").first.wait_for()
                        elif role=="manager": page.locator("#stockBox .card").first.wait_for()
                        elif role=="kitchen": page.locator("#withdrawBox").wait_for()
                        scan(page,f"{name}/{width}/{role}",failures)
                        if role=="customer":
                            for tab in ("mine","wallet"):
                                page.locator("#t-"+tab).click()
                                page.locator("#tab-"+tab).wait_for(state="visible")
                                scan(page,f"{name}/{width}/{tab}",failures)
                        ctx.close()
    if failures:
        print("\n".join(failures))
        raise SystemExit(1)
    print("Automated browser and WCAG-tagged axe checks passed. Manual WCAG and actual Safari still required.")

if __name__ == "__main__":
    run()
