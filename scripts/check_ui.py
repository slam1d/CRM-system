"""Read-only smoke check in Chromium. Requires playwright and a running dev server."""

import os
import shutil
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent.parent
OUT = BASE / "data/screenshots"
OUT.mkdir(parents=True, exist_ok=True)
BASE_URL = os.getenv("CRM_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.getenv("CHROMIUM_PATH") or shutil.which("chromium"),
        headless=True,
        args=["--no-sandbox"],
    )
    errors = []
    for role, heading in [
        ("manager", "Мой рабочий день"),
        ("leader", "Решения на сегодня"),
        ("coordinator", "Проекты под контролем"),
        ("admin", "Решения на сегодня"),
    ]:
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(BASE_URL + "/login")
        page.locator("input[name=email]").fill(role + "@example.test")
        page.locator("input[name=password]").fill("Demo" + role.capitalize() + "2026!")
        page.get_by_role("button", name="Войти", exact=True).click()
        page.wait_for_url("**/workspace")
        assert page.get_by_role("heading", name=heading, exact=True).is_visible()
        assert page.locator(".sidebar").is_visible()
        page.screenshot(path=str(OUT / f"{role}-desktop.png"), full_page=True)
        if role == "manager":
            page.goto(BASE_URL + "/deals")
            page.screenshot(path=str(OUT / "deals-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 375, "height": 812})
            page.goto(BASE_URL + "/deals/1")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.screenshot(path=str(OUT / "deal-mobile.png"), full_page=True)
            page.get_by_role("button", name="Меню", exact=True).click()
            assert page.locator("#navigation").is_visible()
        if role == "coordinator":
            page.goto(BASE_URL + "/projects")
            link = page.locator('a[href^="/projects/"]').first
            if link.count():
                link.click()
                assert page.get_by_role("heading", name="Задачи проекта", exact=True).is_visible()
        context.close()
    browser.close()
    assert not errors, errors
    print("Browser checks passed: four roles, deals, project, mobile 375px, no JavaScript errors.")
