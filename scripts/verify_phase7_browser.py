"""Representative desktop/mobile QA using isolated storage and approved inputs."""

import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from playwright.sync_api import expect, sync_playwright

from src.storage import get_catalog
from src.storage.catalog import DatasetCatalogService
from src.storage.features import FeatureRunService
from src.storage.preparation import PreparationService


def main():
    output = PROJECT_ROOT / "reports/phase7"
    output.mkdir(parents=True, exist_ok=True)
    screenshots = PROJECT_ROOT / "docs/screenshots"
    home = output / "browser-library"
    original_catalog = get_catalog()
    record = original_catalog.ensure_builtin()
    if record is None:
        raise RuntimeError("Missing original source")
    catalog = DatasetCatalogService(home, original_catalog.nhanes_path)
    catalog.ensure_builtin()
    for name in ["A", "B"]:
        run = PreparationService(original_catalog).eligible_features(record["id"], name)[0]
        source = FeatureRunService(original_catalog).path(record["id"], run["id"])
        destination = FeatureRunService(catalog).path(record["id"], run["id"])
        if not destination.exists():
            shutil.copytree(source, destination)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    environment = {**os.environ, "BP_DATA_HOME": str(home), "PYTHONIOENCODING": "utf-8"}
    command = [sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless=true",
               "--server.address=127.0.0.1", f"--server.port={port}"]
    checks, errors = {}, []
    with (output / "browser-server.log").open("w", encoding="utf-8") as log:
        server = subprocess.Popen(command, cwd=PROJECT_ROOT, env=environment, stdout=log, stderr=subprocess.STDOUT,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            for _ in range(80):
                try:
                    if urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=1).status == 200:
                        break
                except OSError:
                    time.sleep(.25)
            else:
                raise RuntimeError("Streamlit did not start")
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="chrome", headless=True)
                desktop = browser.new_context(viewport={"width": 1440, "height": 1100})
                page = desktop.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))

                def select_source(p):
                    p.goto(f"http://127.0.0.1:{port}/Preprocessing_Pipeline")
                    p.get_by_role("heading", name="تقسیم داده و پیش‌پردازش", exact=True).wait_for(timeout=45000)
                    p.get_by_test_id("stSelectbox").filter(has_text="انتخاب منبع از کتابخانه").locator('[role="combobox"]').click()
                    p.get_by_role("option").filter(has_text=record["name"]).click()
                    p.get_by_role("button", name="تولید پایپ‌لاین و ذخیرهٔ آماده‌سازی", exact=True).wait_for()

                def generate(p, name):
                    p.get_by_role("button", name="تولید پایپ‌لاین و ذخیرهٔ آماده‌سازی", exact=True).click()
                    history = p.get_by_test_id("stSelectbox").filter(has_text="انتخاب اجرای آماده‌سازی").locator('[role="combobox"]')
                    expect(history).to_have_value(re.compile("^" + name + " ·"), timeout=45000)
                    p.get_by_role("heading", name="نتیجهٔ تقسیم و پیش‌پردازش", exact=True).wait_for()
                    p.get_by_role("button", name="دریافت ویژگی‌های آموزش", exact=True).wait_for()

                def visual_checks(p):
                    return p.evaluate("""() => ({
                        font: getComputedStyle(document.querySelector('h1')).fontFamily,
                        direction: getComputedStyle(document.querySelector('[data-testid="stMainBlockContainer"]')).direction,
                        fontsReady: document.fonts.check('16px IRANSansX'),
                        noPageOverflow: document.documentElement.scrollWidth <= innerWidth,
                        exceptions: document.querySelectorAll('[data-testid="stException"]').length
                    })""")

                select_source(page)
                generate(page, "A")
                with page.expect_download() as download:
                    page.get_by_role("button", name="دریافت ویژگی‌های آموزش", exact=True).click()
                path = output / "browser-A-train.csv"
                download.value.save_as(str(path))
                checks["A_train_shape"] = list(pd.read_csv(path).shape)
                assert checks["A_train_shape"] == [4653, 6]
                page.evaluate("document.fonts.ready")
                page.get_by_role("heading", name="تقسیم داده و پیش‌پردازش", exact=True).evaluate("e => e.scrollIntoView({block:'start'})")
                page.mouse.move(5, 5)
                page.screenshot(path=str(screenshots / "phase7-desktop.png"))
                page.get_by_role("heading", name="نتیجهٔ تقسیم و پیش‌پردازش", exact=True).evaluate("e => e.scrollIntoView({block:'start'})")
                page.screenshot(path=str(screenshots / "phase7-split.png"))
                page.get_by_role("heading", name="گمشدگی پیش و پس از تبدیل", exact=True).evaluate("e => e.scrollIntoView({block:'start'})")
                page.screenshot(path=str(screenshots / "phase7-preprocessing.png"))
                checks["desktop"] = visual_checks(page)
                mobile = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
                p = mobile.new_page()
                p.on("pageerror", lambda error: errors.append(str(error)))
                select_source(p)
                p.get_by_test_id("stSelectbox").filter(has_text="مجموعهٔ ویژگی").locator('[role="combobox"]').click()
                p.get_by_role("option", name="مجموعهٔ B", exact=True).click()
                generate(p, "B")
                with p.expect_download() as download:
                    p.get_by_role("button", name="دریافت ویژگی‌های آزمون", exact=True).click()
                path = output / "browser-B-test.csv"
                download.value.save_as(str(path))
                checks["B_test_shape"] = list(pd.read_csv(path).shape)
                assert checks["B_test_shape"] == [1204, 24]
                p.evaluate("document.fonts.ready")
                p.get_by_role("heading", name="نتیجهٔ تقسیم و پیش‌پردازش", exact=True).evaluate("e => e.scrollIntoView({block:'start'})")
                p.locator('[data-testid="stMain"]').evaluate("e => e.scrollTop -= 70")
                p.mouse.move(5, 5)
                p.screenshot(path=str(screenshots / "phase7-mobile.png"))
                checks["mobile"] = visual_checks(p)
                for size in ["desktop", "mobile"]:
                    assert checks[size]["direction"] == "rtl"
                    assert checks[size]["fontsReady"] and "IRANSansX" in checks[size]["font"]
                    assert checks[size]["noPageOverflow"] and checks[size]["exceptions"] == 0
                checks["page_errors"] = errors
                assert not errors
                checks["viewport_sizes"] = {"desktop": [1440, 1100], "mobile": [390, 844]}
                checks["source"] = "Approved Phase 6 NHANES A/B copied into isolated QA catalog; screenshots show aggregates"
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=15)
    (output / "browser-verification.json").write_text(json.dumps(checks, indent=2), encoding="utf-8")
    print(json.dumps(checks, indent=2))


if __name__ == "__main__":
    main()
