"""Temporary fixtures verify persistence, restart restoration and rollback."""

from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd
from pandas.testing import assert_frame_equal

from src.storage.active import ActiveDatasetService
from src.storage.catalog import DatasetCatalogService
from src.storage.files import StorageError
from src.storage.processing import ProcessingRunService, snapshot
from test_dataset_library import synthetic_current, write_synthetic_nhanes


class ProcessingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.catalog = DatasetCatalogService(self.root, self.root / "nhanes.csv")
        self.original = self.catalog.save(synthetic_current(), "Synthetic software test")
        self.runs = ProcessingRunService(self.catalog)

    def save(self, config=None, name="Synthetic run"):
        config = config if config is not None else {}
        _, checksum = self.runs.preview(self.original["id"], config)
        return self.runs.save(self.original["id"], name, config, confirmed=True, expected_output_sha256=checksum)

    def hashes(self):
        directory = self.catalog.storage.directory(self.original["id"])
        return {str(p.relative_to(directory)): hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.rglob("*") if p.is_file() and "processing" not in p.parts}

    def test_additive_migration_is_idempotent_and_preserves_dataset(self):
        previous = self.catalog.repository.get(self.original["id"])
        second = DatasetCatalogService(self.root, self.root / "nhanes.csv")
        self.assertEqual(second.repository.get(self.original["id"]), previous)
        with second.repository.connection() as connection:
            self.assertEqual(connection.execute("SELECT version FROM schema_migrations").fetchone()[0], 5)
            self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)

    def test_migrates_an_existing_phase_four_database(self):
        from src.storage.repository import SCHEMA_SQL, DatasetRepository
        path = self.root / "old/app.db"
        path.parent.mkdir()
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.executescript(SCHEMA_SQL)
            connection.execute("INSERT INTO app_settings VALUES('existing','keep')")
        repository = DatasetRepository(path)
        with repository.connection() as connection:
            self.assertEqual(connection.execute("SELECT value FROM app_settings WHERE key='existing'").fetchone()[0], "keep")
            self.assertEqual(connection.execute("SELECT count(*) FROM preprocessing_runs").fetchone()[0], 0)

    def test_create_independent_files_and_original_immutability(self):
        hashes = self.hashes()
        original_record = self.catalog.require(self.original["id"])
        record = self.save()
        self.assertEqual(record["input_sha256"], self.original["sha256"])
        self.assertEqual(record["input_columns"], 4)
        for filename in ["cleaned.csv", "metadata.json", "quality_report.json", "configuration.json"]:
            self.assertTrue(self.runs.path(self.original["id"], record["id"], filename).is_file())
        self.assertEqual(self.hashes(), hashes)
        self.assertEqual(self.catalog.require(self.original["id"]), original_record)

    def test_requires_preview_and_confirmation(self):
        for kwargs in [{}, {"confirmed": True}, {"confirmed": True, "expected_output_sha256": "0" * 64}]:
            with self.assertRaises(StorageError):
                self.runs.save(self.original["id"], "Run", {}, **kwargs)
        self.assertEqual(self.runs.list(self.original["id"]), [])

    def test_lossless_snapshot_preserves_missing_and_literal_na_and_ids(self):
        record = self.save()
        frame = self.runs.load(record["id"])
        self.assertEqual(frame.id.iloc[0], "001")
        self.assertEqual(frame.gender.iloc[0], "NA")
        self.assertTrue(pd.isna(frame.sbp.iloc[1]))
        assert_frame_equal(frame, self.catalog.load(self.original["id"], original=True))

    def test_snapshot_token_collision_is_avoided(self):
        frame = pd.DataFrame({"x": ["~BPDM_MISSING~", None]})
        data, token = snapshot(frame)
        self.assertNotEqual(token, "~BPDM_MISSING~")
        self.assertIn(token.encode(), data)

    def test_previous_runs_and_output_checksums_are_preserved(self):
        first = self.save()
        original_bytes = self.runs.path(self.original["id"], first["id"], "cleaned.csv").read_bytes()
        second = self.save(name="Second")
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["output_sha256"], second["output_sha256"])
        self.assertEqual(self.runs.path(self.original["id"], first["id"], "cleaned.csv").read_bytes(), original_bytes)
        self.assertEqual(len(self.runs.list(self.original["id"])), 2)
        self.assertEqual(hashlib.sha256(original_bytes).hexdigest(), first["output_sha256"])

    def test_database_history_cannot_be_updated_or_deleted(self):
        record = self.save()
        for statement in ["UPDATE preprocessing_runs SET run_name='changed' WHERE id=?", "DELETE FROM preprocessing_runs WHERE id=?"]:
            with self.assertRaises(sqlite3.IntegrityError), self.catalog.repository.transaction() as connection:
                connection.execute(statement, (record["id"],))

    def test_dataset_with_history_cannot_be_deleted(self):
        self.save()
        with self.assertRaises(StorageError):
            self.catalog.delete(self.original["id"], confirmed=True)
        self.assertEqual(self.catalog.verify(self.original["id"])["status"], "ready")

    def test_corruption_is_detected_for_all_run_files(self):
        record = self.save()
        for filename in ["cleaned.csv", "configuration.json", "quality_report.json", "metadata.json"]:
            path = self.runs.path(record["dataset_id"], record["id"], filename)
            before = path.read_bytes()
            path.write_bytes(b"corrupt")
            with self.subTest(filename=filename), self.assertRaises(StorageError):
                self.runs.load(record["id"])
            path.write_bytes(before)
        self.runs.verify(record["id"])

    def test_failed_file_write_leaves_no_run_or_active_reference(self):
        ActiveDatasetService(self.catalog).activate(self.original["id"], {})
        _, checksum = self.runs.preview(self.original["id"], {})
        with patch("src.storage.processing.atomic_bytes", side_effect=OSError("Synthetic write failure")):
            with self.assertRaises(OSError):
                self.runs.save(self.original["id"], "Fails", {}, confirmed=True, expected_output_sha256=checksum)
        self.assertEqual(self.runs.list(self.original["id"]), [])
        self.assertIsNone(self.catalog.repository.active_run_id())
        self.assertEqual(list((self.catalog.storage.directory(self.original["id"]) / "processing/runs").iterdir()), [])

    def test_transaction_failure_removes_published_run(self):
        original = self.catalog.repository.transaction
        @contextmanager
        def fail_commit():
            with original() as connection:
                yield connection
                raise sqlite3.OperationalError("Synthetic rollback")
        with patch.object(self.catalog.repository, "transaction", fail_commit):
            with self.assertRaises(sqlite3.OperationalError):
                self.save()
        self.assertEqual(self.runs.list(self.original["id"]), [])
        self.assertEqual(list((self.catalog.storage.directory(self.original["id"]) / "processing/runs").iterdir()), [])

    def test_failed_pipeline_never_publishes(self):
        with self.assertRaises(ValueError):
            self.runs.preview(self.original["id"], {"operations": [{"type": "duplicates"}]})
        self.assertEqual(self.runs.list(self.original["id"]), [])

    def test_active_restoration_with_fresh_catalog_and_state(self):
        record = self.save({"operations": [{"type": "missing", "strategy": "drop_rows", "columns": ["sbp"]}]})
        active = ActiveDatasetService(self.catalog)
        state = {}
        active.activate(self.original["id"], state)
        active.activate_processing(record["id"], state)
        fresh = DatasetCatalogService(self.root, self.root / "nhanes.csv")
        restored = {}
        frame = ActiveDatasetService(fresh).load_working(restored)
        self.assertEqual(frame.shape, (1, 4))
        self.assertEqual(restored["active_dataset_id"], self.original["id"])
        self.assertEqual(restored["active_processing_run_id"], record["id"])
        self.assertEqual(len(active.load_active(state)), 2)

    def test_original_working_frame_retains_all_nhanes_columns(self):
        write_synthetic_nhanes(self.catalog.nhanes_path)
        builtin = self.catalog.ensure_builtin()
        active = ActiveDatasetService(self.catalog)
        state = {}
        active.activate(builtin["id"], state)
        self.assertEqual(len(active.load_working(state).columns), 38)
        result, checksum = self.runs.preview(builtin["id"], {})
        record = self.runs.save(builtin["id"], "All columns", {}, confirmed=True, expected_output_sha256=checksum)
        self.assertEqual(self.runs.load(record["id"]).shape[1], 38)

    def test_active_cross_dataset_is_rejected(self):
        record = self.save()
        second = self.catalog.save(synthetic_current(), "Other dataset")
        state = {}
        active = ActiveDatasetService(self.catalog)
        active.activate(second["id"], state)
        with self.assertRaises(StorageError):
            active.activate_processing(record["id"], state)
        self.assertEqual(state["active_dataset_id"], second["id"])
        self.assertIsNone(self.catalog.repository.active_run_id())

    def test_corrupt_or_missing_active_run_fails_without_implicit_original(self):
        record = self.save()
        active, state = ActiveDatasetService(self.catalog), {}
        active.activate(self.original["id"], state)
        active.activate_processing(record["id"], state)
        self.runs.path(record["dataset_id"], record["id"], "cleaned.csv").unlink()
        with self.assertRaises(StorageError):
            active.load_working(state)
        self.assertEqual(self.catalog.repository.active_run_id(), record["id"])
        self.assertEqual(state["active_processing_run_id"], record["id"])
        active.use_original(state)
        self.assertEqual(active.load_working(state).shape, (2, 4))

    def test_working_returns_copy_and_switch_original_clears_run(self):
        record = self.save()
        active, state = ActiveDatasetService(self.catalog), {}
        active.activate(self.original["id"], state)
        active.activate_processing(record["id"], state)
        f = active.load_working(state)
        f.loc[0, "sbp"] = 999.
        self.assertEqual(active.load_working(state).sbp.iloc[0], 120.)
        active.use_original(state)
        self.assertIsNone(self.catalog.repository.active_run_id())
        self.assertEqual(active.load_working(state).shape, (2, 4))

    def test_path_traversal_and_links_are_rejected(self):
        record = self.save()
        for identifier, filename in [("../escape", "cleaned.csv"), (record["id"], "../escape")]:
            with self.assertRaises(StorageError):
                self.runs.path(self.original["id"], identifier, filename)
        parent = self.catalog.storage.directory(self.original["id"]) / "processing"
        original = Path.is_symlink
        with patch.object(Path, "is_symlink", lambda path: path == parent or original(path)):
            with self.assertRaises(StorageError):
                self.runs.verify(record["id"])

    def test_exports_configuration_report_and_public_csv(self):
        record = self.save()
        self.assertEqual(json.loads(self.runs.export(record["id"], "configuration.json"))["operations"], [])
        self.assertIn("before", json.loads(self.runs.export(record["id"], "quality_report.json")))
        data = self.runs.export(record["id"])
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"~BPDM_MISSING~", data)
        self.assertIn(b"NA", data)

    def test_empty_output_with_headers_round_trips(self):
        current = synthetic_current()
        current["original"]["empty"] = float("nan")
        self.original = self.catalog.save(current, "Empty-output software fixture")
        config = {"operations": [{"type": "missing", "strategy": "drop_rows", "columns": ["empty"]}]}
        record = self.save(config)
        self.assertEqual(self.runs.load(record["id"]).shape, (0, 5))

    def test_failed_new_run_keeps_existing_active_success(self):
        record = self.save()
        active, state = ActiveDatasetService(self.catalog), {}
        active.activate(self.original["id"], state)
        active.activate_processing(record["id"], state)
        with patch("src.storage.processing.atomic_bytes", side_effect=OSError("Synthetic write failure")):
            with self.assertRaises(OSError):
                self.save(name="Must fail")
        self.assertEqual(self.catalog.repository.active_run_id(), record["id"])
        self.assertEqual(len(self.runs.list(self.original["id"])), 1)
        self.runs.verify(record["id"])


if __name__ == "__main__":
    unittest.main()
