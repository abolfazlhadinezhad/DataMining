"""Phase 8 UI workflow with a small isolated software fixture."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from src.data.nhanes_loader import PROJECT_ROOT
from src.storage.catalog import DatasetCatalogService
from src.storage.modeling import ModelRunService
from src.storage.preparation import PreparationService
from test_preprocessing import saved_custom


class ModelingPageTests(unittest.TestCase):
    def test_empty_page_then_six_model_comparison_and_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            catalog = DatasetCatalogService(Path(tmp), Path(tmp) / "missing.csv")
            with patch("src.modeling_page.get_catalog", return_value=catalog):
                page = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=45).run().switch_page("pages/7_Model_Training.py").run()
                self.assertFalse(page.exception)
                self.assertTrue(page.info)
                record = saved_custom(catalog, repeated=True)
                for name in ["A", "B"]:
                    PreparationService(catalog).generate(record["id"], name, custom_confirmed=True)
                page.run().selectbox(key="model_dataset").select(record["id"]).run()
                page.button(key="model_train").click().run()
                self.assertFalse(page.exception)
                runs = ModelRunService(catalog).list(record["id"])
                self.assertEqual(len(runs), 1)
                self.assertEqual(len(runs[0]["models"]), 6)
                page.selectbox(key="model_plot_" + runs[0]["id"]).select(("B", "ridge")).run()
                self.assertFalse(page.exception)
                self.assertEqual(len(page.get("download_button")), 3)
