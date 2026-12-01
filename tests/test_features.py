"""Focused Phase 6 contracts. Synthetic observations are software fixtures only."""

import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal, assert_series_equal

from src.data.dataset_session import set_dataset
from src.data.dataset_validation import validate_mapping
from src.data.features import (EXPANDED, FORBIDDEN, PRIMARY, RATIO, FeatureError,
                               build_features, check_leakage, waist_to_height_ratio)
from src.data.nhanes_loader import average_readings, PROJECT_ROOT, sha256_file
from src.storage.catalog import DatasetCatalogService
from src.storage.features import FeatureRunService
from src.storage.files import StorageError
from src.storage.processing import ProcessingRunService


def fixture():
    f = pd.DataFrame({
        "SEQN": ["001", "002", "003", "004", "005", "006"],
        "RIDAGEYR": [20., 40., 60., 80., 35., 25.], "RIAGENDR": [1., 2., 1., 2., 1., 2.],
        "BMXBMI": [20., np.nan, 30., 40., 25., 21.],
        "BMXWAIST": [80., 90., np.nan, 110., 85., 75.], "BMXHT": [160., 180., 170., np.nan, 0., 150.],
        "INDFMPIR": [0., 1., np.nan, 5., 2., 3.],
        "BPQ020": [1., 2., 7., 9., np.nan, 1.], "BPQ150": [1., np.nan, np.nan, np.nan, 9., 2.],
        "BPQ080": [1., 2., 7., 9., np.nan, 2.], "BPQ030": [2., np.nan, np.nan, np.nan, np.nan, 1.],
        "BPXOSY1": [110., 120., 130., 140., 150., 160.],
        "BPXOSY2": [112., 122., 132., 142., 152., np.nan],
        "BPXOSY3": [114., 124., 134., 144., np.nan, np.nan],
        "WTMEC2YR": [1.] * 6, "SDMVSTRA": [100] * 6, "SDMVPSU": [1] * 6,
        "future_diagnosis": [0.] * 6,
    })
    f["avg_systolic"] = average_readings(f, "BPXOSY")
    return f


def build(f=None, name="A", **kwargs):
    return build_features(fixture() if f is None else f, name, nhanes_schema_confirmed=True, **kwargs)


def save_fixture(catalog):
    f = fixture()
    # Phase 3's existing library contract also requires a diastolic field.
    f["avg_diastolic"] = 80.
    state = {}
    set_dataset(state, f, name="SOFTWARE TEST ONLY", source="test", token="phase6-test")
    current = state["dataset_current"]
    current["confirmed_mapping"] = current["mapping"].copy()
    current["canonical"] = validate_mapping(f, current["mapping"]).canonical
    return catalog.save(current, "SOFTWARE TEST ONLY")


class FeatureTests(unittest.TestCase):
    def test_primary_exact_columns(self):
        result = build()
        self.assertEqual(list(result.X), list(PRIMARY))
        self.assertEqual(result.X.shape, (5, 4))
        self.assertEqual(result.export_frame().shape, (5, 6))

    def test_expanded_exact_columns(self):
        result = build(name="B")
        self.assertEqual(list(result.X), list(PRIMARY + EXPANDED))
        self.assertNotIn("BPQ030", result.X)
        self.assertEqual(result.X.shape, (5, 8))

    def test_target_is_separate_and_never_imputed(self):
        result = build()
        self.assertNotIn("avg_systolic", result.X)
        self.assertEqual(result.y.name, "avg_systolic")
        assert_series_equal(result.y, fixture().avg_systolic.iloc[:5].reset_index(drop=True))
        self.assertEqual(result.report["excluded_target_rows"], 1)
        self.assertEqual(result.report["missing_target_rows"], 1)

    def test_identifier_and_positions_only_in_trace(self):
        f = fixture()
        f.index = [12, 13, 14, 15, 16, 17]
        result = build(f)
        self.assertNotIn("SEQN", result.X)
        self.assertEqual(result.trace.SEQN.tolist(), ["001", "002", "003", "004", "005"])
        self.assertEqual(result.trace.source_row_position.tolist(), [0, 1, 2, 3, 4])
        self.assertTrue(result.X.index.equals(result.y.index))

    def test_every_forbidden_column_blocks(self):
        for column in FORBIDDEN:
            with self.subTest(column=column), self.assertRaisesRegex(FeatureError, "نشت"):
                check_leakage(["RIDAGEYR", column], fixture())

    def test_identifiers_design_weights_and_future_columns_block(self):
        for column in ["SEQN", "participant_id", "WTMEC2YR", "WTINT2YR", "SDMVSTRA", "SDMVPSU", "future_diagnosis", "BPQ030", " AVG_SYSTOLIC "]:
            f = fixture().assign(**{column: 1.})
            with self.subTest(column=column), self.assertRaises(FeatureError):
                check_leakage([column], f)

    def test_generation_blocks_forbidden_configuration(self):
        with patch("src.data.features.PRIMARY", ("RIDAGEYR", "BPXOSY1")):
            with self.assertRaisesRegex(FeatureError, "نشت"):
                build()

    def test_questionnaire_codes_not_recoded(self):
        result = build(name="B")
        for column in ["BPQ020", "BPQ150", "BPQ080"]:
            assert_series_equal(result.X[column], fixture()[column].iloc[:5].reset_index(drop=True))
        categories = result.report["inspection"]["categories"]
        self.assertTrue(any(c["value"] == 7 and c["meaning"] == "امتناع از پاسخ" for c in categories))
        self.assertTrue(any(c["value"] == 9 and c["meaning"] == "نمی‌دانم" for c in categories))
        self.assertTrue(any(c["value"] is None for c in categories))

    def test_skip_logic_preserves_missing_and_bpq030_does_not_gate(self):
        result = build(name="B")
        self.assertEqual(result.report["questionnaire_skip_logic"]["documented_skip_missing"], 3)
        self.assertTrue(result.X.BPQ150.iloc[1:4].isna().all())
        self.assertEqual(result.X.BPQ150.iloc[0], 1.)  # BPQ030=2 still eligible.

    def test_unexpected_questionnaire_code_blocks(self):
        f = fixture()
        f.loc[0, "BPQ080"] = 0
        with self.assertRaisesRegex(FeatureError, "کد"):
            build(f, "B")

    def test_missing_predictors_preserved(self):
        result = build(name="B")
        assert_frame_equal(result.X, fixture().loc[:4, list(PRIMARY + EXPANDED)])
        self.assertFalse(result.configuration["imputation"])
        self.assertFalse(result.configuration["standardization"])

    def test_ratio_replaces_waist_in_both_sets(self):
        for name, count in [("A", 4), ("B", 8)]:
            result = build(name=name, use_ratio=True)
            self.assertNotIn("BMXWAIST", result.X)
            self.assertNotIn("BMXHT", result.X)
            self.assertEqual(result.X.shape, (5, count))
            np.testing.assert_allclose(result.X[RATIO].to_numpy(), [.5, .5, np.nan, np.nan, np.nan], equal_nan=True)

    def test_ratio_invalid_inputs_and_units(self):
        w = pd.Series([80., np.nan, 90., 0., -1., np.inf, 85.])
        h = pd.Series([160., 170., 0., 160., 160., 160., -1.])
        result = waist_to_height_ratio(w, h, waist_unit="cm", height_unit="cm")
        self.assertEqual(result.iloc[0], .5)
        self.assertTrue(result.iloc[1:].isna().all())
        for unit in ["m", "", "in"]:
            with self.assertRaises(FeatureError):
                waist_to_height_ratio(w, h, waist_unit="cm", height_unit=unit)

    def test_source_frame_not_mutated(self):
        f = fixture()
        before = f.copy(deep=True)
        build(f, "B", use_ratio=True)
        assert_frame_equal(f, before)

    def test_invalid_schema_target_and_cohort_block(self):
        with self.assertRaises(FeatureError):
            build_features(fixture())
        with self.assertRaises(FeatureError):
            build(target="BPQ020")
        for column, value in [("SEQN", "002"), ("RIDAGEYR", 19.), ("BMXBMI", np.inf), ("RIAGENDR", 3.), ("avg_systolic", 999.)]:
            f = fixture()
            f.loc[0, column] = value
            with self.subTest(column=column), self.assertRaises(FeatureError):
                build(f)
        with self.assertRaisesRegex(FeatureError, "ستون"):
            build(fixture().drop(columns=["BMXBMI"]))

    def test_no_valid_targets_blocks(self):
        f = fixture()
        f[["BPXOSY1", "BPXOSY2", "BPXOSY3", "avg_systolic"]] = np.nan
        with self.assertRaisesRegex(FeatureError, "هیچ"):
            build(f)

    def test_inspection_uses_only_continuous_predictors_for_correlation(self):
        report = build(name="B").report
        inspection = report["inspection"]
        self.assertEqual(set(inspection["correlation"]), {"RIDAGEYR", "BMXBMI", "BMXWAIST", "INDFMPIR"})
        self.assertEqual(inspection["correlation_pair_counts"]["BMXBMI"]["BMXWAIST"], 3)
        self.assertEqual(len(report["excluded_columns"]) + 8, len(fixture().columns))
        self.assertFalse(any("statistics" in c for c in inspection["columns"] if c["column"].startswith("BPQ")))


class FeatureStorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.catalog = DatasetCatalogService(Path(temp.name), Path(temp.name) / "missing.csv")
        self.record = save_fixture(self.catalog)
        self.service = FeatureRunService(self.catalog)

    def generate(self, name="A", **kwargs):
        return self.service.generate(self.record["id"], name, nhanes_schema_confirmed=True, **kwargs)

    def test_csv_round_trip_and_reproducible_source_metadata(self):
        record, result = self.generate("B")
        out = pd.read_csv(io.BytesIO(self.service.export(self.record["id"], record["id"])), dtype={"SEQN": object})
        assert_frame_equal(out, result.export_frame())
        X = pd.read_csv(io.BytesIO(self.service.export(self.record["id"], record["id"], "X.csv")))
        assert_frame_equal(X, result.X)
        self.assertNotIn("SEQN", X)
        self.assertNotIn("avg_systolic", X)
        self.assertEqual(record["source_sha256"], self.record["sha256"])
        self.assertEqual(record["dataset_id"], self.record["id"])
        json.dumps(result.report, allow_nan=False)

    def test_new_runs_do_not_overwrite_original_or_processing(self):
        original = self.catalog.load(self.record["id"], original=True)
        hashes = {p: sha256_file(p) for p in self.catalog.storage.directory(self.record["id"]).rglob("*") if p.is_file()}
        first, _ = self.generate()
        output = self.service.export(self.record["id"], first["id"])
        second, _ = self.generate(use_ratio=True)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(len(self.service.list(self.record["id"])), 2)
        self.assertEqual(self.service.export(self.record["id"], first["id"]), output)
        for path, digest in hashes.items():
            self.assertEqual(sha256_file(path), digest)
        assert_frame_equal(self.catalog.load(self.record["id"], original=True), original)
        self.assertEqual(ProcessingRunService(self.catalog).list(self.record["id"]), [])

    def test_corrupt_output_and_source_block_export(self):
        run, _ = self.generate()
        (self.service.path(self.record["id"], run["id"]) / "X.csv").write_bytes(b"changed")
        with self.assertRaises(StorageError):
            self.service.export(self.record["id"], run["id"])
        with self.assertRaises(StorageError):
            self.service.export(self.record["id"], run["id"], "../other")

    def test_corrupt_source_blocks_generation(self):
        original = self.catalog.storage.managed_file(self.record["id"], "original/source.csv")
        original.write_bytes(b"changed")
        with self.assertRaises(StorageError):
            self.generate()
        self.assertEqual(self.service.list(self.record["id"]), [])

    def test_unconfirmed_custom_schema_blocks_publication(self):
        with self.assertRaises(FeatureError):
            self.service.generate(self.record["id"], "A")
        self.assertEqual(self.service.list(self.record["id"]), [])


class ReferenceFeatureTests(unittest.TestCase):
    @unittest.skipUnless((PROJECT_ROOT / "data/processed/nhanes_adults.csv").is_file(), "Local CDC dataset not available")
    def test_actual_reference_dimensions_and_integrity(self):
        path = PROJECT_ROOT / "data/processed/nhanes_adults.csv"
        before = sha256_file(path)
        frame = pd.read_csv(path)
        self.assertEqual(frame.shape, (6064, 38))
        self.assertEqual(int(frame.avg_systolic.notna().sum()), 5857)
        self.assertEqual(int(frame.avg_systolic.isna().sum()), 207)
        for name, count in [("A", 4), ("B", 8)]:
            for ratio in [False, True]:
                result = build(frame, name, use_ratio=ratio)
                self.assertEqual(result.X.shape, (5857, count))
                self.assertEqual(result.report["excluded_target_rows"], 207)
                self.assertTrue(result.report["leakage"]["passed"])
        self.assertEqual(before, sha256_file(path))
