"""Capture authenticated UI evidence and local response timings without changing business data."""

import json
import os
import shutil
import statistics
import time
from datetime import date
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs/screenshots"
OUT.mkdir(parents=True, exist_ok=True)
BASE_URL = os.getenv("CRM_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.getenv("CHROMIUM_PATH") or shutil.which("chromium"),
        headless=True,
        args=["--no-sandbox"],
    )
    errors = []
    timings = {}
    for role, paths in {
        "manager": {
            "manager": "/workspace",
            "companies": "/companies",
            "company": "/companies/1",
            "leads": "/leads",
            "tasks": "/tasks",
            "deal": "/deals/1",
            "print": "/deals/1/print/1",
        },
        "leader": {"leader": "/workspace", "analytics": "/analytics"},
        "coordinator": {"coordinator": "/workspace", "project": "/projects/1"},
        "admin": {"staff": "/staff", "settings": "/settings", "audit": "/audit"},
    }.items():
        context = browser.new_context(
            viewport={"width": 1366, "height": 900}, device_scale_factor=1
        )
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(BASE_URL + "/login")
        if role == "manager":
            page.screenshot(path=str(OUT / "login.png"))
        page.locator("[name=email]").fill(role + "@example.test")
        page.locator("[name=password]").fill("Demo" + role.capitalize() + "2026!")
        page.get_by_role("button", name="Войти", exact=True).click()
        page.wait_for_url("**/workspace")
        for name, path in paths.items():
            response = page.goto(BASE_URL + path)
            assert response.status == 200, (path, response.status)
            page.screenshot(path=str(OUT / (name + ".png")))
        if role == "manager":
            page.goto(BASE_URL + "/companies/new")
            page.locator("[name=name]").fill("Несохранённая компания")
            page.locator("[name=contact]").fill("Контакт")
            page.locator("[name=email]").fill("incorrect")
            page.get_by_role("button", name="Сохранить", exact=True).click()
            page.locator(".field-error").first.wait_for()
            assert page.locator("[name=name]").input_value() == "Несохранённая компания"
            page.screenshot(path=str(OUT / "validation.png"))
            for path in ["/api/deals", "/api/projects", "/api/companies"]:
                samples = []
                for _ in range(30):
                    started = time.perf_counter()
                    response = context.request.get(BASE_URL + path)
                    assert response.status == 200
                    samples.append((time.perf_counter() - started) * 1000)
                timings[path] = {
                    "samples": 30,
                    "mean_ms": round(statistics.mean(samples), 2),
                    "p95_ms": round(sorted(samples)[28], 2),
                }
            page.set_viewport_size({"width": 375, "height": 812})
            for name, path in [
                ("mobile-tasks", "/tasks"),
                ("mobile-deal", "/deals/1"),
                ("mobile-company", "/companies/1"),
            ]:
                page.goto(BASE_URL + path)
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (
                    name
                )
                page.screenshot(path=str(OUT / (name + ".png")))
        context.close()
    browser.close()
    assert not errors, errors
    (ROOT / "docs/evidence").mkdir(parents=True, exist_ok=True)
    (ROOT / "docs/evidence/performance.json").write_text(
        json.dumps(
            {
                "date": date.today().isoformat(),
                "environment": "Локальный сервер Django и PostgreSQL. Один авторизованный клиент выполняет 30 последовательных запросов к каждому ресурсу.",
                "results": timings,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (ROOT / "docs/evidence/browser.txt").write_text(
        f"{date.today().isoformat()}: Chromium checks passed. Four roles; company, leads, tasks, analytics, project, settings, audit, printable proposal; AJAX validation preserves input; mobile 375px has no horizontal page overflow; no JavaScript exceptions.\n",
        encoding="utf-8",
    )
    print(timings)
