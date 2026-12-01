"""Focused regressions for Phase 8 fitting, grouped CV and trusted persistence."""

import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal
from sklearn.impute import SimpleImputer
from sklearn.model_selection import GroupKFold

from src.data.features import FeatureError, PRIMARY
from src.data.modeling import (ALPHAS, ModelingError, regression_metrics,
                               train_models, validate_assignments)
from src.data.preprocessing import split_assignments
from src.data.nhanes_loader import sha256_file
from src.storage.catalog import DatasetCatalogService
from src.storage.files import StorageError
from src.storage.modeling import ModelRunService
from src.storage.preparation import PreparationService
from test_preprocessing import fixture, saved_custom


def inputs(name="B"):
    X, y, trace = fixture(name)
    assignments = split_assignments(trace)[2]
    return X, y, assignments


class ModelTests(unittest.TestCase):
    def test_metrics_known_values_and_undefined_r2(self):
        scores = regression_metrics([1., 2., 3.], [2., 2., 2.])
        self.assertAlmostEqual(scores["MAE"], 2 / 3)
        self.assertAlmostEqual(scores["RMSE"], np.sqrt(2 / 3))
        self.assertAlmostEqual(scores["R2"], 0.)
        self.assertIsNone(regression_metrics([1., 1.], [2., 2.])["R2"])
        with self.assertRaises(ModelingError):
            regression_metrics([1.], [np.inf])

    def test_all_three_models_both_sets_baseline_and_prediction_alignment(self):
        for name in ["A", "B"]:
            with self.subTest(feature_set=name):
                X, y, assignments = inputs(name)
                before = X.copy(deep=True)
                result = train_models(X, y, assignments, feature_set=name)
                self.assertEqual(set(result.models), {"baseline", "linear", "ridge"})
                self.assertEqual(result.metrics.shape, (6, 6))
                self.assertEqual(len(result.predictions), len(X) * 3)
                baseline = result.predictions[result.predictions.model.eq("baseline")]
                np.testing.assert_allclose(baseline.predicted, y[assignments.partition.eq("train")].mean())
                for model in result.models:
                    rows = result.predictions[result.predictions.model.eq(model)]
                    np.testing.assert_allclose(rows.actual, y.iloc[rows.source_row_position])
                    np.testing.assert_allclose(rows.residual, rows.actual - rows.predicted)
                assert_frame_equal(X, before)

    def test_ridge_alpha_is_argmin_training_group_cv_rmse_and_folds_do_not_overlap(self):
        X, y, assignments = inputs()
        result = train_models(X, y, assignments, feature_set="B", models=["ridge"])
        cv = result.report["ridge_cv"]
        self.assertEqual([r["alpha"] for r in cv["results"]], list(ALPHAS))
        self.assertEqual(cv["best_alpha"], min(cv["results"], key=lambda r: r["mean_validation_RMSE"])["alpha"])
        self.assertEqual(len(cv["folds"]), 5)
        for fold in cv["folds"]:
            self.assertFalse(set(fold["fit_groups"]) & set(fold["validation_groups"]))
        self.assertTrue(result.cv_assignments.loc[assignments.partition.eq("test"), "ridge_cv_fold"].eq(-1).all())
        self.assertTrue(result.cv_assignments.groupby("group_id").ridge_cv_fold.nunique().eq(1).all())

    def test_every_cv_fold_fits_imputer_on_its_own_training_rows(self):
        X, y, assignments = inputs()
        train_positions = np.flatnonzero(assignments.partition.eq("train"))
        groups = assignments.group_id.iloc[train_positions].to_numpy()
        expected = [frozenset(train_positions[fit]) for fit, _ in GroupKFold(5).split(X.iloc[train_positions], groups=groups)]
        calls = []
        original_fit = SimpleImputer.fit

        def spy(imputer, frame, y=None, **kwargs):
            result = original_fit(imputer, frame, y, **kwargs)
            calls.append((frozenset(frame.index), imputer.statistics_.copy(), frame.median().to_numpy()))
            return result

        with patch.object(SimpleImputer, "fit", spy):
            train_models(X, y, assignments, feature_set="B", models=["ridge"])
        self.assertEqual(len(calls), 4 * 5 + 1)
        for positions, statistics, median in calls:
            self.assertIn(positions, expected + [frozenset(train_positions)])
            np.testing.assert_allclose(statistics, median)

    def test_test_changes_do_not_affect_fitted_models_alpha_or_training_predictions(self):
        X, y, assignments = inputs()
        first = train_models(X, y, assignments, feature_set="B")
        changed = X.copy()
        mask = assignments.partition.eq("test")
        changed.loc[mask, ["RIDAGEYR", "BMXBMI", "BMXWAIST", "INDFMPIR"]] = 1000.
        changed_y = y.copy()
        changed_y.loc[mask] = 999.
        second = train_models(changed, changed_y, assignments, feature_set="B")
        self.assertEqual(first.report["ridge_cv"], second.report["ridge_cv"])
        for model in first.models:
            np.testing.assert_allclose(first.models[model].predict(X.loc[~mask]), second.models[model].predict(X.loc[~mask]))
        assert_frame_equal(first.metrics[first.metrics.partition.eq("train")], second.metrics[second.metrics.partition.eq("train")])

    def test_reproducibility(self):
        X, y, assignments = inputs()
        first = train_models(X, y, assignments, feature_set="B")
        second = train_models(X, y, assignments, feature_set="B")
        assert_frame_equal(first.predictions, second.predictions)
        self.assertEqual(first.report, second.report)

    def test_invalid_features_targets_or_partitions_block(self):
        X, y, assignments = inputs("A")
        for column in ["SEQN", "SDMVPSU", "avg_systolic", "BPXOSY1"]:
            with self.subTest(column=column), self.assertRaises(FeatureError):
                train_models(X.assign(**{column: 1.}), y, assignments)
        with self.assertRaises(ModelingError):
            train_models(X, y.mask(y.index == 0), assignments)
        with self.assertRaises(ModelingError):
            train_models(X, y, assignments, models=["forest"])
        bad = assignments.copy()
        test_idx = bad.index[bad.partition.eq("test")][0]
        bad.loc[test_idx, "SEQN"] = bad.loc[bad.partition.eq("train"), "SEQN"].iloc[0]
        with self.assertRaises(ModelingError):
            validate_assignments(bad)


class ModelStorageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.catalog = DatasetCatalogService(Path(temporary.name), Path(temporary.name) / "missing.csv")
        self.record = saved_custom(self.catalog, repeated=True)
        preparation = PreparationService(self.catalog)
        self.runs = {name: preparation.generate(self.record["id"], name, custom_confirmed=True)[0] for name in ["A", "B"]}
        self.service = ModelRunService(self.catalog)

    def test_six_models_persistence_reload_csv_and_upstream_integrity(self):
        dataset_id = self.record["id"]
        preserved = {p: sha256_file(p) for p in self.catalog.storage.directory(dataset_id).rglob("*") if p.is_file()}
        # Generation must consume assignments without invoking the Phase 7 splitter.
        with patch("src.data.preprocessing.split_assignments", side_effect=AssertionError("new split forbidden")):
            run, report = self.service.generate(dataset_id, [r["id"] for r in self.runs.values()])
        loaded = self.service.load(dataset_id, run["id"])
        self.assertEqual(len(loaded), 6)
        exported = pd.read_csv(io.BytesIO(self.service.export(dataset_id, run["id"], "predictions.csv")), dtype={"SEQN": object})
        self.assertEqual(set(exported), {"source_row_position", "SEQN", "partition", "feature_set", "model", "actual", "predicted", "residual"})
        for key, model in loaded.items():
            name, model_name = key.split("__")
            X, y, assignments, _ = self.service.inputs(dataset_id, self.runs[name]["id"])
            test = assignments.partition.eq("test")
            rows = exported[exported.feature_set.eq(name) & exported.model.eq(model_name) & exported.partition.eq("test")]
            np.testing.assert_allclose(model.predict(X.loc[test]), rows.predicted)
            np.testing.assert_allclose(rows.actual, y.loc[test])
            self.assertEqual(rows.SEQN.tolist(), assignments.SEQN.loc[test].tolist())
        for path, checksum in preserved.items():
            self.assertEqual(sha256_file(path), checksum)
        self.assertEqual(len(report["metrics"]), 12)

    def test_different_ab_splits_and_missing_reference_block(self):
        other, _ = PreparationService(self.catalog).generate(self.record["id"], "B", seed=7, custom_confirmed=True)
        with self.assertRaisesRegex(ModelingError, "تخصیص"):
            self.service.generate(self.record["id"], [self.runs["A"]["id"], other["id"]])
        self.assertEqual(self.service.list(self.record["id"]), [])

    def test_tampered_output_blocks_reload_and_export(self):
        run, _ = self.service.generate(self.record["id"], [self.runs["A"]["id"]], models=["linear"])
        (self.service.path(self.record["id"], run["id"]) / "models.pkl").write_bytes(b"changed")
        with self.assertRaises(StorageError):
            self.service.load(self.record["id"], run["id"])
        with self.assertRaises(StorageError):
            self.service.export(self.record["id"], run["id"], "predictions.csv")
