"""Phases 8–9: regression on the saved holdout, with training-only grouped CV."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GridSearchCV, GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.tree import DecisionTreeRegressor

from .features import TARGET, check_leakage
from .preprocessing import VOCABULARY, feature_columns, make_preprocessor


VERSION = "phase9-v1"
MODELS = ("baseline", "linear", "ridge")
TREE_MODELS = ("decision_tree", "random_forest")
ALL_MODELS = MODELS + TREE_MODELS
ALPHAS = (0.1, 1., 10., 100.)
TREE_GRIDS = {
    "decision_tree": {"regressor__max_depth": [3, 6], "regressor__min_samples_leaf": [10, 30]},
    "random_forest": {"regressor__n_estimators": [100], "regressor__max_depth": [6, None],
                      "regressor__min_samples_leaf": [5, 15]},
}
MODEL_LABELS = {"baseline": "مبنای میانگین", "linear": "رگرسیون خطی", "ridge": "رگرسیون ریج",
                "decision_tree": "درخت تصمیم", "random_forest": "جنگل تصادفی"}


class ModelingError(ValueError):
    """A user-facing research workflow error."""


def regression_metrics(actual, predicted):
    actual, predicted = np.asarray(actual, dtype=float), np.asarray(predicted, dtype=float)
    if actual.ndim != 1 or actual.shape != predicted.shape or not len(actual) or not (np.isfinite(actual).all() and np.isfinite(predicted).all()):
        raise ModelingError("مقادیر واقعی و پیش‌بینی باید متناهی، هم‌اندازه و یک‌بعدی باشند.")
    return {"MAE": float(mean_absolute_error(actual, predicted)),
            "RMSE": float(np.sqrt(mean_squared_error(actual, predicted))),
            "R2": float(r2_score(actual, predicted)) if len(actual) >= 2 and np.ptp(actual) > 0 else None}


def make_model(feature_set, model, *, seed=42):
    regressors = {"baseline": lambda: DummyRegressor(strategy="mean"),
                  "linear": LinearRegression, "ridge": lambda: Ridge(solver="svd"),
                  "decision_tree": lambda: DecisionTreeRegressor(random_state=seed),
                  "random_forest": lambda: RandomForestRegressor(n_estimators=100, random_state=seed, n_jobs=1)}
    if model not in regressors:
        raise ModelingError("مدل انتخاب‌شده در فازهای ۸ و ۹ پشتیبانی نمی‌شود.")
    return Pipeline([("preprocessing", make_preprocessor(feature_set, standardize=model not in TREE_MODELS)),
                     ("regressor", regressors[model]())])


def validate_assignments(assignments):
    required = {"source_row_position", "SEQN", "group_id", "partition"}
    if not required.issubset(assignments) or assignments[list(required)].isna().any(axis=None):
        raise ModelingError("تخصیص کامل ذخیره‌شدهٔ فاز ۷ لازم است.")
    if assignments.source_row_position.duplicated().any() or not assignments.partition.isin(["train", "test"]).all():
        raise ModelingError("ردیف‌ها یا برچسب‌های تخصیص فاز ۷ معتبر نیستند.")
    train = np.flatnonzero(assignments.partition.eq("train").to_numpy())
    test = np.flatnonzero(assignments.partition.eq("test").to_numpy())
    if len(train) < 2 or len(test) < 2:
        raise ModelingError("برای ارزیابی، حداقل دو رکورد در هر بخش لازم است.")
    for column in ["SEQN", "group_id"]:
        if set(assignments[column].iloc[train]) & set(assignments[column].iloc[test]):
            raise ModelingError("هم‌پوشانی فرد یا گروه در تخصیص فاز ۷ وجود دارد.")
    design = [c for c in ["SDMVSTRA", "SDMVPSU"] if c in assignments]
    if design:
        if len(design) != 2 or assignments[design].isna().any(axis=None):
            raise ModelingError("اطلاعات گروه پیمایش ناقص است.")
        if (assignments.groupby(design).group_id.nunique().gt(1).any()
                or assignments.groupby("group_id")[design].nunique().gt(1).any(axis=None)):
            raise ModelingError("گروه ذخیره‌شده با ترکیب SDMVSTRA و SDMVPSU سازگار نیست.")
    return train, test


@dataclass
class ModelResult:
    models: dict
    predictions: pd.DataFrame
    metrics: pd.DataFrame
    cv_assignments: pd.DataFrame
    report: dict


def train_models(X, y, assignments, *, feature_set="A", models=MODELS, seed=42):
    """Never split here; fit fresh pipelines to the saved training rows only."""
    check_leakage(list(X), X)
    if list(X) != feature_columns(feature_set) or y.name != TARGET or not (X.index.equals(y.index) and X.index.equals(assignments.index)):
        raise ModelingError("ویژگی‌ها، هدف یا ترتیب ردیف‌ها با ورودی مصوب یکسان نیستند.")
    if not models or len(set(models)) != len(models) or any(m not in ALL_MODELS for m in models):
        raise ModelingError("حداقل یک مدل مجاز و بدون تکرار انتخاب کنید.")
    if type(seed) is not int or not 0 <= seed <= 2**32 - 1:
        raise ModelingError("seed مدل باید یک عدد صحیح نامنفی معتبر باشد.")
    if y.isna().any() or not pd.api.types.is_numeric_dtype(y) or not (np.isfinite(y).all() and y.gt(0).all()):
        raise ModelingError("هدف ناموجود یا نامعتبر است؛ هدف جای‌گذاری نمی‌شود.")
    for column in X:
        if not pd.api.types.is_numeric_dtype(X[column]) or pd.api.types.is_bool_dtype(X[column]) or not np.isfinite(X[column].dropna()).all():
            raise ModelingError("ویژگی عددی نامعتبر است: " + column)
        if column in VOCABULARY and not X[column].dropna().isin([1, 2] if column == "RIAGENDR" else [1, 2, 7, 9]).all():
            raise ModelingError("کد دسته‌ای با طرح NHANES سازگار نیست: " + column)
    train, test = validate_assignments(assignments)
    continuous = [c for c in X if c not in VOCABULARY]
    if X.iloc[train][continuous].isna().all().any():
        raise ModelingError("یک ویژگی پیوسته در آموزش کاملاً ناموجود است.")
    groups = assignments.group_id.iloc[train].to_numpy()
    fold_records, cv_results, tree_cv, cv = [], [], {}, None
    cv_assignments = assignments.copy(deep=True)
    cv_assignments["ridge_cv_fold"] = -1
    if any(model in ("ridge", *TREE_MODELS) for model in models):
        count = min(5, len(np.unique(groups)))
        if count < 2:
            raise ModelingError("حداقل دو گروه آموزشی برای GroupKFold لازم است.")
        cv = GroupKFold(n_splits=count)
        for fold, (fit, valid) in enumerate(cv.split(X.iloc[train], y.iloc[train], groups)):
            if X.iloc[train[fit]][continuous].isna().all().any():
                raise ModelingError("یک ویژگی در بخش آموزش یک fold کاملاً ناموجود است.")
            cv_assignments.loc[cv_assignments.index[train[valid]], "ridge_cv_fold"] = fold
            fold_records.append({"fold": fold, "fit_rows": len(fit), "validation_rows": len(valid),
                                 "fit_groups": sorted(int(g) for g in np.unique(groups[fit])),
                                 "validation_groups": sorted(int(g) for g in np.unique(groups[valid]))})
        if any(model in TREE_MODELS for model in models):
            cv_assignments["group_cv_fold"] = cv_assignments["ridge_cv_fold"]
            if "ridge" not in models:
                cv_assignments["ridge_cv_fold"] = -1
    fitted, predictions, metrics, configurations = {}, [], [], {}
    for model in models:
        pipeline = make_model(feature_set, model, seed=seed)
        if model == "ridge" or model in TREE_MODELS:
            grid = {"regressor__alpha": list(ALPHAS)} if model == "ridge" else TREE_GRIDS[model]
            search = GridSearchCV(pipeline, grid, cv=cv,
                                  scoring="neg_root_mean_squared_error", refit=True, n_jobs=1, error_score="raise")
            search.fit(X.iloc[train], y.iloc[train], groups=groups)
            pipeline = search.best_estimator_
            scores = search.cv_results_
            results = []
            for i, parameters in enumerate(scores["params"]):
                row = {"mean_validation_RMSE": float(-scores["mean_test_score"][i]),
                       "std_validation_RMSE": float(scores["std_test_score"][i]),
                       "fold_RMSE": [float(-scores[f"split{f}_test_score"][i]) for f in range(cv.n_splits)]}
                if model == "ridge":
                    row["alpha"] = float(parameters["regressor__alpha"])
                else:
                    row["parameters"] = {k.removeprefix("regressor__"): v for k, v in parameters.items()}
                results.append(row)
            if model == "ridge":
                cv_results = results
            else:
                tree_cv[model] = {"method": "GroupKFold", "folds": fold_records, "results": results,
                                  "best_parameters": {k.removeprefix("regressor__"): v for k, v in search.best_params_.items()},
                                  "selection": "minimum mean validation RMSE; training groups only; first candidate wins exact ties"}
        else:
            pipeline.fit(X.iloc[train], y.iloc[train])
        fitted[model] = pipeline
        configurations[model] = {"class": type(pipeline.named_steps["regressor"]).__name__,
                                 "hyperparameters": pipeline.named_steps["regressor"].get_params(),
                                 "standardize": model not in TREE_MODELS,
                                 "feature_names": list(pipeline.named_steps["preprocessing"].get_feature_names_out())}
        for partition, positions in [("train", train), ("test", test)]:
            predicted = pipeline.predict(X.iloc[positions])
            metrics.append({"feature_set": feature_set, "model": model, "partition": partition,
                            **regression_metrics(y.iloc[positions], predicted)})
            table = assignments.iloc[positions][["source_row_position", "SEQN", "partition"]].reset_index(drop=True).copy()
            table["feature_set"], table["model"] = feature_set, model
            table["actual"] = y.iloc[positions].to_numpy()
            table["predicted"] = predicted
            table["residual"] = table.actual - table.predicted
            predictions.append(table)
    report = {"version": VERSION, "feature_set": feature_set, "models": configurations,
              "model_seed": seed, "tree_cv": tree_cv,
              "train_rows": len(train), "test_rows": len(test), "train_groups": len(np.unique(groups)),
              "test_groups": int(assignments.group_id.iloc[test].nunique()),
              "ridge_cv": {"method": "GroupKFold", "folds": fold_records if "ridge" in models else [], "results": cv_results,
                           "selection": "minimum mean validation RMSE; training groups only; first alpha wins exact ties",
                           "best_alpha": float(fitted["ridge"].named_steps["regressor"].alpha) if "ridge" in fitted else None},
              "leakage": {"passed": True, "new_split": False, "fit_partition": "train only",
                          "fresh_preprocessing_per_model_and_fold": True, "participant_overlap": 0, "group_overlap": 0,
                          "test_used_for_alpha_selection": False, "test_used_for_parameter_selection": False, "target_unchanged": True},
              "metric_units": {"MAE": "mmHg", "RMSE": "mmHg", "R2": "unitless; null for constant/singleton target"},
              "residual_definition": "actual - predicted", "weighting": "unweighted sample evaluation"}
    if "random_forest" in fitted:
        pipeline = fitted["random_forest"]
        names = pipeline.named_steps["preprocessing"].get_feature_names_out()
        values = pipeline.named_steps["regressor"].feature_importances_
        encoded = [{"feature": str(name), "importance": float(value)} for name, value in zip(names, values)]
        grouped = []
        for column in X:
            value = sum(row["importance"] for row in encoded if row["feature"] == "numeric__" + column
                        or row["feature"].startswith("categorical__" + column + "_"))
            grouped.append({"feature": column, "importance": value})
        report["forest_importance"] = {"method": "training impurity decrease (MDI); one-hot importances summed by original predictor",
                                       "transformed": encoded, "original_features": grouped}
    return ModelResult(fitted, pd.concat(predictions, ignore_index=True), pd.DataFrame(metrics), cv_assignments, report)


def comparison_notes(metrics):
    """Descriptive holdout comparisons; never automatically select a model."""
    test = metrics[metrics.partition.eq("test")].set_index(["feature_set", "model"])
    notes = []
    for feature_set in sorted(set(metrics.feature_set)):
        for first, second in [("baseline", "linear"), ("linear", "ridge"), ("ridge", "decision_tree"), ("ridge", "random_forest")]:
            if (feature_set, first) in test.index and (feature_set, second) in test.index:
                delta = float(test.loc[(feature_set, second), "RMSE"] - test.loc[(feature_set, first), "RMSE"])
                direction = "کمتر" if delta < 0 else "بیشتر" if delta > 0 else "برابر"
                notes.append(f"در مجموعهٔ {feature_set}، RMSE آزمونِ {MODEL_LABELS[second]} نسبت به {MODEL_LABELS[first]} به اندازهٔ {abs(delta):.3f} میلی‌متر جیوه {direction} است.")
    for model in ALL_MODELS:
        if ("A", model) in test.index and ("B", model) in test.index:
            delta = float(test.loc[("B", model), "RMSE"] - test.loc[("A", model), "RMSE"])
            notes.append(f"برای {MODEL_LABELS[model]}، افزودن درآمد و پرسش‌نامه در B، RMSE آزمون را {abs(delta):.3f} میلی‌متر جیوه " +
                         ("کاهش داد." if delta < 0 else "افزایش داد." if delta > 0 else "تغییر نداد."))
    notes.append("این مقایسه توصیفی است؛ انتخاب نهایی مدل با بهترین امتیاز آزمون انجام نشده و پارامترها فقط از اعتبارسنجی گروهی آموزش انتخاب شده‌اند.")
    return notes
