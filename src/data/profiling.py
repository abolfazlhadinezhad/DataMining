"""Deterministic, non-mutating profiling of full research tables."""

import hashlib
import math

import numpy as np
import pandas as pd

from .dataset_validation import numeric_series, quality_summary
from .column_roles import column_roles


def scalar(value):
    """JSON-safe report value, including literal unknown/refused codes."""
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None if math.isnan(value) else str(value)
    return value if isinstance(value, (str, int, float, bool)) else str(value)


def check_frame(frame):
    if not isinstance(frame, pd.DataFrame) or not len(frame.columns):
        raise ValueError("جدول باید حداقل یک ستون داشته باشد.")
    if not frame.columns.is_unique or any(not isinstance(c, str) for c in frame):
        raise ValueError("نام ستون‌ها باید رشته‌ای و یکتا باشد.")


def matching_columns(frame, *, missing_only=False):
    """Hash once per column, then compare collision candidates exactly."""
    buckets, groups = {}, []
    for column in frame:
        values = frame[column].isna() if missing_only else frame[column]
        if missing_only and not values.any():
            continue
        digest = hashlib.sha256(pd.util.hash_pandas_object(values, index=False).to_numpy().tobytes()).hexdigest()
        key = (str(values.dtype), digest)
        for group in buckets.setdefault(key, []):
            other = frame[group[0]].isna() if missing_only else frame[group[0]]
            if values.equals(other):
                group.append(column)
                break
        else:
            group = [column]
            buckets[key].append(group)
            groups.append(group)
    return [group for group in groups if len(group) > 1]


def profile_dataframe(frame, *, missing_threshold=50.0, top_n=10, mapping=None, roles=None):
    check_frame(frame)
    if not 0 <= missing_threshold <= 100 or not 1 <= top_n <= 50:
        raise ValueError("آستانهٔ گمشدگی یا تعداد گروه‌ها معتبر نیست.")
    overview = quality_summary(frame)
    overview.pop("profile")
    missing = int(frame.isna().sum().sum())
    overview.update(missing_cells=missing, missing_percent=100 * missing / frame.size if frame.size else 0.0)
    columns = []
    role_metadata = column_roles(frame, mapping, roles)
    for name in frame:
        series = frame[name]
        counts = series.value_counts(dropna=True)
        item = {"column": name, "dtype": str(series.dtype), "role": role_metadata[name]["role"], "non_null": int(series.count()),
                "missing": int(series.isna().sum()), "missing_percent": 100 * float(series.isna().mean()) if len(frame) else 0.0,
                "distinct_values": int(series.nunique(dropna=True)),
                "unique_values": int((counts == 1).sum())}
        # Distinct counts are nonmissing categories; unique counts are singleton values.
        if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
            numeric, _ = numeric_series(series)
            item.update({key: scalar(value) for key, value in {
                "min": numeric.min(), "max": numeric.max(), "mean": numeric.mean(),
                "median": numeric.median(), "std": numeric.std(ddof=1),
                "q1": numeric.quantile(.25), "q3": numeric.quantile(.75)}.items()})
            item["statistics_note"] = "Finite values only; sample standard deviation (ddof=1)."
        else:
            item.update(mode=scalar(counts.index[0]) if len(counts) else None,
                        mode_frequency=int(counts.iloc[0]) if len(counts) else 0,
                        categories=len(counts),
                        top_categories=[{"value": scalar(k), "count": int(v)} for k, v in counts.head(top_n).items()])
        columns.append(item)
    overview.update(empty_columns=[c["column"] for c in columns if c["non_null"] == 0],
                    constant_columns=[c["column"] for c in columns if c["distinct_values"] == 1],
                    high_missingness_columns=[c["column"] for c in columns if c["missing_percent"] > missing_threshold])
    distribution = frame.isna().sum(axis=1).value_counts().sort_index()
    return {"overview": overview, "columns": columns, "column_roles": role_metadata,
            "potentially_duplicated_columns": matching_columns(frame),
            "shared_missingness_patterns": matching_columns(frame, missing_only=True),
            "missingness_distribution": [{"missing_columns": int(k), "rows": int(v)} for k, v in distribution.items()],
            "missing_threshold": missing_threshold}
