"""Executed Streamlit checks for the preserved home page and import page."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from src.data.dataset_session import set_dataset
from src.data.nhanes_loader import PROJECT_ROOT, load_prepared_adults


PAGE = "pages/1_Dataset_Management.py"


def management_page() -> AppTest:
    return AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30).run().switch_page(PAGE).run()


class AppTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.environment = patch.dict("os.environ", {"BP_DATA_HOME": self.directory.name})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_phase_one_home_and_both_sidebar_links(self):
        page = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30).run()
        self.assertFalse(page.exception)
        self.assertEqual(page.title[0].value, "داده‌کاوی فشار خون")
        self.assertIn("صرفاً برای استفادهٔ پژوهشی", page.warning[0].value)
        labels = [element.proto.label for element in page.get("page_link")]
        self.assertEqual(labels[:3], ["خانه", "ورود و دریافت داده‌ها", "کتابخانه دیتاست‌ها"])
        self.assertIn("پاک‌سازی و آماده‌سازی داده‌ها", labels)

    def test_import_page_starts_without_loading_or_downloading_data(self):
        with patch("src.dataset_page.load_prepared_adults") as loader:
            page = management_page()
            loader.assert_not_called()
        self.assertFalse(page.exception)
        self.assertEqual(page.title[0].value, "ورود و دریافت داده‌ها")
        self.assertNotIn("dataset_current", page.session_state)

    def test_missing_nhanes_file_shows_build_commands(self):
        with patch("src.dataset_page.PROJECT_ROOT", Path("missing_test_root")):
            page = management_page()
        self.assertFalse(page.exception)
        self.assertTrue(any("python scripts/download_nhanes.py" in element.value for element in page.code))

    def test_session_confirmation_mapping_changes_and_clear(self):
        page = management_page()
        state = {}
        set_dataset(state, pd.DataFrame({"id": ["a", "b"], "sbp": [120., 130.], "dbp": [80., 85.], "age": [20., 30.]}), name="Synthetic software test only", source="Synthetic software test only", token="unit-test")
        page.session_state["dataset_current"] = state["dataset_current"]
        page.run()
        self.assertFalse(page.exception)
        page.button(key="dataset_confirm_mapping").click().run()
        self.assertIsNotNone(page.session_state["dataset_current"]["canonical"])
        page.run()
        self.assertIsNotNone(page.session_state["dataset_current"]["canonical"])
        page.selectbox(key="dataset_map_diastolic_bp").select("sbp").run()
        self.assertIsNone(page.session_state["dataset_current"]["canonical"])
        self.assertTrue(any("دو فیلد" in message.value for message in page.error))
        page.selectbox(key="dataset_map_diastolic_bp").select("dbp").run()
        page.button(key="dataset_confirm_mapping").click().run()
        page.switch_page("app.py").run().switch_page(PAGE).run()
        self.assertIsNotNone(page.session_state["dataset_current"]["canonical"])
        page.button(key="dataset_clear").click().run()
        self.assertNotIn("dataset_current", page.session_state)
        self.assertFalse(page.exception)

    @unittest.skipUnless((PROJECT_ROOT / "data/processed/nhanes_adults.csv").is_file(), "Build the real NHANES adult extract first.")
    def test_load_real_nhanes_once_and_confirm_all_fields(self):
        with patch("src.dataset_page.load_prepared_adults", wraps=load_prepared_adults) as loader:
            page = management_page()
            page.button(key="dataset_load_nhanes").click().run()
            self.assertFalse(page.exception)
            frame = page.session_state["dataset_current"]["original"]
            self.assertEqual(frame.shape, (6064, 38))
            page.button(key="dataset_load_nhanes").click().run()
            self.assertEqual(loader.call_count, 1)
            page.button(key="dataset_confirm_mapping").click().run()
            canonical = page.session_state["dataset_current"]["canonical"]
            self.assertEqual(canonical.shape, (6064, 12))
            self.assertFalse(page.exception)


if __name__ == "__main__":
    unittest.main()
