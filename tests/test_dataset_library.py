"""Temporary synthetic library fixtures; never change real research datasets."""

from contextlib import contextmanager
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal
from streamlit.testing.v1 import AppTest

from src.data.dataset_import import parse_upload
from src.data.dataset_session import set_dataset
from src.data.dataset_validation import validate_mapping
from src.data.nhanes_loader import PROJECT_ROOT, add_derived_features
from src.storage.active import ActiveDatasetService
from src.storage.catalog import BUILTIN_ID, BUILTIN_NAME, DatasetCatalogService
from src.storage.files import StorageError, atomic_bytes, digest_bytes
from src.storage.repository import DatasetRepository


def synthetic_current(content: bytes | None = None) -> dict:
    raw = b"id,sbp,dbp,gender\n001,120,80,NA\n002,,85,F\n"
    state = {}
    frame = parse_upload("SOFTWARE_TEST.csv", raw)
    set_dataset(state, frame, name="SOFTWARE_TEST.csv", source="Synthetic software test only", token="software-test", original_bytes=content, original_filename="SOFTWARE_TEST.csv", import_options={"encoding": "utf-8-sig", "delimiter": ",", "sheet_name": None})
    current = state["dataset_current"]
    current["confirmed_mapping"] = current["mapping"].copy()
    current["canonical"] = validate_mapping(frame, current["mapping"]).canonical
    return current


def write_synthetic_nhanes(path: Path) -> None:
    # Build from explicit Phase 2 software fixtures; never use fabricated research results.
    from test_nhanes_data import synthetic_sources
    sources = synthetic_sources()
    from src.data.nhanes_loader import merge_sources, SELECTED_COLUMNS, select_adults
    merged, _ = merge_sources(sources)
    adults = add_derived_features(select_adults(merged[list(SELECTED_COLUMNS)]))
    path.parent.mkdir(parents=True, exist_ok=True)
    adults.to_csv(path, index=False)


class LibraryServiceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "prepared/nhanes_adults.csv"
        self.catalog = DatasetCatalogService(self.root, self.source)

    def save(self, name="Software test", content=None):
        return self.catalog.save(synthetic_current(content), name, "Synthetic fixture, software testing only")

    def test_database_initialization_repeated_and_constraints(self):
        second = DatasetRepository(self.root / "app.db")
        self.assertEqual(second.list(), [])
        with second.connection() as connection:
            indexes = {row[1] for row in connection.execute("PRAGMA index_list(datasets)")}
            self.assertIn("datasets_sha256", indexes)
        record = self.save()
        with self.assertRaises(sqlite3.IntegrityError), second.transaction() as connection:
            connection.execute("UPDATE datasets SET row_count=-1 WHERE id=?", (record["id"],))
        self.assertEqual(second.get(record["id"])["row_count"], 2)

    def test_create_get_list_and_separate_connections(self):
        record = self.save()
        fresh = DatasetCatalogService(self.root, self.source)
        self.assertEqual(fresh.require(record["id"])["name"], "Software test")
        self.assertEqual(len(fresh.repository.list()), 1)
        self.assertEqual(fresh.repository.overview(), {"total": 1, "uploaded": 1, "builtin": 0, "participants": 2})

    def test_filters_sort_and_sql_injection_is_literal(self):
        self.save("B")
        self.save("A")
        self.save("% literal")
        self.assertEqual([row["name"] for row in self.catalog.repository.list(sort="name")], ["% literal", "A", "B"])
        self.assertEqual(len(self.catalog.repository.list(search="%")), 1)
        self.assertEqual(self.catalog.repository.list(search="' OR 1=1 --"), [])
        with self.assertRaises(ValueError):
            self.catalog.repository.list(sort="name; DROP TABLE datasets")

    def test_original_bytes_preserved_and_canonical_csv_round_trip(self):
        raw = b"id,sbp,dbp,gender\n001,120,80,NA\n002,,85,F\n"
        record = self.save(content=raw)
        self.assertEqual(self.catalog.export(record["id"], original=True)[0], raw)
        original = self.catalog.load(record["id"], original=True)
        self.assertEqual(original.id.iloc[0], "001")
        self.assertEqual(original.gender.iloc[0], "NA")
        self.assertTrue(pd.isna(original.sbp.iloc[1]))
        assert_frame_equal(self.catalog.load(record["id"]), synthetic_current(raw)["canonical"], check_dtype=False)
        export, filename = self.catalog.export(record["id"])
        self.assertEqual(filename, "canonical.csv")
        self.assertEqual(pd.read_csv(io.BytesIO(export)).shape, (2, 4))

    def test_fallback_is_documented_and_original_frame_is_not_modified(self):
        current = synthetic_current()
        before = current["original"].copy(deep=True)
        record = self.catalog.save(current, "Fallback")
        metadata = json.loads(record["metadata_json"])
        self.assertEqual(metadata["acquisition"], "tabular_csv_fallback")
        self.assertEqual(record["original_format"], "csv")
        self.assertEqual(self.catalog.export(record["id"], original=True)[1], "imported_table.csv")
        assert_frame_equal(current["original"], before)

    def test_xlsx_original_format_and_bytes_preserved(self):
        from test_dataset_import import synthetic_workbook
        content = synthetic_workbook()
        state = {}
        frame = parse_upload("test.xlsx", content, sheet_name="Second")
        set_dataset(state, frame, name="test.xlsx", source="Synthetic test only", token="xlsx-test", original_bytes=content, original_filename="test.xlsx", import_options={"sheet_name": "Second"})
        current = state["dataset_current"]
        current["confirmed_mapping"] = current["mapping"].copy()
        current["canonical"] = validate_mapping(frame, current["mapping"]).canonical
        record = self.catalog.save(current, "Workbook")
        self.assertEqual(record["original_format"], "xlsx")
        self.assertEqual(self.catalog.export(record["id"], original=True), (content, "test.xlsx"))

    def test_incomplete_stale_invalid_mapping_cannot_be_saved(self):
        for alteration in ("unconfirmed", "changed", "invalid", "modified_canonical"):
            current = synthetic_current()
            if alteration == "unconfirmed":
                current["confirmed_mapping"] = None
            elif alteration == "changed":
                current["mapping"] = {}
            elif alteration == "invalid":
                current["mapping"] = current["confirmed_mapping"] = {}
            else:
                current["canonical"].loc[0, "systolic_bp"] = 999.
            with self.subTest(alteration=alteration), self.assertRaises(StorageError):
                self.catalog.save(current, "Invalid")
        self.assertEqual(self.catalog.repository.list(), [])

    def test_duplicate_name_content_warning_does_not_overwrite(self):
        first, second = self.save("Duplicate"), self.save("Duplicate")
        self.assertNotEqual(first["id"], second["id"])
        matches = self.catalog.duplicates("duplicate", first["sha256"])
        self.assertEqual(len(matches["name"]), 2)
        self.assertEqual(len(matches["content"]), 2)

    def test_rename_description_preserve_uuid_data_and_manifest(self):
        record = self.save()
        canonical_before = self.catalog.export(record["id"])[0]
        updated = self.catalog.update(record["id"], name="Renamed", description="Changed description")
        self.assertEqual(updated["id"], record["id"])
        self.assertEqual(updated["description"], "Changed description")
        self.assertEqual(canonical_before, self.catalog.export(record["id"])[0])
        self.assertEqual(self.catalog.verify(record["id"])["name"], "Renamed")

    def test_bad_name_or_description_rejected(self):
        for name, description in ((" ", ""), ("x" * 201, ""), ("Valid", "x" * 5001)):
            with self.assertRaises(StorageError):
                self.catalog.save(synthetic_current(), name, description)

    def test_checksums_and_missing_files_are_not_silently_accepted(self):
        record = self.save()
        path = self.catalog.storage.managed_file(record["id"], "canonical.csv")
        previous = path.read_bytes()
        path.write_bytes(previous + b"modified")
        with self.assertRaises(StorageError):
            self.catalog.load(record["id"])
        path.unlink()
        with self.assertRaises(StorageError):
            self.catalog.export(record["id"])
        self.assertIn(record["id"], self.catalog.consistency()["invalid_ids"])

    def test_original_file_and_metadata_integrity(self):
        record = self.save()
        for relative in ("original/source.csv", "original/table.csv", "metadata.json"):
            path = self.catalog.storage.managed_file(record["id"], relative)
            previous = path.read_bytes()
            path.write_bytes(b"invalid")
            with self.subTest(relative=relative), self.assertRaises(StorageError):
                self.catalog.verify(record["id"])
            path.write_bytes(previous)
        self.assertEqual(self.catalog.consistency()["invalid_ids"], [])

    def test_atomic_write_failure_preserves_old_bytes(self):
        path = self.root / "atomic.txt"
        path.write_bytes(b"before")
        with patch("src.storage.files.Path.replace", side_effect=OSError("Synthetic failure")):
            with self.assertRaises(OSError):
                atomic_bytes(path, b"after")
        self.assertEqual(path.read_bytes(), b"before")
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    def test_file_failure_leaves_no_registered_or_partial_dataset(self):
        with patch("src.storage.catalog.atomic_bytes", side_effect=OSError("Synthetic write failure")):
            with self.assertRaises(OSError):
                self.save()
        self.assertEqual(self.catalog.repository.list(), [])
        self.assertEqual(list(self.catalog.storage.root.iterdir()), [])

    def test_transaction_rollback_removes_published_files(self):
        original = self.catalog.repository.transaction
        @contextmanager
        def failing_transaction():
            with original() as connection:
                yield connection
                raise sqlite3.OperationalError("Synthetic failure before commit")
        with patch.object(self.catalog.repository, "transaction", failing_transaction):
            with self.assertRaises(sqlite3.OperationalError):
                self.save()
        self.assertEqual(self.catalog.repository.list(), [])
        self.assertEqual(list(self.catalog.storage.root.iterdir()), [])

    def test_update_file_failure_rolls_back_database(self):
        record = self.save()
        with patch("src.storage.catalog.atomic_bytes", side_effect=OSError("Synthetic write failure")):
            with self.assertRaises(OSError):
                self.catalog.update(record["id"], name="Failed rename", description="")
        self.assertEqual(self.catalog.verify(record["id"])["name"], record["name"])

    def test_delete_requires_confirmation_and_removes_managed_files(self):
        record = self.save()
        with self.assertRaises(StorageError):
            self.catalog.delete(record["id"])
        ActiveDatasetService(self.catalog).activate(record["id"], {})
        self.catalog.delete(record["id"], confirmed=True)
        self.assertIsNone(self.catalog.repository.get(record["id"]))
        self.assertFalse(self.catalog.storage.directory(record["id"]).exists())
        self.assertIsNone(self.catalog.repository.active_id())

    def test_partial_deletion_failure_retains_tombstone_for_retry(self):
        record = self.save()
        with patch("src.storage.files.shutil.rmtree", side_effect=PermissionError("Synthetic file lock")):
            with self.assertRaises(StorageError):
                self.catalog.delete(record["id"], confirmed=True)
        self.assertEqual(self.catalog.repository.get(record["id"])["status"], "deleting")
        with self.assertRaises(StorageError):
            self.catalog.load(record["id"])
        self.catalog.delete(record["id"], confirmed=True)
        self.assertIsNone(self.catalog.repository.get(record["id"]))

    def test_partial_file_removal_retains_record_and_allows_retry(self):
        record = self.save()
        path = self.catalog.storage.managed_file(record["id"], "canonical.csv")
        def partially_remove(*args, **kwargs):
            path.unlink()
            raise PermissionError("Synthetic interruption after one file was removed")
        with patch.object(self.catalog.storage, "remove_directory", side_effect=partially_remove):
            with self.assertRaises(StorageError):
                self.catalog.delete(record["id"], confirmed=True)
        self.assertFalse(path.exists())
        self.assertEqual(self.catalog.repository.get(record["id"])["status"], "deleting")
        self.catalog.delete(record["id"], confirmed=True)
        self.assertIsNone(self.catalog.repository.get(record["id"]))

    def test_deletion_can_finalize_after_missing_directory(self):
        record = self.save()
        self.catalog.storage.remove_directory(record["id"])
        self.catalog.delete(record["id"], confirmed=True)
        self.assertIsNone(self.catalog.repository.get(record["id"]))

    def test_invalid_uuid_and_storage_paths_cannot_escape_root(self):
        outside = self.root / "outside.txt"
        outside.write_bytes(b"Keep this file")
        record = self.save()
        for identifier in ("../outside.txt", str(self.root), "invalid"):
            with self.assertRaises(StorageError):
                self.catalog.delete(identifier, confirmed=True)
        with self.catalog.repository.transaction() as connection:
            connection.execute("UPDATE datasets SET storage_path='../outside.txt' WHERE id=?", (record["id"],))
        with self.assertRaises(StorageError):
            self.catalog.delete(record["id"], confirmed=True)
        self.assertEqual(outside.read_bytes(), b"Keep this file")

    def test_symlink_rejection_prevents_external_deletion(self):
        record = self.save()
        outside = self.root / "outside"
        outside.mkdir()
        protected = outside / "protected.txt"
        protected.write_bytes(b"Keep this file")
        link = self.catalog.storage.directory(record["id"]) / "escape"
        # Mock the platform link probe so this check also runs without Windows
        # symbolic-link privilege; the real filesystem deletion is still guarded.
        original_probe = Path.is_symlink
        with patch.object(Path, "is_symlink", lambda path: path == link or original_probe(path)):
            link.mkdir()
            with self.assertRaises(StorageError):
                self.catalog.delete(record["id"], confirmed=True)
        self.assertEqual(protected.read_bytes(), b"Keep this file")

    def test_builtin_registration_reuses_source_without_copying_or_hardcoded_counts(self):
        write_synthetic_nhanes(self.source)
        before = self.source.read_bytes()
        record = self.catalog.ensure_builtin()
        self.assertEqual(record["id"], BUILTIN_ID)
        self.assertEqual(record["name"], BUILTIN_NAME)
        self.assertEqual(record["row_count"], 2)
        self.assertEqual(record["column_count"], 38)
        self.assertEqual(record["source_type"], "builtin_nhanes")
        self.assertFalse((self.catalog.storage.directory(BUILTIN_ID) / "original").exists())
        self.assertEqual(self.catalog.export(BUILTIN_ID, original=True)[0], before)
        self.assertEqual(len(self.catalog.load(BUILTIN_ID).columns), 12)
        self.assertEqual(self.catalog.ensure_builtin()["id"], BUILTIN_ID)
        self.assertEqual(self.source.read_bytes(), before)

    def test_builtin_deletion_and_rename_blocked_in_service_and_sql(self):
        write_synthetic_nhanes(self.source)
        record = self.catalog.ensure_builtin()
        with self.assertRaises(StorageError):
            self.catalog.delete(record["id"], confirmed=True)
        with self.assertRaises(StorageError):
            self.catalog.update(record["id"], name="Changed", description="")
        with self.assertRaises(sqlite3.IntegrityError), self.catalog.repository.transaction() as connection:
            connection.execute("DELETE FROM datasets WHERE id=?", (record["id"],))
        with self.assertRaises(sqlite3.IntegrityError), self.catalog.repository.transaction() as connection:
            connection.execute("UPDATE datasets SET name='Changed' WHERE id=?", (record["id"],))

    def test_missing_builtin_or_changed_source_is_reported(self):
        self.assertIsNone(self.catalog.ensure_builtin())
        write_synthetic_nhanes(self.source)
        self.catalog.ensure_builtin()
        self.source.write_bytes(self.source.read_bytes() + b"changed")
        with self.assertRaises(StorageError):
            self.catalog.load(BUILTIN_ID)

    def test_unregistered_interrupted_directories_are_reported_not_deleted(self):
        orphan = self.catalog.storage.root / str(uuid4())
        orphan.mkdir()
        report = self.catalog.consistency()
        self.assertIn(orphan.name, report["unregistered_directories"])
        self.assertTrue(orphan.exists())

    def test_activation_and_restoration_with_fresh_connection_and_state(self):
        record = self.save()
        state = {}
        ActiveDatasetService(self.catalog).activate(record["id"], state)
        fresh = DatasetCatalogService(self.root, self.source)
        restored = {}
        actual = ActiveDatasetService(fresh).load_active(restored)
        self.assertEqual(restored["active_dataset_id"], record["id"])
        assert_frame_equal(actual, state["active_dataset"])
        with patch.object(fresh, "load", wraps=fresh.load) as loader:
            ActiveDatasetService(fresh).load_active(restored)
            loader.assert_not_called()

    def test_switch_active_and_clear_missing_or_corrupt_selection(self):
        first, second = self.save("First"), self.save("Second")
        service, state = ActiveDatasetService(self.catalog), {}
        service.activate(first["id"], state)
        service.activate(second["id"], state)
        self.assertEqual(state["active_dataset_id"], second["id"])
        self.catalog.delete(second["id"], confirmed=True)
        self.assertIsNone(service.load_active(state))
        self.assertNotIn("active_dataset_id", state)
        service.activate(first["id"], state)
        self.catalog.storage.managed_file(first["id"], "canonical.csv").unlink()
        self.assertIsNone(service.load_active(state))
        # Loading is read-only: a stale session must not clear a durable
        # preference another session may own. Deliberate selection is separate.
        self.assertEqual(self.catalog.repository.active_id(), first["id"])


class LibraryPageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.catalog = DatasetCatalogService(self.root, self.root / "missing_builtin.csv")
        mock = patch("src.library_page.get_catalog", return_value=self.catalog)
        mock.start()
        self.addCleanup(mock.stop)

    def page(self):
        return AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30).run().switch_page("pages/2_Dataset_Library.py").run()

    def test_empty_library_privacy_and_missing_builtin_instructions(self):
        page = self.page()
        self.assertFalse(page.exception)
        self.assertEqual(page.title[0].value, "کتابخانه دیتاست‌ها")
        self.assertTrue(any("رمزگذاری" in warning.value for warning in page.warning))
        self.assertTrue(page.code)

    def test_import_save_form_is_explicit_and_preserves_file_bytes(self):
        page = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30).run().switch_page("pages/1_Dataset_Management.py").run()
        page.session_state["dataset_current"] = synthetic_current(b"id,sbp,dbp,gender\n001,120,80,NA\n002,,85,F\n")
        page.run()
        self.assertEqual(self.catalog.repository.list(), [])
        page.text_input[0].set_value("Software test save")
        page.button[-1].click().run()
        self.assertFalse(page.exception)
        self.assertEqual(len(self.catalog.repository.list()), 1)

    def test_library_selection_activation_and_confirmed_deletion(self):
        record = self.catalog.save(synthetic_current(), "Software test")
        page = self.page()
        next(box for box in page.selectbox if box.key.startswith("library_selected_")).select(record["id"]).run()
        self.assertFalse(page.exception)
        page.button(key=f"library_activate_{record['id']}").click().run()
        self.assertEqual(page.session_state["active_dataset_id"], record["id"])
        page.button(key=f"library_delete_{record['id']}").click().run()
        self.assertIsNotNone(self.catalog.repository.get(record["id"]))
        page.checkbox(key=f"library_delete_confirm_{record['id']}").check().run()
        page.button(key=f"library_delete_{record['id']}").click().run()
        self.assertIsNone(self.catalog.repository.get(record["id"]))
        self.assertFalse(page.exception)

    def test_rename_preserves_selected_uuid_and_exports_after_widget_labels_change(self):
        record = self.catalog.save(synthetic_current(), "Before rename")
        page = self.page()
        next(box for box in page.selectbox if box.key.startswith("library_selected_")).select(record["id"]).run()
        old_key = next(box.key for box in page.selectbox if box.key.startswith("library_selected_"))
        page.text_input[1].set_value("After rename")
        next(button for button in page.button if button.key.startswith("FormSubmitter:library_edit_")).click().run()
        self.assertFalse(page.exception)
        new_selector = next(box for box in page.selectbox if box.key.startswith("library_selected_"))
        self.assertNotEqual(new_selector.key, old_key)
        self.assertEqual(new_selector.value, record["id"])
        page.button(key=f"library_prepare_export_{record['id']}").click().run()
        self.assertFalse(page.exception)
        self.assertEqual(len(page.get("download_button")), 2)

    def test_renaming_to_duplicate_name_keeps_warning_visible(self):
        first = self.catalog.save(synthetic_current(), "First")
        self.catalog.save(synthetic_current(), "Existing name")
        page = self.page()
        next(box for box in page.selectbox if box.key.startswith("library_selected_")).select(first["id"]).run()
        page.text_input[1].set_value("Existing name")
        next(button for button in page.button if button.key.startswith("FormSubmitter:library_edit_")).click().run()
        self.assertFalse(page.exception)
        self.assertTrue(any("نام مشابه" in warning.value for warning in page.warning))
        self.assertEqual(len(self.catalog.repository.list()), 2)


if __name__ == "__main__":
    unittest.main()
