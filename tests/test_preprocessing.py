"""Focused split, train-only fitting, questionnaire, alignment and storage checks."""

import io
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal
from sklearn.base import clone

from src.data.dataset_session import set_dataset
from src.data.dataset_validation import validate_mapping
from src.data.features import PRIMARY, EXPANDED, FeatureError
from src.data.preprocessing import (PreprocessingError, make_preprocessor, prepare_data,
                                    response_statuses, split_assignments)
from src.storage.catalog import DatasetCatalogService
from src.storage.files import StorageError
from src.storage.preparation import PreparationService
from src.data.nhanes_loader import sha256_file


def fixture(name="B"):
    n = 48
    i = np.arange(n)
    X = pd.DataFrame({"RIDAGEYR": 20. + i, "RIAGENDR": 1. + i % 2,
                      "BMXBMI": 20. + i % 15, "BMXWAIST": 80. + i % 25,
                      "INDFMPIR": (i % 6).astype(float),
                      "BPQ020": np.resize([1., 2., 7., 9., np.nan, 1.], n),
                      "BPQ150": np.resize([1., np.nan, np.nan, np.nan, np.nan, 9.], n),
                      "BPQ080": np.resize([1., 2., 7., 9., np.nan, 2.], n)})
    X.loc[[2, 17], "BMXBMI"] = np.nan
    X.loc[[7, 24], "BMXWAIST"] = np.nan
    y = pd.Series(110. + i % 35, name="avg_systolic")
    trace = pd.DataFrame({"source_row_position": i, "SEQN": [f"{v:04}" for v in i],
                          "SDMVSTRA": 100 + i // 8, "SDMVPSU": 1 + i // 4 % 2,
                          "WTMEC2YR": 1000. + i})
    return X[list(PRIMARY + (EXPANDED if name == "B" else ()))], y, trace


def saved_custom(catalog, repeated=False):
    X, y, trace = fixture()
    original = pd.concat([trace, X, y], axis=1).drop(columns=["source_row_position", "SDMVSTRA", "SDMVPSU"])
    original["avg_diastolic"] = 80.
    if repeated:
        original["SEQN"] = [f"{i // 2:04}" for i in range(len(original))]
    state = {}
    set_dataset(state, original, name="SOFTWARE TEST ONLY", source="test", token="phase7-test")
    current = state["dataset_current"]
    current["confirmed_mapping"] = current["mapping"].copy()
    current["canonical"] = validate_mapping(original, current["mapping"]).canonical
    return catalog.save(current, "SOFTWARE TEST ONLY")


class PreprocessingTests(unittest.TestCase):
    def test_reproducible_shared_a_b_split_and_complete_groups(self):
        X, y, trace = fixture()
        A = prepare_data(X[list(PRIMARY)], y, trace)
        B = prepare_data(X, y, trace, feature_set="B")
        assert_frame_equal(A.assignments, B.assignments)
        assert_frame_equal(B.X_train, prepare_data(X, y, trace, feature_set="B").X_train)
        self.assertTrue(B.assignments.groupby(["SDMVSTRA", "SDMVPSU"]).partition.nunique().eq(1).all())
        self.assertEqual(B.report["split"]["participant_overlap"], 0)
        self.assertEqual(B.report["split"]["group_overlap"], 0)
        self.assertTrue((B.assignments.partition != prepare_data(X, y, trace, feature_set="B", seed=7).assignments.partition).any())

    def test_custom_unique_and_repeated_participants(self):
        trace = fixture()[2].drop(columns=["SDMVSTRA", "SDMVPSU"])
        _, _, a, summary = split_assignments(trace)
        self.assertIn("train_test_split", summary["method"])
        trace["SEQN"] = [str(i // 2) for i in range(len(trace))]
        _, _, a, summary = split_assignments(trace)
        self.assertIn("participant ID", summary["method"])
        self.assertTrue(a.groupby("SEQN").partition.nunique().eq(1).all())

    def test_incomplete_design_or_conflicting_participant_groups_block(self):
        trace = fixture()[2]
        for bad in [trace.drop(columns=["SDMVPSU"]), trace.assign(SDMVPSU=np.nan), trace.assign(SEQN="same")]:
            with self.assertRaises(PreprocessingError):
                split_assignments(bad)
        with self.assertRaises(PreprocessingError):
            split_assignments(trace.drop(columns=["SDMVSTRA", "SDMVPSU"]), require_survey=True)

    def test_changing_test_values_does_not_change_training_parameters(self):
        X, y, trace = fixture()
        first = prepare_data(X, y, trace, feature_set="B")
        test = first.assignments.partition.eq("test")
        changed = X.copy()
        changed.loc[test, ["RIDAGEYR", "BMXBMI", "BMXWAIST", "INDFMPIR"]] = 1e9
        changed.loc[test, ["RIAGENDR", "BPQ020", "BPQ150", "BPQ080"]] = 2.
        second = prepare_data(changed, y, trace, feature_set="B")
        assert_frame_equal(first.X_train, second.X_train)
        for result in [first, second]:
            numeric = result.pipeline.named_steps["columns"].named_transformers_["numeric"]
            train_X = X.loc[~test, ["RIDAGEYR", "BMXBMI", "BMXWAIST", "INDFMPIR"]]
            np.testing.assert_allclose(numeric.named_steps["imputer"].statistics_, train_X.median())
            imputed = train_X.fillna(train_X.median())
            np.testing.assert_allclose(numeric.named_steps["scaler"].mean_, imputed.mean())
            np.testing.assert_allclose(numeric.named_steps["scaler"].var_, imputed.var(ddof=0))

    def test_questionnaire_distinctions_and_no_inference_of_no(self):
        X, _, _ = fixture()
        statuses = response_statuses(X, feature_set="B")
        self.assertEqual(statuses.BPQ020.iloc[:6].tolist(), ["yes", "no", "refused", "unknown", "missing", "yes"])
        self.assertEqual(statuses.BPQ150.iloc[:6].tolist(), ["yes", "structural_skip", "structural_skip", "structural_skip", "missing_unknown_eligibility", "unknown"])
        X.loc[0, "BPQ150"] = np.nan
        self.assertEqual(response_statuses(X, feature_set="B").BPQ150.iloc[0], "missing_eligible")

    def test_absent_train_categories_and_unseen_transform_categories_safe(self):
        X, _, _ = fixture()
        pipeline = make_preprocessor("B")
        pipeline.fit(X.iloc[[0, 1, 6, 7]])  # No refused or unknown in training.
        out = pipeline.transform(X.iloc[[2, 3]])
        names = list(pipeline.get_feature_names_out())
        self.assertEqual(out[0, names.index("categorical__BPQ020_refused")], 1.)
        self.assertEqual(out[1, names.index("categorical__BPQ020_unknown")], 1.)
        novel = X.iloc[[0]].copy()
        novel["RIAGENDR"] = 99.
        out = pipeline.transform(novel)
        self.assertEqual(out[0, [i for i, n in enumerate(names) if n.startswith("categorical__RIAGENDR_")]].sum(), 0.)

    def test_target_preserved_row_alignment_dimensions_and_source_unchanged(self):
        X, y, trace = fixture()
        before = X.copy(deep=True)
        result = prepare_data(X, y, trace, feature_set="B")
        for partition in ["train", "test"]:
            mask = result.assignments.partition.eq(partition)
            pd.testing.assert_series_equal(getattr(result, "y_" + partition).avg_systolic, y[mask].reset_index(drop=True))
            self.assertEqual(len(getattr(result, "X_" + partition)), mask.sum())
        self.assertEqual(result.X_train.shape[1], 24)
        self.assertEqual(result.report["missing_after"], {"train": 0, "test": 0})
        assert_frame_equal(before, X)
        self.assertNotIn("SEQN", result.configuration["features"])

    def test_unfitted_factory_cv_clone_and_tree_configuration(self):
        X, y, trace = fixture("A")
        factory = make_preprocessor("A")
        self.assertFalse(hasattr(factory.named_steps["columns"], "transformers_"))
        self.assertFalse(hasattr(clone(factory).named_steps["columns"], "transformers_"))
        result = prepare_data(X, y, trace, standardize=False)
        self.assertEqual(result.X_train.shape[1], 6)
        self.assertEqual(result.pipeline.named_steps["columns"].named_transformers_["numeric"].named_steps["scaler"], "passthrough")

    def test_leakage_invalid_target_and_empty_training_feature_block(self):
        X, y, trace = fixture("A")
        for column in ["SEQN", "avg_systolic", "BPXOSY1", "WTMEC2YR", "SDMVPSU"]:
            with self.subTest(column=column), self.assertRaises(FeatureError):
                prepare_data(X.assign(**{column: 1.}), y, trace)
        with self.assertRaises(PreprocessingError):
            prepare_data(X, y.mask(y.index == 0), trace)
        with self.assertRaises(PreprocessingError):
            prepare_data(X.assign(BMXBMI=np.nan), y, trace)
        with self.assertRaises(PreprocessingError):
            prepare_data(X, y, trace.set_axis(np.arange(48) + 1))


class PreparationStorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.catalog = DatasetCatalogService(Path(temp.name), Path(temp.name) / "missing.csv")
        self.record = saved_custom(self.catalog, repeated=True)
        self.service = PreparationService(self.catalog)

    def test_csv_export_source_integrity_and_new_immutable_runs(self):
        identifier = self.record["id"]
        hashes = {p: sha256_file(p) for p in self.catalog.storage.directory(identifier).rglob("*") if p.is_file()}
        run, result = self.service.generate(identifier, "B", custom_confirmed=True)
        second, _ = self.service.generate(identifier, "A", custom_confirmed=True)
        self.assertNotEqual(run["id"], second["id"])
        self.assertEqual(len(self.service.list(identifier)), 2)
        out = pd.read_csv(io.BytesIO(self.service.export(identifier, run["id"], "X_train.csv")))
        assert_frame_equal(out, result.X_train)
        assignments = pd.read_csv(io.BytesIO(self.service.export(identifier, run["id"], "assignments.csv")), dtype={"SEQN": object})
        assert_frame_equal(assignments, result.assignments)
        self.assertTrue(assignments.groupby("SEQN").partition.nunique().eq(1).all())
        self.assertIn("WTMEC2YR", assignments)
        for path, checksum in hashes.items():
            self.assertEqual(sha256_file(path), checksum)
        json.dumps(result.report, allow_nan=False)

    def test_confirmation_and_output_tampering_block(self):
        with self.assertRaises(PreprocessingError):
            self.service.generate(self.record["id"])
        run, _ = self.service.generate(self.record["id"], custom_confirmed=True)
        (self.service.path(self.record["id"], run["id"]) / "X_test.csv").write_bytes(b"changed")
        with self.assertRaises(StorageError):
            self.service.export(self.record["id"], run["id"], "X_train.csv")
