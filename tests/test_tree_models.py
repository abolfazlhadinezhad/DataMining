"""Phase 9: grouped tuning, leakage, alignment, importance and fresh-process reload."""

import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal
from sklearn.impute import SimpleImputer
from sklearn.model_selection import GroupKFold
from sklearn.preprocessing import OneHotEncoder

from src.data.features import FeatureError
from src.data.modeling import TREE_MODELS, ModelingError, make_model, regression_metrics, train_models
from src.data.nhanes_loader import PROJECT_ROOT, sha256_file
from src.storage.catalog import DatasetCatalogService
from src.storage.files import StorageError
from src.storage.modeling import ModelRunService
from src.storage.preparation import PreparationService
from test_modeling import inputs
from test_preprocessing import saved_custom


class TreeModelTests(unittest.TestCase):
    def test_both_algorithms_a_b_tuning_metrics_alignment_and_importance(self):
        for name in ["A", "B"]:
            X, y, assignments = inputs(name)
            before = X.copy(deep=True)
            result = train_models(X, y, assignments, feature_set=name, models=TREE_MODELS)
            self.assertEqual(set(result.models), set(TREE_MODELS))
            for model in TREE_MODELS:
                cv = result.report["tree_cv"][model]
                self.assertEqual(len(cv["results"]), 4)
                self.assertEqual(cv["best_parameters"], min(cv["results"], key=lambda r: r["mean_validation_RMSE"])["parameters"])
                for fold in cv["folds"]:
                    self.assertFalse(set(fold["fit_groups"]) & set(fold["validation_groups"]))
                pipeline = result.models[model]
                numeric = pipeline.named_steps["preprocessing"].named_steps["columns"].named_transformers_["numeric"]
                self.assertEqual(numeric.named_steps["scaler"], "passthrough")
                self.assertEqual(pipeline.named_steps["regressor"].random_state, 42)
                for partition in ["train", "test"]:
                    rows = result.predictions[result.predictions.model.eq(model) & result.predictions.partition.eq(partition)]
                    mask = assignments.partition.eq(partition)
                    self.assertEqual(rows.SEQN.tolist(), assignments.SEQN.loc[mask].tolist())
                    np.testing.assert_array_equal(rows.source_row_position, assignments.source_row_position.loc[mask])
                    np.testing.assert_allclose(rows.actual, y.loc[mask])
                    np.testing.assert_allclose(rows.residual, rows.actual - rows.predicted)
                    expected = regression_metrics(rows.actual, rows.predicted)
                    scores = result.metrics[result.metrics.model.eq(model) & result.metrics.partition.eq(partition)].iloc[0]
                    for metric in expected:
                        self.assertAlmostEqual(scores[metric], expected[metric])
            importance = result.report["forest_importance"]
            self.assertEqual({r["feature"] for r in importance["original_features"]}, set(X))
            total = float(result.models["random_forest"].named_steps["regressor"].feature_importances_.sum())
            # A tiny fixture may yield only root nodes under the leaf constraint.
            self.assertIn(round(total, 12), [0., 1.])
            self.assertAlmostEqual(sum(r["importance"] for r in importance["original_features"]), total)
            self.assertAlmostEqual(sum(r["importance"] for r in importance["transformed"]), total)
            self.assertTrue(result.cv_assignments.loc[assignments.partition.eq("test"), "group_cv_fold"].eq(-1).all())
            self.assertTrue(result.cv_assignments.groupby("group_id").group_cv_fold.nunique().eq(1).all())
            assert_frame_equal(X, before)

    def test_each_fold_fits_imputer_and_encoder_on_its_own_training_rows(self):
        X, y, assignments = inputs()
        train = np.flatnonzero(assignments.partition.eq("train"))
        groups = assignments.group_id.iloc[train].to_numpy()
        allowed = [frozenset(train[fit]) for fit, _ in GroupKFold(5).split(X.iloc[train], groups=groups)] + [frozenset(train)]
        imputer_calls, encoder_calls = [], []
        original_imputer, original_encoder = SimpleImputer.fit, OneHotEncoder.fit

        def imputer_spy(imputer, frame, y=None, **kwargs):
            fitted = original_imputer(imputer, frame, y, **kwargs)
            imputer_calls.append(frozenset(frame.index))
            np.testing.assert_allclose(imputer.statistics_, frame.median())
            return fitted

        def encoder_spy(encoder, frame, y=None, **kwargs):
            encoder_calls.append(frozenset(frame.index))
            return original_encoder(encoder, frame, y, **kwargs)

        with patch.object(SimpleImputer, "fit", imputer_spy), patch.object(OneHotEncoder, "fit", encoder_spy):
            train_models(X, y, assignments, feature_set="B", models=TREE_MODELS)
        self.assertEqual(len(imputer_calls), 2 * (4 * 5 + 1))
        self.assertEqual(imputer_calls, encoder_calls)
        for rows in imputer_calls:
            self.assertIn(rows, allowed)

    def test_test_changes_cannot_change_cv_parameters_or_fitted_models(self):
        X, y, assignments = inputs()
        first = train_models(X, y, assignments, feature_set="B", models=TREE_MODELS)
        changed, changed_y = X.copy(), y.copy()
        test = assignments.partition.eq("test")
        changed.loc[test, ["BMXBMI", "BMXWAIST", "INDFMPIR", "RIDAGEYR"]] = 999.
        changed_y.loc[test] = 500.
        second = train_models(changed, changed_y, assignments, feature_set="B", models=TREE_MODELS)
        self.assertEqual(first.report, second.report)
        for model in TREE_MODELS:
            np.testing.assert_array_equal(first.models[model].predict(X), second.models[model].predict(X))

    def test_reproducible_with_fixed_seed_and_unfitted_factory(self):
        X, y, assignments = inputs("A")
        a = train_models(X, y, assignments, models=TREE_MODELS)
        b = train_models(X, y, assignments, models=TREE_MODELS)
        assert_frame_equal(a.predictions, b.predictions)
        pipeline = make_model("A", "random_forest")
        self.assertFalse(hasattr(pipeline.named_steps["regressor"], "estimators_"))

    def test_target_leakage_and_group_overlap_block_new_models(self):
        X, y, assignments = inputs("A")
        for column in ["avg_systolic", "SEQN", "SDMVPSU", "BPXOSY1"]:
            with self.subTest(column=column), self.assertRaises(FeatureError):
                train_models(X.assign(**{column: 1.}), y, assignments, models=TREE_MODELS)
        with self.assertRaises(ModelingError):
            train_models(X, y.mask(y.index == 0), assignments, models=TREE_MODELS)
        bad = assignments.copy()
        bad.loc[bad.partition.eq("test"), "group_id"] = assignments.group_id.loc[assignments.partition.eq("train")].iloc[0]
        with self.assertRaises(ModelingError):
            train_models(X, y, bad, models=TREE_MODELS)


class TreePersistenceTests(unittest.TestCase):
    def test_saved_trees_reload_in_a_new_python_process_and_preserve_previous_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            catalog = DatasetCatalogService(root, root / "missing.csv")
            record = saved_custom(catalog, repeated=True)
            refs = [PreparationService(catalog).generate(record["id"], name, custom_confirmed=True)[0]["id"] for name in ["A", "B"]]
            service = ModelRunService(catalog)
            old, _ = service.generate(record["id"], refs, models=["baseline", "linear", "ridge"])
            preserved = {p: sha256_file(p) for p in catalog.storage.directory(record["id"]).rglob("*") if p.is_file()}
            with patch("src.data.preprocessing.split_assignments", side_effect=AssertionError("No new split")):
                run, _ = service.generate(record["id"], refs, models=TREE_MODELS)
            code = '''
import io, json, sys
from pathlib import Path
import numpy as np, pandas as pd
from src.storage.catalog import DatasetCatalogService
from src.storage.modeling import ModelRunService
root=Path(sys.argv[1]); service=ModelRunService(DatasetCatalogService(root,root/'missing.csv'))
dataset_id,run_id=sys.argv[2:4]
models=service.load(dataset_id,run_id)
report=json.loads(service.export(dataset_id,run_id,'report.json'))
pred=pd.read_csv(io.BytesIO(service.export(dataset_id,run_id,'predictions.csv')),dtype={'SEQN':object})
for ref in report['references']:
 X,y,a,_=service.inputs(dataset_id,ref['preparation_id'])
 for model in ['decision_tree','random_forest']:
  rows=pred[pred.feature_set.eq(ref['feature_set']) & pred.model.eq(model) & pred.partition.eq('test')]
  np.testing.assert_allclose(models[ref['feature_set']+'__'+model].predict(X[a.partition.eq('test')]),rows.predicted)
assert len(models)==4
print('fresh-process predictions match')
'''
            child = subprocess.run([sys.executable, "-c", code, str(root), record["id"], run["id"]],
                                   cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=60)
            self.assertEqual(child.returncode, 0, child.stderr)
            self.assertIn("fresh-process predictions match", child.stdout)
            self.assertEqual(len(service.load(record["id"], old["id"])), 6)
            for path, checksum in preserved.items():
                self.assertEqual(sha256_file(path), checksum)
            exported = pd.read_csv(io.BytesIO(service.export(record["id"], run["id"], "predictions.csv")))
            self.assertEqual(exported.shape, (48 * 4, 8))
            (service.path(record["id"], run["id"]) / "models.pkl").write_bytes(b"changed")
            with self.assertRaises(StorageError):
                service.load(record["id"], run["id"])
