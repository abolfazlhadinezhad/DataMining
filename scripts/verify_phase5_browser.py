"""Local Chrome screenshots using an isolated, explicitly synthetic QA dataset."""

import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from playwright.sync_api import sync_playwright

from src.data.dataset_session import set_dataset
from src.data.dataset_validation import validate_mapping
from src.storage.active import ActiveDatasetService
from src.storage.catalog import DatasetCatalogService


def main():
    output = PROJECT_ROOT / "reports/phase5"
    screenshots = PROJECT_ROOT / "docs/screenshots"
    home = output / "browser-library"
    output.mkdir(parents=True, exist_ok=True)
    screenshots.mkdir(parents=True, exist_ok=True)
    catalog = DatasetCatalogService(home, PROJECT_ROOT / "data/processed/nhanes_adults.csv")
    raw = b"id,sbp,dbp,category,BPQ030,BPQ150,unmapped\n001,120,80,A,1,2,keep\n001,120,80,A,1,2,keep\n002,130,85,B,2,,keep\n003,140,90,,7,,keep\n004,125,81,refused,9,,keep\n005,,88,unknown,,,keep\n006,1000,90,not applicable,1,1,keep\n"
    frame = pd.read_csv(io.BytesIO(raw), dtype={"id": object}, keep_default_na=False, na_values=[""])
    state = {}
    set_dataset(state, frame, name="SOFTWARE TEST ONLY", source="Synthetic software fixture; not research data", token="phase5-browser", original_bytes=raw, original_filename="SOFTWARE_TEST_ONLY.csv")
    current = state["dataset_current"]
    current["confirmed_mapping"] = current["mapping"].copy()
    current["canonical"] = validate_mapping(frame, current["mapping"]).canonical
    record = catalog.save(current, "SOFTWARE TEST ONLY")
    ActiveDatasetService(catalog).activate(record["id"], {})
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    environment = {**os.environ, "BP_DATA_HOME": str(home), "PYTHONIOENCODING": "utf-8"}
    log = (output / "browser-server.log").open("w", encoding="utf-8")
    command = [sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless=true", "--server.address=127.0.0.1", f"--server.port={port}"]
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
            raise RuntimeError("Local Streamlit server did not start")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(viewport={"width": 1440, "height": 1100}, device_scale_factor=1)
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{port}/Data_Cleaning")
            title = page.get_by_role("heading", name="پاک‌سازی و آماده‌سازی داده‌ها", exact=True)
            title.wait_for(timeout=45000)
            page.get_by_role("button", name="اجرای پروفایل کیفیت", exact=True).click()
            page.get_by_role("tab", name="پروفایل ستون‌ها").wait_for()
            page.evaluate("document.fonts.ready")
            page.get_by_role("heading", name="بررسی کیفیت داده‌ها", exact=True).evaluate("e => e.scrollIntoView({block:'start'})")
            page.screenshot(path=str(screenshots / "phase5-desktop-before.png"), full_page=True)
            page.get_by_role("tab", name="تحلیل گمشدگی", exact=True).click()
            page.locator('[data-testid="stPlotlyChart"]').first.wait_for()
            page.locator('[data-testid="stPlotlyChart"]').first.scroll_into_view_if_needed()
            page.screenshot(path=str(screenshots / "phase5-missingness.png"), full_page=True)
            # Explicitly select one missing-data operation through native widgets.
            page.get_by_text("عملیات و ترتیب اجرا؛ ترتیب انتخاب حفظ می‌شود", exact=True).scroll_into_view_if_needed()
            order = page.get_by_test_id("stMultiSelect").filter(has_text="عملیات و ترتیب اجرا").locator('input')
            order.click()
            page.get_by_role("option", name="مقادیر گمشده", exact=True).click()
            page.keyboard.press("Escape")
            page.get_by_role("heading", name="مقادیر گمشده", exact=True).wait_for()
            page.get_by_test_id("stSelectbox").filter(has_text="راهبرد گمشدگی").locator('[role="combobox"]').click()
            page.get_by_role("option").filter(has_text="حذف ردیف دارای گمشدگی").click()
            columns = page.get_by_test_id("stMultiSelect").filter(has_text="ستون‌های عملیات گمشدگی").locator('input')
            columns.click()
            page.get_by_role("option", name="sbp", exact=True).click()
            page.keyboard.press("Escape")
            page.get_by_role("button", name="پیش‌نمایش تغییرات پیشنهادی", exact=True).click()
            page.get_by_role("button", name="اجرای خط لوله", exact=True).wait_for()
            page.get_by_role("heading", name="مقایسهٔ پیش و پس از عملیات پیشنهادی").wait_for()
            page.get_by_role("heading", name="مقایسهٔ پیش و پس از عملیات پیشنهادی").evaluate("e => e.scrollIntoView({block:'start'})")
            page.screenshot(path=str(screenshots / "phase5-desktop-after.png"), full_page=True)
            page.get_by_text("پیش‌نمایش و تعداد سلول‌ها و ردیف‌های درگیر را بررسی کردم و اجرای این پیکربندی را تأیید می‌کنم.", exact=True).click()
            page.get_by_role("button", name="اجرای خط لوله", exact=True).click()
            page.get_by_role("button", name="ذخیرهٔ اجرای پردازش به‌عنوان نسخهٔ مستقل", exact=True).click()
            page.get_by_text("اجرای مستقل ذخیره شد:", exact=False).wait_for()
            history = page.get_by_test_id("stSelectbox").filter(has_text="انتخاب اجرای پیشین").locator('[role="combobox"]')
            history.click()
            page.get_by_role("option").filter(has_text="پاک‌سازی پژوهشی").first.click()
            page.get_by_role("button", name="دریافت CSV پردازش‌شده", exact=True).wait_for()
            with page.expect_download() as download:
                page.get_by_role("button", name="دریافت CSV پردازش‌شده", exact=True).click()
            download.value.save_as(str(output / "browser-cleaned.csv"))
            downloaded = pd.read_csv(output / "browser-cleaned.csv")
            assert downloaded.shape == (6, 7)
            page.get_by_role("button", name="فعال‌سازی این نسخه برای تحلیل", exact=True).click()
            page.get_by_text("نسخهٔ پردازش فعال شد؛ شناسهٔ دیتاست اصلی حفظ شد.", exact=True).wait_for()
            checks = page.evaluate("""() => ({
                headingFont: getComputedStyle(document.querySelector('h1')).fontFamily,
                direction: getComputedStyle(document.querySelector('[data-testid="stMainBlockContainer"]')).direction,
                fontsReady: document.fonts.check('16px IRANSansX'),
                iconFonts: [...document.querySelectorAll('.material-symbols-rounded,[data-testid="stIconMaterial"]')].map(e=>getComputedStyle(e).fontFamily),
                exceptions: document.querySelectorAll('[data-testid="stException"]').length
            })""")
            assert "IRANSansX" in checks["headingFont"] and checks["fontsReady"]
            assert checks["direction"] == "rtl"
            assert checks["iconFonts"] and all("Material Symbols Rounded" in f for f in checks["iconFonts"])
            assert checks["exceptions"] == 0
            expected_run = catalog.repository.active_run_id()
            server.terminate()
            server.wait(timeout=15)
            server = subprocess.Popen(command, cwd=PROJECT_ROOT, env=environment, stdout=log, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            for _ in range(80):
                try:
                    if urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=1).status == 200:
                        break
                except OSError:
                    time.sleep(.25)
            else:
                raise RuntimeError("Streamlit restart failed")
            mobile = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1)
            mobile_page = mobile.new_page()
            mobile_page.goto(f"http://127.0.0.1:{port}/Data_Cleaning")
            mobile_page.get_by_role("heading", name="پاک‌سازی و آماده‌سازی داده‌ها", exact=True).wait_for()
            mobile_page.get_by_role("button", name="اجرای پروفایل کیفیت", exact=True).wait_for()
            mobile_page.get_by_text("نسخهٔ تحلیلی فعال: " + expected_run, exact=True).wait_for()
            checks["streamlit_restart_restored"] = True
            mobile_page.evaluate("document.fonts.ready")
            mobile_page.screenshot(path=str(screenshots / "phase5-mobile.png"), full_page=True)
            checks["mobileNoPageOverflow"] = mobile_page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            assert checks["mobileNoPageOverflow"]
            checks["console_errors"] = errors
            checks["downloaded_shape"] = list(downloaded.shape)
            checks["dataset"] = "Synthetic software test only; screenshots are not research results"
            checks["port"] = port
            assert not errors
            (output / "browser-verification.json").write_text(json.dumps(checks, indent=2), encoding="utf-8")
            print(json.dumps(checks, indent=2))
            mobile.close()
            context.close()
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=15)
        log.close()


if __name__ == "__main__":
    main()
