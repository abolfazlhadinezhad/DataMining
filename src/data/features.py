"""Phase 6: fixed, scientific NHANES feature sets; no fitted transformations."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .column_roles import column_roles
from .nhanes_loader import average_readings
from .profiling import check_frame, profile_dataframe, scalar
from .schema import normalize_name


ENGINE_VERSION = "phase6-v1"
TARGET = "avg_systolic"
PRIMARY = ("RIDAGEYR", "RIAGENDR", "BMXBMI", "BMXWAIST")
EXPANDED = ("INDFMPIR", "BPQ020", "BPQ150", "BPQ080")
RATIO = "waist_to_height_ratio"
FORBIDDEN = {
    *(f"BPXO{kind}{i}" for kind in ("SY", "DI", "PLS") for i in (1, 2, 3)),
    TARGET, "avg_diastolic", "avg_pulse", "pulse_pressure", "mean_arterial_pressure",
    "bp_readings_count", "pulse_readings_count",
}
LABELS = {
    "RIDAGEYR": "سن در غربالگری", "RIAGENDR": "جنسیت ثبت‌شده", "BMXBMI": "شاخص تودهٔ بدنی",
    "BMXWAIST": "دور کمر", "INDFMPIR": "نسبت درآمد خانواده به خط فقر",
    "BPQ020": "سابقهٔ اعلام فشار خون بالا", "BPQ150": "مصرف فعلی داروی تجویزی فشار خون",
    "BPQ080": "سابقهٔ اعلام کلسترول بالا", RATIO: "نسبت دور کمر به قد",
}
SCIENTIFIC_ROLES = {
    "RIDAGEYR": "عامل جمعیت‌شناختی؛ ۸۰ یعنی ۸۰ سال یا بیشتر",
    "RIAGENDR": "متغیر جمعیت‌شناختی دسته‌ای؛ کد عددی ترتیب ندارد",
    "BMXBMI": "شاخص تن‌سنجی چاقی عمومی", "BMXWAIST": "شاخص تن‌سنجی چاقی شکمی",
    "INDFMPIR": "زمینهٔ اجتماعی اقتصادی؛ مقدار ۵ سقف‌گذاری شده است",
    "BPQ020": "سابقهٔ خوداظهاری تشخیص پیشین؛ وابسته به آگاهی و دسترسی به مراقبت",
    "BPQ150": "درمان جاری؛ ممکن است فشار اندازه‌گیری‌شده را تغییر دهد",
    "BPQ080": "سابقهٔ خوداظهاری عامل خطر همراه",
    RATIO: "شاخص نسبی چاقی شکمی؛ جایگزین دور کمر",
}
CATEGORY_LABELS = {
    "RIAGENDR": {1: "مرد", 2: "زن"},
    **{c: {1: "بله", 2: "خیر", 7: "امتناع از پاسخ", 9: "نمی‌دانم"} for c in ("BPQ020", "BPQ150", "BPQ080")},
}
UNITS = {"RIDAGEYR": "years", "BMXBMI": "kg/m²", "BMXWAIST": "cm", "INDFMPIR": "ratio", RATIO: "ratio"}


class FeatureError(ValueError):
    """An actionable message safe to show in the Persian interface."""


@dataclass
class FeatureDataset:
    X: pd.DataFrame
    y: pd.Series
    trace: pd.DataFrame
    configuration: dict
    report: dict

    def export_frame(self):
        """Convenience CSV includes ID and target, explicitly outside X."""
        return pd.concat([self.trace[["SEQN"]], self.X, self.y], axis=1)


def leakage_reason(column, roles):
    normalized = normalize_name(column)
    if normalized in {normalize_name(c) for c in FORBIDDEN}:
        return "خوانش هم‌زمان، هدف یا مشتق اندازه‌گیری؛ خطر نشت اطلاعات"
    role = roles.get(column, {}).get("role")
    if role == "identifier" or normalized == "seqn":
        return "شناسه فقط برای ردیابی است"
    if role in {"survey_design", "survey_weight"}:
        return "وزن یا متغیر طراحی پیمایش؛ ورودی پیش‌بینی نیست"
    if column not in LABELS:
        return "خارج از فهرست علمی مصوب؛ زمان دسترسی و وابستگی آن تأیید نشده است"
    return None


def check_leakage(columns, source):
    """Fail closed: only the explicitly reviewed predictor names are permitted."""
    roles = column_roles(source)
    violations = {c: reason for c in columns if (reason := leakage_reason(c, roles))}
    if violations:
        details = "؛ ".join(f"{c}: {r}" for c, r in violations.items())
        raise FeatureError("تولید متوقف شد؛ نشت اطلاعات یا ورودی تأییدنشده: " + details)
    return {"passed": True, "checked_features": list(columns), "violations": {}}


def waist_to_height_ratio(waist, height, *, waist_unit, height_unit):
    if waist_unit != "cm" or height_unit != "cm":
        raise FeatureError("نسبت دور کمر به قد به دو اندازه‌گیری با واحد تأییدشدهٔ سانتی‌متر نیاز دارد.")
    w = pd.to_numeric(waist, errors="coerce").astype(float)
    h = pd.to_numeric(height, errors="coerce").astype(float)
    valid = np.isfinite(w) & np.isfinite(h) & w.gt(0) & h.gt(0)
    # Mask the denominator before division, including zero and missing inputs.
    return (w.where(valid) / h.where(valid)).rename(RATIO)


def inspect_features(X):
    roles = {RATIO: "continuous"} if RATIO in X else {}
    profile = profile_dataframe(X, roles=roles)
    columns, categories = [], []
    for entry in profile["columns"]:
        name = entry["column"]
        keys = ["column", "dtype", "role", "missing", "missing_percent", "distinct_values", "unique_values"]
        item = {k: entry[k] for k in keys}
        item.update(label=LABELS[name], scientific_role=SCIENTIFIC_ROLES[name], unit=UNITS.get(name, "code"))
        if name not in CATEGORY_LABELS:
            item["statistics"] = {k: entry[k] for k in ("min", "max", "mean", "median", "std", "q1", "q3")}
        else:
            for value, count in X[name].value_counts(dropna=False).items():
                missing = pd.isna(value)
                categories.append({"column": name, "value": scalar(value),
                                   "meaning": "ناموجود؛ پاسخ خیر فرض نمی‌شود" if missing else CATEGORY_LABELS[name][value],
                                   "count": int(count), "percent": 100 * int(count) / len(X)})
        columns.append(item)
    continuous = [c for c in X if c not in CATEGORY_LABELS]
    correlation = X[continuous].corr(method="pearson", min_periods=2)
    pairs = X[continuous].notna().astype(int).T.dot(X[continuous].notna().astype(int))
    return {"columns": columns, "categories": categories,
            "correlation": {c: {d: scalar(v) for d, v in correlation[c].items()} for c in correlation},
            "correlation_pair_counts": pairs.to_dict(),
            "correlation_note": "Unweighted exploratory Pearson; pairwise complete observations; no selection thresholds fitted."}


def build_features(frame, feature_set="A", *, target=TARGET, use_ratio=False, nhanes_schema_confirmed=False):
    check_frame(frame)
    if target != TARGET:
        raise FeatureError("در فاز ۶ فقط هدف مصوب avg_systolic پشتیبانی می‌شود.")
    if feature_set not in {"A", "B"} or type(use_ratio) is not bool:
        raise FeatureError("پیکربندی مجموعهٔ ویژگی معتبر نیست.")
    if nhanes_schema_confirmed is not True:
        raise FeatureError("معنای کدهای NHANES، واحدها و دسترسی ویژگی‌ها پیش از اندازه‌گیری هدف باید تأیید شود.")
    features = list(PRIMARY + (EXPANDED if feature_set == "B" else ()))
    if use_ratio:
        features[features.index("BMXWAIST")] = RATIO
    leakage = check_leakage(features, frame)  # Before any output is constructed.
    required = set(features) - {RATIO}
    required |= {"SEQN", TARGET, "BPXOSY1", "BPXOSY2", "BPXOSY3"}
    if use_ratio:
        required |= {"BMXWAIST", "BMXHT"}
    missing = sorted(required - set(frame))
    if missing:
        raise FeatureError("ستون‌های لازم در جدول اصلی موجود نیستند: " + "، ".join(missing))
    for column in required - {"SEQN"}:
        s = frame[column]
        if not pd.api.types.is_numeric_dtype(s) or pd.api.types.is_bool_dtype(s):
            raise FeatureError("ستون باید عددی با کدگذاری اصلی NHANES باشد: " + column)
    if frame.SEQN.isna().any() or frame.SEQN.duplicated().any():
        raise FeatureError("شناسهٔ شرکت‌کننده باید موجود و یکتا باشد؛ ابتدا کیفیت داده را بررسی کنید.")
    if frame.RIDAGEYR.isna().any() or not frame.RIDAGEYR.ge(20).all():
        raise FeatureError("ورودی این فاز باید جدول بزرگسالان ۲۰ سال و بیشتر باشد.")
    for column in features:
        if column == RATIO:
            continue
        s = frame[column].dropna()
        if column in CATEGORY_LABELS:
            if not s.isin(CATEGORY_LABELS[column]).all():
                raise FeatureError("کد پاسخ ناشناخته است؛ بدون بازکدگذاری ضمنی بررسی کنید: " + column)
        elif not np.isfinite(s).all() or (s.lt(0).any() if column == "INDFMPIR" else s.le(0).any()):
            raise FeatureError("اندازه‌گیری نامعتبر است؛ در فاز پاک‌سازی بررسی کنید: " + column)
    expected = average_readings(frame, "BPXOSY")
    if not np.isclose(frame[TARGET].astype(float), expected.astype(float), rtol=1e-14, atol=0, equal_nan=True).all():
        raise FeatureError("هدف با میانگین حداقل دو خوانش سیستولیک معتبر سازگار نیست؛ منبع را بررسی کنید.")
    valid = frame[TARGET].notna() & np.isfinite(frame[TARGET]) & frame[TARGET].gt(0)
    if not valid.any():
        raise FeatureError("هیچ شرکت‌کننده‌ای هدف معتبر ندارد؛ مجموعهٔ نظارت‌شده تولید نشد.")
    positions = np.flatnonzero(valid.to_numpy())
    retained = frame.iloc[positions].reset_index(drop=True)
    X = retained.reindex(columns=features).copy(deep=True)
    if use_ratio:
        X[RATIO] = waist_to_height_ratio(retained.BMXWAIST, retained.BMXHT, waist_unit="cm", height_unit="cm")
        X = X[features]
    check_leakage(list(X), frame)  # Also guard the actual constructed output.
    y = retained[TARGET].copy(deep=True)
    trace = retained[["SEQN"]].copy(deep=True)
    trace.insert(0, "source_row_position", positions)
    roles = column_roles(frame)
    excluded = []
    for c in frame:
        if c in features:
            continue
        reason = "هدف جدا از X نگهداری می‌شود" if c == TARGET else leakage_reason(c, roles)
        if c == "BPQ030":
            reason = "پرسش پیگیری؛ طبق طرح علمی از مجموعهٔ B کنار گذاشته شده است"
        if use_ratio and c in {"BMXWAIST", "BMXHT"}:
            reason = "فقط منبع نسبت دور کمر به قد؛ هم‌زمان وارد X نمی‌شود"
        excluded.append({"column": c, "reason": reason or "خارج از مجموعهٔ علمی منتخب؛ حذف بر مبنای همبستگی انجام نشده است"})
    configuration = {"engine_version": ENGINE_VERSION, "feature_set": feature_set, "target": target,
                     "waist_representation": RATIO if use_ratio else "BMXWAIST", "features": features,
                     "questionnaire_encoding": "Original nominal codes: 1=yes, 2=no, 7=refused, 9=unknown, null=missing; no recoding",
                     "nhanes_schema_confirmed": True, "units": {**UNITS, "BMXHT": "cm", TARGET: "mmHg"},
                     "input_version": "original_full_table", "imputation": False, "standardization": False,
                     "selection": "Prespecified scientific sets; no data-fitted selection"}
    report = {"source_rows": len(frame), "source_columns": len(frame.columns), "output_rows": len(X),
              "predictor_count": len(X.columns), "excluded_target_rows": int((~valid).sum()),
              "missing_target_rows": int(frame[TARGET].isna().sum()), "leakage": leakage,
              "excluded_columns": excluded, "inspection": inspect_features(X)}
    if feature_set == "B":
        skips = retained.BPQ020.isin([2, 7, 9])
        report["questionnaire_skip_logic"] = {
            "rule": "BPQ020 codes 2/7/9 skip to BPQ080; BPQ150 remains missing, never inferred as No. BPQ030 does not gate BPQ150.",
            "documented_skip_missing": int((skips & retained.BPQ150.isna()).sum()),
            "eligible_missing": int((retained.BPQ020.eq(1) & retained.BPQ150.isna()).sum()),
            "unknown_eligibility_missing": int((retained.BPQ020.isna() & retained.BPQ150.isna()).sum()),
            "responses_in_skip_path": int((skips & retained.BPQ150.notna()).sum()),
            "note": "Counts describe routing only; original responses and missing values are preserved."}
    return FeatureDataset(X, y, trace, configuration, report)
