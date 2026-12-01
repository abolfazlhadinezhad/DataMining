"""Desktop/mobile Chrome QA on a separate catalog referencing the CDC source."""

import io
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from playwright.sync_api import expect, sync_playwright

from src.storage.catalog import DatasetCatalogService


def main():
    output = PROJECT_ROOT / "reports/phase6"
    output.mkdir(parents=True, exist_ok=True)
    screenshots = PROJECT_ROOT / "docs/screenshots"
    home = output / "browser-library"
    catalog = DatasetCatalogService(home, PROJECT_ROOT / "data/processed/nhanes_adults.csv")
    record = catalog.ensure_builtin()
    assert record is not None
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
                context = browser.new_context(viewport={"width": 1440, "height": 1100}, device_scale_factor=1)
                page = context.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))

                def select_source(p):
                    p.goto(f"http://127.0.0.1:{port}/Feature_Engineering")
                    p.get_by_role("heading", name="مهندسی و انتخاب ویژگی", exact=True).wait_for(timeout=45000)
                    p.get_by_test_id("stSelectbox").filter(has_text="انتخاب دیتاست از کتابخانه").locator('[role="combobox"]').click()
                    p.get_by_role("option").filter(has_text=record["name"]).click()
                    p.get_by_role("button", name="تولید و ذخیرهٔ مجموعهٔ A", exact=True).wait_for()

                select_source(page)
                for name, columns in [("A", 6), ("B", 10)]:
                    page.get_by_role("button", name=f"تولید و ذخیرهٔ مجموعهٔ {name}", exact=True).click()
                    button = page.get_by_role("button", name=f"دریافت CSV مجموعهٔ {name}", exact=True)
                    button.wait_for(timeout=45000)
                    with page.expect_download() as download:
                        button.click()
                    path = output / f"browser-{name}.csv"
                    download.value.save_as(str(path))
                    frame = pd.read_csv(path)
                    assert frame.shape == (5857, columns)
                    assert frame.avg_systolic.notna().all()
                    checks[f"download_{name}_shape"] = list(frame.shape)
                # Capture aggregate views only; participant-level preview is lower down.
                page.get_by_role("heading", name="مهندسی و انتخاب ویژگی", exact=True).evaluate("e => e.scrollIntoView({block:'start'})")
                page.evaluate("document.fonts.ready")
                page.mouse.move(5, 5)
                page.screenshot(path=str(screenshots / "phase6-desktop.png"))
                page.get_by_role("heading", name="بررسی ویژگی‌ها", exact=True).evaluate("e => e.scrollIntoView({block:'start'})")
                page.screenshot(path=str(screenshots / "phase6-inspection.png"))
                page.get_by_text("همبستگی اکتشافی متغیرهای پیوسته", exact=True).scroll_into_view_if_needed()
                page.locator('[data-testid="stPlotlyChart"]').wait_for()
                page.locator('[data-testid="stPlotlyChart"]').scroll_into_view_if_needed()
                page.screenshot(path=str(screenshots / "phase6-correlation.png"))
                checks["desktop"] = page.evaluate("""() => ({
                    headingFont: getComputedStyle(document.querySelector('h1')).fontFamily,
                    direction: getComputedStyle(document.querySelector('[data-testid="stMainBlockContainer"]')).direction,
                    fontsReady: document.fonts.check('16px IRANSansX'),
                    noPageOverflow: document.documentElement.scrollWidth <= window.innerWidth,
                    exceptions: document.querySelectorAll('[data-testid="stException"]').length
                })""")
                # A fresh mobile session deliberately selects a source; all runs persist.
                mobile = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1, is_mobile=True, has_touch=True)
                p = mobile.new_page()
                p.on("pageerror", lambda error: errors.append(str(error)))
                select_source(p)
                p.get_by_text("استفاده از نسبت دور کمر به قد به‌جای دور کمر (اختیاری)", exact=True).click()
                p.get_by_role("button", name="تولید و ذخیرهٔ مجموعهٔ B", exact=True).click()
                selection = p.get_by_test_id("stSelectbox").filter(has_text="انتخاب مجموعهٔ تولیدشده").locator('[role="combobox"]')
                expect(selection).to_have_value(re.compile("نسبت دور کمر به قد"), timeout=45000)
                p.get_by_role("button", name="دریافت CSV مجموعهٔ B", exact=True).wait_for(timeout=45000)
                p.evaluate("document.fonts.ready")
                p.mouse.move(5, 5)
                p.get_by_role("heading", name="مهندسی و انتخاب ویژگی", exact=True).evaluate("e => e.scrollIntoView({block:'start'})")
                p.screenshot(path=str(screenshots / "phase6-mobile.png"))
                p.get_by_role("heading", name="مقایسهٔ پیش و پس از انتخاب ویژگی", exact=True).evaluate("e => e.scrollIntoView({block:'start'})")
                p.screenshot(path=str(screenshots / "phase6-mobile-result.png"))
                with p.expect_download() as download:
                    p.get_by_role("button", name="دریافت ویژگی‌ها؛ فقط X", exact=True).click()
                path = output / "browser-mobile-X.csv"
                download.value.save_as(str(path))
                X = pd.read_csv(path)
                assert X.shape == (5857, 8)
                assert "waist_to_height_ratio" in X and "BMXWAIST" not in X
                assert "SEQN" not in X and "avg_systolic" not in X
                checks["mobile"] = p.evaluate("""() => ({
                    headingFont: getComputedStyle(document.querySelector('h1')).fontFamily,
                    direction: getComputedStyle(document.querySelector('[data-testid="stMainBlockContainer"]')).direction,
                    fontsReady: document.fonts.check('16px IRANSansX'),
                    noPageOverflow: document.documentElement.scrollWidth <= window.innerWidth,
                    exceptions: document.querySelectorAll('[data-testid="stException"]').length
                })""")
                checks["mobile_ratio_X_shape"] = list(X.shape)
                for size in ("desktop", "mobile"):
                    assert checks[size]["direction"] == "rtl"
                    assert checks[size]["fontsReady"] and "IRANSansX" in checks[size]["headingFont"]
                    assert checks[size]["noPageOverflow"] and checks[size]["exceptions"] == 0
                assert not errors
                checks["page_errors"] = errors
                checks["source"] = "Original CDC NHANES, isolated QA catalog; screenshots show aggregate views"
                checks["viewport_sizes"] = {"desktop": [1440, 1100], "mobile": [390, 844]}
                mobile.close()
                context.close()
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=15)
    (output / "browser-verification.json").write_text(json.dumps(checks, indent=2), encoding="utf-8")
    print(json.dumps(checks, indent=2))


if __name__ == "__main__":
    main()
