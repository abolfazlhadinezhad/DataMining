"""Phase 7: group holdout and ordinary sklearn preprocessing, without models."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.model_selection import GroupShuffleSplit, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

from .features import PRIMARY, EXPANDED, TARGET, check_leakage


VERSION = "phase7-v1"
RESPONSES = {1: "yes", 2: "no", 7: "refused", 9: "unknown"}
VOCABULARY = {
    "RIAGENDR": ["male", "female", "missing"],
    "BPQ020": ["yes", "no", "refused", "unknown", "missing"],
    "BPQ150": ["yes", "no", "refused", "unknown", "structural_skip", "missing_eligible", "missing_unknown_eligibility"],
    "BPQ080": ["yes", "no", "refused", "unknown", "missing"],
}


class PreprocessingError(ValueError):
    """A concise message safe to display in the research UI."""


def feature_columns(feature_set):
    if feature_set not in {"A", "B"}:
        raise PreprocessingError("مجموعهٔ ویژگی باید A یا B باشد.")
    return list(PRIMARY + (EXPANDED if feature_set == "B" else ()))


def response_statuses(X, *, feature_set):
    """Stateless codebook interpretation, inside the pipeline for future CV."""
    check_leakage(list(X), X)
    if list(X) != feature_columns(feature_set):
        raise PreprocessingError("ستون‌های ورودی با مجموعهٔ مصوب فاز ۶ یکسان نیستند.")
    result = X.copy(deep=True)
    for column in X:
        if column not in VOCABULARY:
            continue
        mapping = {1: "male", 2: "female"} if column == "RIAGENDR" else RESPONSES
        result[column] = X[column].map(lambda v: "missing" if pd.isna(v) else mapping.get(v, "unrecognized_" + str(v)))
    if "BPQ150" in X:
        missing = X.BPQ150.isna()
        result.loc[missing, "BPQ150"] = "missing_unknown_eligibility"
        result.loc[missing & X.BPQ020.eq(1), "BPQ150"] = "missing_eligible"
        result.loc[missing & X.BPQ020.isin([2, 7, 9]), "BPQ150"] = "structural_skip"
    return result


def make_preprocessor(feature_set="A", *, standardize=True):
    """Always return a NEW UNFITTED pipeline; use this factory in future CV.

    Categories are prespecified codebook vocabulary, not discovered from test
    observations. Encoder.fit, imputer.fit and scaler.fit still see train only.
    """
    if type(standardize) is not bool:
        raise PreprocessingError("تنظیم استانداردسازی معتبر نیست.")
    columns = feature_columns(feature_set)
    continuous = [c for c in columns if c not in VOCABULARY]
    categorical = [c for c in columns if c in VOCABULARY]
    numeric = Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
                        ("scaler", StandardScaler() if standardize else "passthrough")])
    encoder = OneHotEncoder(categories=[VOCABULARY[c] for c in categorical],
                            handle_unknown="ignore", sparse_output=False, drop=None)
    transformer = ColumnTransformer([("numeric", numeric, continuous), ("categorical", encoder, categorical)],
                                    remainder="drop", verbose_feature_names_out=True)
    return Pipeline([("responses", FunctionTransformer(response_statuses, kw_args={"feature_set": feature_set},
                                                        feature_names_out="one-to-one")),
                     ("columns", transformer)])


def split_assignments(trace, *, test_size=.2, seed=42, require_survey=False):
    if not .1 <= test_size <= .5 or type(seed) is not int or not 0 <= seed <= 2**32 - 1:
        raise PreprocessingError("سهم آزمون باید بین ۱۰ و ۵۰ درصد و seed یک عدد صحیح نامنفی معتبر باشد.")
    if "SEQN" not in trace or trace.SEQN.isna().any() or len(trace) < 2:
        raise PreprocessingError("حداقل دو رکورد با شناسهٔ موجود لازم است.")
    design = [c for c in ("SDMVSTRA", "SDMVPSU") if c in trace]
    if (require_survey and len(design) != 2) or (design and (len(design) != 2 or trace[design].isna().any(axis=None))):
        raise PreprocessingError("برای تقسیم پیمایشی هر دو ستون SDMVSTRA و SDMVPSU باید کامل باشند؛ تقسیم تصادفی جایگزین نشد.")
    assignments = trace.reset_index(drop=True).copy(deep=True)
    if design:
        groups, _ = pd.factorize(pd.MultiIndex.from_frame(assignments[design]), sort=True)
        method = "GroupShuffleSplit: SDMVSTRA + SDMVPSU"
        # Conflicting group labels for repeated IDs cannot satisfy both constraints.
        if pd.DataFrame({"id": assignments.SEQN, "group": groups}).groupby("id").group.nunique().gt(1).any():
            raise PreprocessingError("یک شرکت‌کننده در چند گروه پیمایش ثبت شده است؛ ابتدا منبع را بررسی کنید.")
    elif assignments.SEQN.duplicated().any():
        groups, _ = pd.factorize(assignments.SEQN, sort=True)
        method = "GroupShuffleSplit: participant ID"
    else:
        groups = np.arange(len(assignments))
        method = "train_test_split: unique participants"
    if len(np.unique(groups)) < 2:
        raise PreprocessingError("حداقل دو گروه مستقل برای تقسیم لازم است.")
    if method.startswith("GroupShuffleSplit"):
        train, test = next(GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=seed).split(assignments, groups=groups))
    else:
        train, test = train_test_split(np.arange(len(assignments)), test_size=test_size, random_state=seed)
    assignments["group_id"] = groups
    assignments["partition"] = "train"
    assignments.loc[test, "partition"] = "test"
    train, test = np.sort(train), np.sort(test)
    overlap_ids = set(assignments.SEQN.iloc[train]) & set(assignments.SEQN.iloc[test])
    overlap_groups = set(groups[train]) & set(groups[test])
    if overlap_ids or overlap_groups:
        raise PreprocessingError("تقسیم مسدود شد؛ هم‌پوشانی شرکت‌کننده یا گروه شناسایی شد.")
    summary = {"method": method, "seed": seed, "requested_test_fraction": test_size,
               "train_rows": len(train), "test_rows": len(test),
               "train_percent": 100 * len(train) / len(trace), "test_percent": 100 * len(test) / len(trace),
               "train_participants": int(assignments.SEQN.iloc[train].nunique()),
               "test_participants": int(assignments.SEQN.iloc[test].nunique()),
               "train_groups": len(set(groups[train])), "test_groups": len(set(groups[test])),
               "participant_overlap": 0, "group_overlap": 0}
    return train, test, assignments, summary


@dataclass
class PreparedData:
    X_train: pd.DataFrame
    X_test: pd.DataFrame
    y_train: pd.DataFrame
    y_test: pd.DataFrame
    assignments: pd.DataFrame
    pipeline: Pipeline
    configuration: dict
    report: dict


def prepare_data(X, y, trace, *, feature_set="A", test_size=.2, seed=42, standardize=True, require_survey=False):
    check_leakage(list(X), X)
    columns = feature_columns(feature_set)
    if list(X) != columns or y.name != TARGET or not (X.index.equals(y.index) and X.index.equals(trace.index)):
        raise PreprocessingError("ستون‌ها، هدف یا ترتیب ردیف‌های ورودی هم‌راستا نیستند.")
    if y.isna().any() or not pd.api.types.is_numeric_dtype(y) or not (np.isfinite(y).all() and y.gt(0).all()):
        raise PreprocessingError("هدف باید موجود، مثبت و متناهی باشد؛ هدف جای‌گذاری نمی‌شود.")
    for c in columns:
        if not pd.api.types.is_numeric_dtype(X[c]) or pd.api.types.is_bool_dtype(X[c]) or not np.isfinite(X[c].dropna()).all():
            raise PreprocessingError("نوع یا مقدار ورودی عددی معتبر نیست: " + c)
        if c in VOCABULARY and not X[c].dropna().isin([1, 2] if c == "RIAGENDR" else [1, 2, 7, 9]).all():
            raise PreprocessingError("کد دسته‌ای با کدبوک NHANES سازگار نیست: " + c)
    train, test, assignments, split = split_assignments(trace, test_size=test_size, seed=seed, require_survey=require_survey)
    continuous = [c for c in columns if c not in VOCABULARY]
    if X.iloc[train][continuous].isna().all().any():
        raise PreprocessingError("یک ویژگی پیوسته در آموزش کاملاً ناموجود است؛ میانهٔ آموزشی قابل محاسبه نیست.")
    pipeline = make_preprocessor(feature_set, standardize=standardize)
    # The only fit in this workflow. No y is passed to the transformer.
    train_values = pipeline.fit_transform(X.iloc[train])
    test_values = pipeline.transform(X.iloc[test])
    names = list(pipeline.get_feature_names_out())
    train_frame = pd.DataFrame(train_values, columns=names)
    test_frame = pd.DataFrame(test_values, columns=names)
    if not np.isfinite(train_values).all() or not np.isfinite(test_values).all():
        raise PreprocessingError("خروجی پیش‌پردازش دارای مقدار نامعتبر است.")
    fitted = pipeline.named_steps["columns"]
    numeric = fitted.named_transformers_["numeric"]
    imputed = numeric.named_steps["imputer"].transform(X.iloc[train][continuous])
    statistics = []
    for i, c in enumerate(continuous):
        statistics.append({"feature": c, "train_median": float(numeric.named_steps["imputer"].statistics_[i]),
                           "imputed_train_mean": float(imputed[:, i].mean()),
                           "imputed_train_std_ddof0": float(imputed[:, i].std()),
                           "output_train_mean": float(train_values[:, i].mean()),
                           "output_train_std_ddof0": float(train_values[:, i].std())})
    statuses = response_statuses(X, feature_set=feature_set)
    encoding = []
    for c, cats in zip([c for c in columns if c in VOCABULARY], fitted.named_transformers_["categorical"].categories_):
        for category in cats:
            encoding.append({"feature": c, "category": str(category),
                             "train_count": int(statuses[c].iloc[train].eq(category).sum()),
                             "test_count": int(statuses[c].iloc[test].eq(category).sum())})
    missing = [{"feature": c, "train_before": int(X[c].iloc[train].isna().sum()),
                "test_before": int(X[c].iloc[test].isna().sum())} for c in columns]
    configuration = {"version": VERSION, "feature_set": feature_set, "features": columns, "target": TARGET,
                     "test_size": test_size, "seed": seed, "standardize": standardize,
                     "numeric_imputation": "training median", "categorical_vocabulary": {c: VOCABULARY[c] for c in columns if c in VOCABULARY},
                     "unseen_categories": "ignore (all-zero block); codebook categories remain distinct even when absent in train",
                     "split_method": split["method"], "require_survey": require_survey,
                     "feature_names": names, "factory": "src.data.preprocessing.make_preprocessor"}
    report = {"split": split, "input_feature_count": len(columns), "output_feature_count": len(names),
              "numerical_statistics": statistics, "categorical_encoding": encoding, "missing_before": missing,
              "missing_after": {"train": int(train_frame.isna().sum().sum()), "test": int(test_frame.isna().sum().sum())},
              "leakage": {"passed": True, "participant_overlap": 0, "group_overlap": 0,
                          "fit_partition": "train only", "target_unchanged": True, "metadata_in_X": False}}
    return PreparedData(train_frame, test_frame, y.iloc[train].reset_index(drop=True).to_frame(),
                        y.iloc[test].reset_index(drop=True).to_frame(), assignments, pipeline, configuration, report)
