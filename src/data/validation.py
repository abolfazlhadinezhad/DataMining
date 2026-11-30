"""Technical integrity checks over mapped source columns, without diagnosis."""

import math

import pandas as pd

from .dataset_validation import numeric_series
from .profiling import scalar
from .schema import SCHEMA, READING_PREFIXES


CDC_BASE = "https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/"
UNITS = {"systolic_bp": "mmHg", "diastolic_bp": "mmHg", "pulse": "beats/minute",
         "weight": "kg", "height": "cm", "bmi": "kg/m²", "waist_circumference": "cm", "age": "years"}


def source_columns(selection):
    return list(selection) if isinstance(selection, (tuple, list)) else [selection] if isinstance(selection, str) else []


def unit_metadata(mapping, source_type="uploaded"):
    """Custom data have no assumed unit. NHANES units cite released codebooks."""
    result = {}
    for field, unit in UNITS.items():
        if mapping.get(field) is None:
            continue
        codebook = "BPXO_L" if field in {"systolic_bp", "diastolic_bp", "pulse"} else "DEMO_L" if field == "age" else "BMX_L"
        builtin = source_type == "builtin_nhanes"
        result[field] = {"unit": unit if builtin else "", "confirmed": builtin,
                         "source": CDC_BASE + codebook + ".htm" if builtin else "User review required"}
    return result


def validate_units(mapping, units, source_type="uploaded"):
    expected = unit_metadata(mapping, source_type)
    if not isinstance(units, dict):
        raise ValueError("فرادادهٔ واحدها باید یک شیء باشد.")
    result = {}
    for field, default in expected.items():
        item = units.get(field, default)
        if not isinstance(item, dict) or set(item) - {"unit", "confirmed", "source"} or not isinstance(item.get("unit", ""), str) or type(item.get("confirmed", False)) is not bool:
            raise ValueError("ساختار واحد اندازه‌گیری معتبر نیست.")
        if item.get("confirmed") and not item.get("unit", "").strip():
            raise ValueError("برای تأیید واحد، نام واحد لازم است.")
        if source_type == "builtin_nhanes" and (item.get("unit") != default["unit"] or item.get("confirmed") is not True):
            raise ValueError("واحد مستند NHANES در این فاز قابل تبدیل نیست.")
        result[field] = {**default, **item}
    if set(units) - set(expected):
        raise ValueError("واحد برای فیلد ناموجود ثبت شده است.")
    return result


def validate_dataframe(frame, mapping=None, *, units=None, numeric_columns=None, technical_ranges=None, source_type="uploaded"):
    mapping = mapping or {}
    units = validate_units(mapping, units or {}, source_type)
    numeric_columns = numeric_columns or []
    if any(c not in frame for c in numeric_columns):
        raise ValueError("ستون عددی انتخاب‌شده در جدول نیست.")
    numeric = {c for c in frame if pd.api.types.is_numeric_dtype(frame[c]) and not pd.api.types.is_bool_dtype(frame[c])}
    numeric.update(numeric_columns)
    positive, nonnegative, measurements = set(), set(), set()
    missing_fields, unexpected = [], []
    semantic = {}
    for field, definition in SCHEMA.items():
        columns = source_columns(mapping.get(field))
        available = [c for c in columns if c in frame]
        if definition.required and (not columns or len(available) != len(columns)):
            missing_fields.append(field)
        if not definition.numeric or not available:
            continue
        numeric.update(available)
        (nonnegative if field == "age" else positive).update(available)
        if field in {"systolic_bp", "diastolic_bp", "pulse"}:
            measurements.update(available)
        values = pd.concat([numeric_series(frame[c])[0] for c in available], axis=1)
        semantic[field] = values.iloc[:, 0] if len(available) == 1 else values.mean(axis=1).where(values.count(axis=1) >= 2)
    if source_type == "builtin_nhanes":
        for prefix in READING_PREFIXES.values():
            readings = {f"{prefix}{i}" for i in (1, 2, 3) if f"{prefix}{i}" in frame}
            numeric.update(readings)
            positive.update(readings)
            measurements.update(readings)
    issues, invalid_cells, review_rows = [], set(), set()

    def add(code, column, mask, severity="integrity", rationale=""):
        positions = mask.fillna(False).to_numpy(dtype=bool).nonzero()[0].tolist()
        if not positions:
            return
        issues.append({"code": code, "column": column, "severity": severity, "count": len(positions),
                       "positions": positions, "values": [scalar(frame[column].iloc[p]) if column in frame else None for p in positions], "rationale": rationale})
        if severity == "integrity":
            invalid_cells.update((p, column) for p in positions)
        elif severity == "review":
            review_rows.update(positions)

    for column in frame:
        if column not in numeric:
            continue
        series = frame[column]
        values, _ = numeric_series(series)
        parsed = pd.to_numeric(series, errors="coerce") if not (pd.api.types.is_datetime64_any_dtype(series) or pd.api.types.is_timedelta64_dtype(series) or pd.api.types.is_bool_dtype(series)) else pd.Series(float("nan"), index=series.index)
        infinite = parsed.isin([float("inf"), float("-inf")])
        bad = series.notna() & parsed.isna()
        add("non_numeric", column, bad, rationale="Selected numeric semantic field or explicit numeric column; original values retained.")
        add("infinite", column, infinite)
        if bad.any() or not pd.api.types.is_numeric_dtype(series):
            unexpected.append(column)
        if column in positive | nonnegative:
            add("negative", column, values < 0)
        if column in positive:
            add("zero", column, values == 0)
        if column in measurements:
            add("missing_measurement", column, series.isna(), "missing")
        if source_type == "builtin_nhanes" and (column.startswith("BPXOSY") or column in source_columns(mapping.get("systolic_bp"))):
            add("nhanes_recording_limit", column, values > 300, "review", CDC_BASE + "BPXO_L.htm: systolic capture limit 300 mmHg; not a clinical cutoff.")
    pairs = []
    if {"systolic_bp", "diastolic_bp"} <= semantic.keys():
        pairs.append(("mapped_bp", semantic["systolic_bp"], semantic["diastolic_bp"]))
    if source_type == "builtin_nhanes":
        for i in (1, 2, 3):
            sy, di = f"BPXOSY{i}", f"BPXODI{i}"
            if sy in frame and di in frame:
                pairs.append((f"reading_{i}", numeric_series(frame[sy])[0], numeric_series(frame[di])[0]))
    for label, sy, di in pairs:
        add("systolic_not_above_diastolic", label, sy <= di, "review", "Measurement consistency screening; verify source and units, not a diagnosis.")
        add("diastolic_without_systolic", label, sy.isna() & di.notna(), "review", "Incomplete paired measurement; inspect original values.")
    for column, rule in (technical_ranges or {}).items():
        if column not in frame or not isinstance(rule, dict) or set(rule) - {"min", "max", "rationale", "unit"}:
            raise ValueError("بازهٔ فنی معتبر نیست.")
        if not isinstance(rule.get("rationale"), str) or not rule["rationale"].strip() or not rule.get("unit"):
            raise ValueError("بازهٔ فنی به دلیل مستند و واحد تأییدشده نیاز دارد.")
        matching = [meta for field, meta in units.items() if column in source_columns(mapping.get(field))]
        if not any(m["confirmed"] and m["unit"] == rule["unit"] for m in matching):
            raise ValueError("واحد بازه با واحد تأییدشدهٔ متغیر تطابق ندارد.")
        low, high = rule.get("min"), rule.get("max")
        if low is None and high is None:
            raise ValueError("حداقل یکی از حدود بازه را مشخص کنید.")
        if any(v is not None and (type(v) not in (int, float) or not math.isfinite(v)) for v in (low, high)) or (low is not None and high is not None and low > high):
            raise ValueError("حدود بازه معتبر نیستند.")
        values, _ = numeric_series(frame[column])
        mask = pd.Series(False, index=frame.index)
        if low is not None:
            mask |= values < low
        if high is not None:
            mask |= values > high
        add("technical_range", column, mask, "review", rule["rationale"])
    return {"issues": issues, "invalid_cells": len(invalid_cells), "suspicious_rows": len(review_rows),
            "unexpected_types": sorted(set(unexpected)), "missing_required_fields": missing_fields,
            "units": units, "unconfirmed_units": [f for f, m in units.items() if not m["confirmed"]],
            "note": "Data-integrity errors, missing measurements and unusual observations are reported separately. Values remain unchanged."}
