"""Exercise the added models on the existing RTL page and retain old-run display."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from src.data.modeling import TREE_MODELS
from src.data.nhanes_loader import PROJECT_ROOT
from src.storage.catalog import DatasetCatalogService
from src.storage.modeling import ModelRunService
from src.storage.preparation import PreparationService
from test_preprocessing import saved_custom


class TreePageTests(unittest.TestCase):
    def test_tree_forest_importance_reload_and_legacy_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            catalog = DatasetCatalogService(Path(tmp), Path(tmp) / "missing.csv")
            record = saved_custom(catalog, repeated=True)
            refs = [PreparationService(catalog).generate(record["id"], name, custom_confirmed=True)[0]["id"] for name in ["A", "B"]]
            old, _ = ModelRunService(catalog).generate(record["id"], refs)
            with patch("src.modeling_page.get_catalog", return_value=catalog):
                page = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60).run().switch_page("pages/7_Model_Training.py").run()
                page.selectbox(key="model_dataset").select(record["id"]).run()
                self.assertFalse(page.exception)
                page.multiselect(key="model_names").set_value(list(TREE_MODELS)).run()
                page.button(key="model_train").click().run()
                self.assertFalse(page.exception)
                runs = ModelRunService(catalog).list(record["id"])
                latest = next(r for r in runs if r["id"] != old["id"])
                self.assertEqual(len(latest["models"]), 4)
                page.selectbox(key="model_plot_" + latest["id"]).select(("B", "random_forest")).run()
                self.assertTrue(any(h.value == "اهمیت ویژگی‌های جنگل تصادفی" for h in page.subheader))
                page.button(key="model_reload_" + latest["id"]).click().run()
                self.assertFalse(page.exception)
                self.assertTrue(any("بارگذاری مجدد 4" in alert.value for alert in page.success))
                page.selectbox(key="model_history_" + record["id"]).select(old["id"]).run()
                self.assertFalse(page.exception)
                self.assertEqual(len(page.get("download_button")), 3)
