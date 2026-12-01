"""Phase 6 UI uses isolated library fixtures, not the shared research catalog."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from src.data.nhanes_loader import PROJECT_ROOT
from src.storage.catalog import DatasetCatalogService
from src.storage.features import FeatureRunService
from test_features import save_fixture


class FeaturePageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.catalog = DatasetCatalogService(Path(temp.name), Path(temp.name) / "missing.csv")
        mock = patch("src.features_page.get_catalog", return_value=self.catalog)
        mock.start()
        self.addCleanup(mock.stop)

    def page(self):
        return AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30).run().switch_page("pages/5_Feature_Engineering.py").run()

    def test_no_dataset(self):
        page = self.page()
        self.assertFalse(page.exception)
        self.assertTrue(page.info)

    def test_generate_a_b_ratio_and_history(self):
        record = save_fixture(self.catalog)
        page = self.page()
        page.selectbox(key="feature_dataset").select(record["id"]).run()
        self.assertTrue(page.button(key="feature_generate_A").disabled)
        page.checkbox(key="feature_schema_" + record["id"]).check().run()
        page.button(key="feature_generate_A").click().run()
        self.assertFalse(page.exception)
        page.button(key="feature_generate_B").click().run()
        self.assertFalse(page.exception)
        page.checkbox(key="feature_ratio").check().run()
        page.button(key="feature_generate_B").click().run()
        self.assertFalse(page.exception)
        runs = FeatureRunService(self.catalog).list(record["id"])
        self.assertEqual(len(runs), 3)
        self.assertEqual(len(page.get("download_button")), 6)
        page.selectbox(key="feature_history_" + record["id"]).select(runs[-1]["id"]).run()
        self.assertFalse(page.exception)

    def test_invalid_source_cannot_produce_dataset(self):
        record = save_fixture(self.catalog)
        page = self.page()
        page.selectbox(key="feature_dataset").select(record["id"]).run()
        path = self.catalog.storage.managed_file(record["id"], "original/source.csv")
        path.write_bytes(b"corruption")
        page.run()
        self.assertFalse(page.exception)
        self.assertTrue(page.error)
        self.assertEqual(FeatureRunService(self.catalog).list(record["id"]), [])
