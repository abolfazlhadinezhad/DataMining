"""Astra C1/M1-M5/S1-S4 regressions. All observations are software fixtures."""

from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal

from src.data.cleaning.pipeline import CleaningResult, execute_pipeline
from src.data.cleaning.missing_values import handle_missing
from src.data.cleaning.outliers import handle_outliers
from src.data.column_roles import column_roles
from src.data.derived import assess_derived
from src.data.nhanes_loader import MEASUREMENT_DEPENDENCIES, SELECTED_COLUMNS, add_derived_features, merge_sources
from src.data.profiling import profile_dataframe
from src.data.schema import detect_columns
from src.data.validation import validate_dataframe
from src.storage.active import ActiveDatasetService, AnalyticalInputReference
from src.storage.catalog import DatasetCatalogService
from src.storage.files import StorageError, digest_bytes
from src.storage.processing import ProcessingRunService, snapshot
from test_dataset_library import synthetic_current
from test_nhanes_data import synthetic_sources


from test_phase5_remediation import fixture, independently_derived


class PersistenceAndSessionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "nhanes.csv"
        fixture().to_csv(self.source, index=False)
        self.catalog = DatasetCatalogService(self.root / "library", self.source)
        self.runs = ProcessingRunService(self.catalog)

    def save(self, dataset_id, config=None):
        config = config or {}
        _, checksum = self.runs.preview(dataset_id, config)
        return self.runs.save(dataset_id, "Astra software regression", config, confirmed=True, expected_output_sha256=checksum)

    def test_c1_save_activate_real_process_restart_and_verify_all_seven(self):
        parent = self.catalog.ensure_builtin()
        record = self.save(parent["id"], {"operations": [{"type": "missing", "strategy": "constant", "columns": ["BPXOSY2"], "value": 160, "confirm_medical_risk": True}]})
        service, state = ActiveDatasetService(self.catalog), {}
        service.activate(parent["id"], state)
        service.activate_processing(record["id"], state)
        script = """
import json,sys
from pathlib import Path
from src.storage.catalog import DatasetCatalogService
from src.storage.active import ActiveDatasetService
from src.data.nhanes_loader import MEASUREMENT_DEPENDENCIES
c=DatasetCatalogService(Path(sys.argv[1]),Path(sys.argv[2])); s={}; a=ActiveDatasetService(c); f=a.load_working(s)
print(json.dumps({'run':s['active_processing_run_id'],'features':{k:f[k].fillna(-9999).tolist() for k in MEASUREMENT_DEPENDENCIES},'sha':a.get_reference(s).output_sha256}))
"""
        restarted = json.loads(subprocess.check_output([sys.executable, "-c", script, str(self.root / "library"), str(self.source)], text=True))
        expected = independently_derived(self.runs.load(record["id"]))
        self.assertEqual(set(restarted["features"]), set(MEASUREMENT_DEPENDENCIES))
        for name in expected:
            np.testing.assert_allclose(restarted["features"][name], np.nan_to_num(expected[name], nan=-9999), rtol=1e-15)
        self.assertEqual(restarted["run"], record["id"])
        self.assertEqual(restarted["sha"], record["output_sha256"])

    def test_c1_removed_source_run_can_be_saved_but_not_activated(self):
        parent = self.catalog.ensure_builtin()
        record = self.save(parent["id"], {"operations": [{"type": "missing", "strategy": "drop_columns", "columns": ["BPXOSY3"], "threshold": 0}]})
        frame = self.runs.load(record["id"])
        self.assertTrue(frame.avg_systolic.isna().all())
        service, state = ActiveDatasetService(self.catalog), {}
        service.activate(parent["id"], state)
        with self.assertRaises(StorageError):
            service.activate_processing(record["id"], state)
        self.assertIsNone(self.catalog.repository.active_run_id())

    def test_c1_removing_every_raw_column_cannot_disable_persisted_dependencies(self):
        from src.data.dataset_session import set_dataset
        from src.data.dataset_validation import validate_mapping
        frame = fixture()
        # Ensure all raw columns are selectable for an explicit threshold drop.
        frame.loc[2, [c for c in frame if c.startswith("BPXO")]] = np.nan
        frame = add_derived_features(frame)
        state = {}
        set_dataset(state, frame, name="Uploaded NHANES-shaped software fixture", source="Software test only", token="dependency-test")
        current = state["dataset_current"]
        current["confirmed_mapping"] = current["mapping"].copy()
        current["canonical"] = validate_mapping(frame, current["mapping"]).canonical
        parent = self.catalog.save(current, "Uploaded dependency fixture")
        units = {field: {"unit": unit, "confirmed": True} for field, unit in (("systolic_bp", "mmHg"), ("diastolic_bp", "mmHg"), ("pulse", "beats/minute"))}
        columns = [c for c in frame if c.startswith("BPXO")]
        config = {"units": units, "column_units": {c: {"unit": "beats/minute" if "PLS" in c else "mmHg", "confirmed": True} for c in columns},
                  "operations": [{"type": "missing", "strategy": "drop_columns", "columns": columns, "threshold": 0}]}
        record = self.save(parent["id"], config)
        with self.assertRaises(StorageError):
            self.runs.load_for_analysis(parent["id"], record["id"], record["output_sha256"])

    def test_c1_legacy_stale_run_blocked_without_rewriting_its_history(self):
        parent = self.catalog.ensure_builtin()
        valid, _ = self.runs.preview(parent["id"], {})
        stale = valid.frame.copy(deep=True)
        stale.loc[0, "pulse_pressure"] = 999.
        legacy = CleaningResult(stale, valid.configuration, valid.report)
        with patch("src.storage.processing.execute_pipeline", return_value=legacy):
            checksum = digest_bytes(snapshot(stale)[0])
            record = self.runs.save(parent["id"], "Legacy fixture", {}, confirmed=True, expected_output_sha256=checksum)
        with self.assertRaises(StorageError):
            self.runs.load_for_analysis(parent["id"], record["id"], record["output_sha256"])
        self.assertEqual(self.runs.require(record["id"]), record)

    def test_m1_two_sessions_remain_bound_and_stale_session_cannot_clear_newer(self):
        first = self.catalog.save(synthetic_current(), "A")
        second = self.catalog.save(synthetic_current(), "B")
        run_a, run_b = self.save(first["id"]), self.save(second["id"])
        service, a, b = ActiveDatasetService(self.catalog), {}, {}
        service.activate(first["id"], a); service.activate_processing(run_a["id"], a)
        service.activate(second["id"], b); service.activate_processing(run_b["id"], b)
        durable = self.catalog.repository.active_selection()
        self.assertEqual(service.get_reference(a).processing_run_id, run_a["id"])
        self.assertEqual(service.get_reference(b).processing_run_id, run_b["id"])
        self.assertEqual(service.load_working(a).shape, (2, 4))
        self.assertEqual(self.catalog.repository.active_selection(), durable)
        service.use_original(a)
        self.assertIsNone(service.get_reference(a).processing_run_id)
        self.assertIn("active_selection_warning", a)
        self.assertEqual(self.catalog.repository.active_selection(), durable)
        restored = {}
        service.load_working(restored)
        self.assertEqual(service.get_reference(restored).processing_run_id, run_b["id"])

    def test_m1_corrupt_selected_run_fails_without_fallback_or_preference_mutation(self):
        parent = self.catalog.save(synthetic_current(), "A")
        record = self.save(parent["id"])
        service, state = ActiveDatasetService(self.catalog), {}
        service.activate(parent["id"], state); service.activate_processing(record["id"], state)
        reference, durable = service.get_reference(state), self.catalog.repository.active_selection()
        self.runs.path(parent["id"], record["id"], "cleaned.csv").write_bytes(b"corrupt")
        with self.assertRaises(StorageError):
            service.load_working(state)
        self.assertEqual(service.get_reference(state), reference)
        self.assertEqual(self.catalog.repository.active_selection(), durable)
        service.use_original(state)
        self.assertEqual(service.load_working(state).shape, (2, 4))

    def test_m1_failed_legacy_view_cannot_rebind_cleared_session_to_foreign_default(self):
        first = self.catalog.save(synthetic_current(), "A")
        second = self.catalog.save(synthetic_current(), "B")
        run_b = self.save(second["id"])
        service, a, b = ActiveDatasetService(self.catalog), {}, {}
        service.activate(first["id"], a)
        service.activate(second["id"], b)
        service.activate_processing(run_b["id"], b)
        durable = self.catalog.repository.active_selection()
        self.catalog.storage.managed_file(first["id"], "canonical.csv").unlink()
        self.assertIsNone(service.load_active(a))
        self.assertIsNone(service.load_working(a))
        self.assertIsNone(service.get_reference(a))
        self.assertEqual(self.catalog.repository.active_selection(), durable)
        service.activate(second["id"], a)
        self.assertIsNone(service.get_reference(a).processing_run_id)
        self.assertEqual(self.catalog.repository.active_selection(), durable)

    def test_m1_reference_includes_and_enforces_output_sha(self):
        parent = self.catalog.save(synthetic_current(), "A")
        record = self.save(parent["id"])
        service = ActiveDatasetService(self.catalog)
        reference = AnalyticalInputReference(parent["id"], record["id"], record["output_sha256"])
        self.assertEqual(service.load_input(reference).shape, (2, 4))
        with self.assertRaises(StorageError):
            service.load_input(replace(reference, output_sha256="0" * 64))

    def test_uploaded_boolean_reading_is_excluded_after_activation(self):
        from src.data.dataset_session import set_dataset
        from src.data.dataset_validation import validate_mapping
        frame = pd.DataFrame({"id": ["001", "002"], "BPXOSY1": [True, False],
                              "BPXOSY2": [120., 120.], "BPXOSY3": [120., 120.],
                              "avg_systolic": [120., 120.], "dbp": [75., 75.]})
        session = {}
        set_dataset(session, frame, name="Boolean fixture", source="QA", token="bool")
        current = session["dataset_current"]
        current["confirmed_mapping"] = current["mapping"].copy()
        current["canonical"] = validate_mapping(frame, current["mapping"]).canonical
        parent = self.catalog.save(current, "Boolean fixture")
        unit = {"unit": "mmHg", "confirmed": True}
        record = self.save(parent["id"], {"units": {"systolic_bp": unit, "diastolic_bp": unit},
                           "column_units": {c: unit for c in frame if c.startswith("BPXO")}})
        service = ActiveDatasetService(self.catalog)
        service.activate(parent["id"], session)
        service.activate_processing(record["id"], session)
        self.assertEqual(service.load_working({}).avg_systolic.tolist(), [120., 120.])

    def test_original_load_rejects_changed_bytes_after_catalog_verification(self):
        for builtin in (False, True):
            parent = self.catalog.ensure_builtin() if builtin else self.catalog.save(synthetic_current(), "Upload")
            path = self.source if builtin else self.catalog.storage.managed_file(parent["id"], "original/table.csv")
            verify = self.catalog.verify
            def verify_then_change(identifier):
                record = verify(identifier)
                path.write_bytes(path.read_bytes() + b"\n")
                return record
            with self.subTest(builtin=builtin), patch.object(self.catalog, "verify", side_effect=verify_then_change):
                with self.assertRaisesRegex(StorageError, "SHA-256"):
                    self.catalog.load(parent["id"], original=True)

    def test_m1_read_buffer_itself_is_checked_after_file_verification(self):
        parent = self.catalog.save(synthetic_current(), "A")
        record = self.save(parent["id"])
        verify = self.runs.verify
        def change_after_verification(run_id):
            valid = verify(run_id)
            path = self.runs.path(parent["id"], run_id, "cleaned.csv")
            path.write_bytes(path.read_bytes().replace(b"120", b"999"))
            return valid
        with patch.object(self.runs, "verify", side_effect=change_after_verification):
            with self.assertRaises(StorageError):
                self.runs.load(record["id"])

    def test_s1_orphan_inventory_is_read_only_and_previous_runs_survive(self):
        parent = self.catalog.save(synthetic_current(), "A")
        record = self.save(parent["id"])
        orphan = self.runs.path(parent["id"], str(uuid4()))
        orphan.mkdir()
        marker = orphan / "interrupted.txt"
        marker.write_bytes(b"Preserve for manual recovery")
        report = self.runs.consistency(parent["id"])
        self.assertTrue(report["read_only"])
        self.assertEqual(report["unregistered_processing_directories"], [orphan.name])
        self.assertEqual(marker.read_bytes(), b"Preserve for manual recovery")
        self.runs.verify(record["id"])


if __name__ == "__main__":
    unittest.main()
