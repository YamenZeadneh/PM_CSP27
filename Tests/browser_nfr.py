"""Audit the five CafeQuick demo roles on a disposable local deployment.

Set CAFEQUICK_DEMO_MENU=1 on the server. Install Playwright's Firefox and
WebKit, branded Chrome and Edge, and npm's axe-core before running.
"""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

BASE = os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
AXE = Path(os.getenv("AXE_SCRIPT", "node_modules/axe-core/axe.min.js")).resolve()
ROLES = {
    "customer": ("student1", "#menuBox .dish"),
    "kitchen": ("kitchen", "#withdrawBox button"),
    "cashier": ("cashier", "#tab-cashier form"),
    "manager": ("manager", "#stockBox .card"),
    "admin": ("admin", "#auditBox table, #auditBox p"),
}


def scan(page, label, failures):
    if not page.evaluate("Boolean(window.axe)"):
        page.add_script_tag(path=str(AXE))
    findings = page.evaluate("""async () => (await axe.run(document, {
        runOnly: {type: 'tag', values: ['wcag2a','wcag2aa','wcag21a','wcag21aa']}
    })).violations.map(v => ({id: v.id, nodes: v.nodes.map(n => n.target)}))""")
    for finding in findings:
        failures.append(f"{label}: {finding}")
    if page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1"):
        failures.append(f"{label}: horizontal overflow")
    print(label, "axe violations:", len(findings), flush=True)


def check_role(browser, name, role, width, failures):
    account, ready_selector = ROLES[role]
    # axe injects its instrumentation into this disposable browser context.
    with browser.new_context(viewport={"width": width, "height": 850}, bypass_csp=True) as context:
        page = context.new_page()
        label = f"{name}/{width}/{role}"
        page.on("pageerror", lambda error: failures.append(f"{label}: {error}"))
        page.goto(BASE + ("/index.html" if role == "customer" else "/staff.html"))
        login = page.locator("#demoLogin")
        expect(login).to_be_visible()
        if role == "customer":
            page.keyboard.press("Tab")
            expect(page.locator("#skip")).to_be_focused()
            page.keyboard.press("Enter")
            expect(page.locator("#auth")).to_be_focused()
            scan(page, f"{label}/sign-in", failures)
        login.get_by_label("Email").fill(f"{account}@uni.edu")
        login.get_by_label("Password").fill("CafeQuick-Demo-Only-2026!")
        login.get_by_label("Password").press("Enter")
        expect(page.locator(ready_selector).first).to_be_visible()
        if role == "customer":
            button = page.locator('[data-action="add-item"]').first
            button.press("Enter")
            expect(page.locator("#lines .qty")).to_have_value("1")
        scan(page, label, failures)
        if role == "customer":
            tab = page.get_by_role("tab", selected=True)
            for tab_id, content in (("mine", "#mineBox > *"), ("wallet", "#walletBox > *")):
                tab.press("ArrowRight")
                expect(page.locator("#t-" + tab_id)).to_be_focused()
                expect(page.locator(content).first).to_be_visible()
                scan(page, f"{label}/{tab_id}", failures)
            tab.press("Home")
            expect(page.locator("#t-order")).to_be_focused()
            page.goto(BASE + "/privacy.html")
            scan(page, f"{label}/privacy", failures)


def run():
    if urlsplit(BASE).hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Run this demo-account audit against a local test server.")
    failures = []
    with sync_playwright() as p:
        for name, engine, channel in (
            ("Chrome", p.chromium, "chrome"), ("Edge", p.chromium, "msedge"),
            ("Firefox", p.firefox, None), ("WebKit", p.webkit, None),
        ):
            with engine.launch(channel=channel, headless=True) as browser:
                print(name, browser.version, flush=True)
                for width in (320, 360, 1280):
                    for role in ROLES:
                        check_role(browser, name, role, width, failures)
    if failures:
        raise SystemExit("\n".join(failures))
    print("Browser, keyboard, reflow and axe checks passed.")


if __name__ == "__main__":
    run()
