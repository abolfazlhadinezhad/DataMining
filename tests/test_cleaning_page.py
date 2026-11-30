"""Explicit Streamlit cleaning workflow checks using isolated software fixtures."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from src.data.nhanes_loader import PROJECT_ROOT
from src.storage.catalog import DatasetCatalogService
from src.storage.processing import ProcessingRunService
from test_dataset_library import synthetic_current


class CleaningPageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.catalog = DatasetCatalogService(self.root, self.root / "missing.csv")
        mock = patch("src.cleaning_page.get_catalog", return_value=self.catalog)
        mock.start()
        self.addCleanup(mock.stop)

    def page(self):
        return AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30).run().switch_page("pages/4_Data_Cleaning.py").run()

    def test_no_dataset_is_informative(self):
        page = self.page()
        self.assertFalse(page.exception)
        self.assertTrue(page.info)

    def test_full_explicit_workflow_and_history_activation(self):
        record = self.catalog.save(synthetic_current(), "Software test only")
        page = self.page()
        page.selectbox(key="clean_dataset").select(record["id"]).run()
        self.assertFalse(page.exception)
        page.button(key="clean_profile").click().run()
        self.assertFalse(page.exception)
        page.button(key="clean_preview").click().run()
        self.assertFalse(page.exception)
        self.assertEqual(ProcessingRunService(self.catalog).list(record["id"]), [])
        self.assertTrue(page.button(key="clean_execute").disabled)
        confirm = next(c for c in page.checkbox if "_execute_confirm_" in c.key)
        confirm.check().run()
        page.button(key="clean_execute").click().run()
        self.assertFalse(page.exception)
        page.button(key="clean_save").click().run()
        self.assertFalse(page.exception)
        runs = ProcessingRunService(self.catalog).list(record["id"])
        self.assertEqual(len(runs), 1)
        prefix = "clean_" + record["id"]
        page.selectbox(key=prefix + "_history").select(runs[0]["id"]).run()
        self.assertFalse(page.exception)
        self.assertEqual(len(page.get("download_button")), 3)
        page.button(key=prefix + "_activate_run").click().run()
        self.assertEqual(page.session_state["active_processing_run_id"], runs[0]["id"])

    def test_configuration_change_invalidates_preview_and_confirmation(self):
        record = self.catalog.save(synthetic_current(), "Software test")
        page = self.page()
        page.selectbox(key="clean_dataset").select(record["id"]).run()
        page.button(key="clean_preview").click().run()
        prefix = "clean_" + record["id"]
        self.assertIn(prefix + "_preview", page.session_state)
        page.number_input(key=prefix + "_threshold").set_value(40.).run()
        self.assertNotIn(prefix + "_preview", page.session_state)


if __name__ == "__main__":
    unittest.main()
