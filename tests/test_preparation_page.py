"""One complete Streamlit workflow with an isolated compatible custom source."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from src.data.nhanes_loader import PROJECT_ROOT
from src.storage.catalog import DatasetCatalogService
from src.storage.preparation import PreparationService
from test_preprocessing import saved_custom


class PreparationPageTests(unittest.TestCase):
    def test_empty_page_then_custom_a_b_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            catalog = DatasetCatalogService(Path(tmp), Path(tmp) / "missing.csv")
            with patch("src.preparation_page.get_catalog", return_value=catalog):
                page = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30).run().switch_page("pages/6_Preprocessing_Pipeline.py").run()
                self.assertFalse(page.exception)
                self.assertTrue(page.info)
                record = saved_custom(catalog, repeated=True)
                page.run().selectbox(key="prep_dataset").select(record["id"]).run()
                self.assertTrue(page.button(key="prep_generate").disabled)
                page.checkbox(key="prep_custom_" + record["id"]).check().run()
                page.button(key="prep_generate").click().run()
                self.assertFalse(page.exception)
                page.selectbox(key="prep_set").select("B").run()
                page.selectbox(key="prep_scale").select(False).run()
                page.button(key="prep_generate").click().run()
                self.assertFalse(page.exception)
                self.assertEqual(len(page.get("download_button")), 7)
                runs = PreparationService(catalog).list(record["id"])
                self.assertEqual(len(runs), 2)
                page.selectbox(key="prep_history_" + record["id"]).select(runs[-1]["id"]).run()
                self.assertFalse(page.exception)
