"""Verify the extended modeling page, then restart Streamlit and reload artifacts."""

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pandas as pd
from playwright.sync_api import expect, sync_playwright

from src.storage import get_catalog
from src.storage.catalog import DatasetCatalogService
from src.storage.features import FeatureRunService
from src.storage.modeling import ModelRunService
from src.storage.preparation import PreparationService


def main():
    output = PROJECT_ROOT / "reports/phase9"
    output.mkdir(parents=True, exist_ok=True)
    screenshots = PROJECT_ROOT / "docs/screenshots"
    original = get_catalog()
    record = original.ensure_builtin()
    if record is None:
        raise RuntimeError("Original NHANES dataset missing")
    home = output / "browser-library"
    catalog = DatasetCatalogService(home, original.nhanes_path)
    catalog.ensure_builtin()
    # Copy only the inputs and the already verified comparison; never alter them.
    evidence = json.loads((output / "reference-verification.json").read_text(encoding="utf-8"))
    run_id = evidence["run_id"]
    for reference in evidence["report"]["references"]:
        for cls, identifier in [(PreparationService, reference["preparation_id"]), (FeatureRunService, reference["feature_run_id"])]:
            source = cls(original).path(record["id"], identifier)
            destination = cls(catalog).path(record["id"], identifier)
            if not destination.exists():
                shutil.copytree(source, destination)
    destination = ModelRunService(catalog).path(record["id"], run_id)
    if not destination.exists():
        shutil.copytree(ModelRunService(original).path(record["id"], run_id), destination)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    environment = {**os.environ, "BP_DATA_HOME": str(home), "PYTHONIOENCODING": "utf-8"}
    command = [sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless=true",
               "--server.address=127.0.0.1", f"--server.port={port}"]
    checks, errors = {}, []
    with (output / "browser-server.log").open("w", encoding="utf-8") as log:
        def start_server():
            process = subprocess.Popen(command, cwd=PROJECT_ROOT, env=environment, stdout=log, stderr=subprocess.STDOUT,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            for _ in range(80):
                try:
                    if urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=1).status == 200:
                        return process
                except OSError:
                    time.sleep(.25)
            process.terminate()
            process.wait(timeout=15)
            raise RuntimeError("Streamlit did not start")

        server = start_server()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="chrome", headless=True)
                context = browser.new_context(viewport={"width": 1440, "height": 1100})
                page = context.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))

                def source_selection(p):
                    p.goto(f"http://127.0.0.1:{port}/Model_Training")
                    p.get_by_role("heading", name="آموزش مدل و ارزیابی اولیه", exact=True).wait_for(timeout=45000)
                    p.get_by_test_id("stSelectbox").filter(has_text="انتخاب منبع از کتابخانه").locator('[role="combobox"]').click()
                    p.get_by_role("option").filter(has_text=record["name"]).click()
                    p.get_by_role("heading", name="مقایسهٔ مدل‌ها", exact=True).wait_for(timeout=45000)

                def screenshot(p, heading, filename):
                    p.get_by_role("heading", name=heading, exact=True).evaluate("e => e.scrollIntoView({block:'start'})")
                    p.locator('[data-testid="stMain"]').evaluate("e => e.scrollTop -= 70")
                    p.mouse.move(5, 5)
                    p.screenshot(path=str(screenshots / filename))

                def visual_checks(p):
                    return p.evaluate("""() => ({
                        font: getComputedStyle(document.querySelector('h1')).fontFamily,
                        direction: getComputedStyle(document.querySelector('[data-testid="stMainBlockContainer"]')).direction,
                        fontsReady: document.fonts.check('16px IRANSansX'),
                        noPageOverflow: document.documentElement.scrollWidth <= innerWidth,
                        exceptions: document.querySelectorAll('[data-testid="stException"]').length
                    })""")

                source_selection(page)
                with page.expect_download() as download:
                    page.get_by_role("button", name="دریافت جدول معیارها", exact=True).click()
                path = output / "browser-metrics.csv"
                download.value.save_as(str(path))
                metrics = pd.read_csv(path)
                assert metrics.shape == (20, 6)
                assert set(metrics.model) == {"baseline", "linear", "ridge", "decision_tree", "random_forest"}
                checks["metrics_shape"] = list(metrics.shape)
                page.evaluate("document.fonts.ready")
                screenshot(page, "آموزش مدل و ارزیابی اولیه", "phase9-desktop.png")
                screenshot(page, "مقایسهٔ مدل‌ها", "phase9-comparison.png")
                selector = page.get_by_test_id("stSelectbox").filter(has_text="مدل برای نمودار و پیش‌نمایش").locator('[role="combobox"]')
                selector.click()
                selector.press("ArrowDown")
                page.get_by_role("option", name="B · جنگل تصادفی", exact=True).click()
                expect(selector).to_have_value("B · جنگل تصادفی")
                page.get_by_role("heading", name="اهمیت ویژگی‌های جنگل تصادفی", exact=True).wait_for(timeout=45000)
                screenshot(page, "مقدار واقعی و پیش‌بینی‌شده", "phase9-predictions.png")
                screenshot(page, "اهمیت ویژگی‌های جنگل تصادفی", "phase9-importance.png")
                checks["desktop"] = visual_checks(page)
                context.close()
                server.terminate()
                server.wait(timeout=15)
                server = start_server()
                mobile = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
                p = mobile.new_page()
                p.on("pageerror", lambda error: errors.append(str(error)))
                source_selection(p)
                before_runs = len(ModelRunService(catalog).list(record["id"]))
                p.get_by_role("button", name="بررسی بارگذاری مجدد مدل‌ها", exact=True).click()
                p.get_by_text("بارگذاری مجدد 10 پایپ‌لاین از فایل ذخیره‌شده موفق بود؛ آموزش تکرار نشد.", exact=True).wait_for(timeout=45000)
                assert len(ModelRunService(catalog).list(record["id"])) == before_runs
                checks["streamlit_restart_model_reload"] = True
                with p.expect_download() as download:
                    p.get_by_role("button", name="دریافت CSV پیش‌بینی‌ها؛ آموزش و آزمون", exact=True).click()
                path = output / "browser-predictions.csv"
                download.value.save_as(str(path))
                predictions = pd.read_csv(path)
                assert predictions.shape == (5857 * 10, 8)
                assert predictions.groupby(["feature_set", "model", "partition"]).size().tolist() == [1204, 4653] * 10
                np.testing.assert_allclose(predictions.residual, predictions.actual - predictions.predicted, atol=1e-12)
                checks["predictions_shape"] = list(predictions.shape)
                p.evaluate("document.fonts.ready")
                screenshot(p, "مقایسهٔ مدل‌ها", "phase9-mobile.png")
                checks["mobile"] = visual_checks(p)
                for size in ["desktop", "mobile"]:
                    assert checks[size]["direction"] == "rtl"
                    assert checks[size]["fontsReady"] and "IRANSansX" in checks[size]["font"]
                    assert checks[size]["noPageOverflow"] and checks[size]["exceptions"] == 0
                assert not errors
                checks["page_errors"] = errors
                checks["viewport_sizes"] = {"desktop": [1440, 1100], "mobile": [390, 844]}
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=15)
    (output / "browser-verification.json").write_text(json.dumps(checks, indent=2), encoding="utf-8")
    print(json.dumps(checks, indent=2))


if __name__ == "__main__":
    main()
