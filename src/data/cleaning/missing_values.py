"""Explicit missing-value strategies with questionnaire protection."""

import math

import pandas as pd

from ..nhanes_loader import QUESTIONNAIRE_FEATURES
from ..schema import normalize_name
from ..profiling import scalar
from ..column_roles import column_roles


def protected_columns(frame, mapping=None, extra=(), roles=None):
    names = {normalize_name(c) for c in QUESTIONNAIRE_FEATURES}
    result = {c for c in frame if normalize_name(c).startswith("bpq") or normalize_name(c) in names}
    for field in ("hypertension_self_reported", "taking_bp_medication"):
        source = (mapping or {}).get(field)
        if isinstance(source, str) and source in frame:
            result.add(source)
    return result | set(extra) | {c for c, role in (roles or {}).items() if role == "questionnaire"}


def handle_missing(frame, operation, mapping=None, protected=(), *, roles=None):
    result = frame.copy(deep=True)
    strategy = operation.get("strategy", "keep")
    if strategy == "keep":
        return result, {"affected_cells": 0, "affected_positions": []}
    columns = operation.get("columns", [])
    if not columns or any(c not in frame for c in columns) or len(set(columns)) != len(columns):
        raise ValueError("ستون‌های عملیات گمشدگی را صریح انتخاب کنید.")
    if strategy == "drop_rows":
        mask = frame[columns].isna().any(axis=1)
        structural = sorted(protected_columns(frame, mapping, protected, roles).intersection(columns))
        if structural and mask.any() and operation.get("confirmed") is not True:
            raise ValueError("حذف ردیف بر اساس گمشدگی ساختاری نیازمند تأیید صریح خطر سوگیری انتخاب است.")
        return result.loc[~mask].copy(), {"removed_positions": frame.index[mask].tolist(), "affected_cells": int(mask.sum() * len(frame.columns)),
            "warnings": ["حذف بر پایهٔ گمشدگی ساختاری پرسش‌نامه می‌تواند افراد واجد شرایط متفاوت را حذف و سوگیری انتخاب ایجاد کند؛ گمشده به معنی خیر نیست." ] if structural else [],
            "structural_missingness_columns": structural}
    if strategy == "drop_columns":
        threshold = operation.get("threshold", 50)
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or not 0 <= threshold <= 100:
            raise ValueError("آستانه باید بین صفر و صد باشد.")
        removed = [c for c in columns if len(frame) and frame[c].isna().mean() * 100 > threshold]
        if len(removed) == len(frame.columns):
            raise ValueError("حذف همهٔ ستون‌ها مجاز نیست.")
        return result.drop(columns=removed), {"removed_columns": removed, "affected_cells": len(frame) * len(removed), "affected_positions": frame.index.tolist() if removed else []}
    if strategy not in {"mean", "median", "mode", "constant"}:
        raise ValueError("راهبرد گمشدگی ناشناخته است.")
    metadata = column_roles(frame, mapping, roles)
    if any(metadata[c]["role"] in {"identifier", "survey_design", "survey_weight", "count"} for c in columns):
        raise ValueError("جای‌گذاری شناسه، وزن یا متغیر طراحی پیمایش و شمارنده مجاز نیست؛ شناسه نباید کسری شود.")
    if strategy in {"mean", "median"} and any(metadata[c]["role"] not in {"continuous", "unclassified_numeric"} for c in columns):
        raise ValueError("کد دسته‌ای اندازه‌گیری پیوسته نیست؛ جای‌گذاری آماری عددی مجاز نیست.")
    if protected_columns(frame, mapping, protected, roles).intersection(columns):
        raise ValueError("جای‌گذاری در متغیرهای پرسش‌نامه یا گمشدگی ساختاری محافظت‌شده مجاز نیست؛ کدهای پاسخ باید حفظ شوند.")
    if operation.get("confirm_medical_risk") is not True:
        raise ValueError("جای‌گذاری به تأیید صریح خطر تغییر تفسیر پژوهشی نیاز دارد.")
    fills, positions, cells = {}, set(), 0
    for column in columns:
        series = result[column]
        mask = series.isna()
        if strategy in {"mean", "median"}:
            if not pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
                raise ValueError("میانگین و میانه فقط برای ستون عددی مجاز است.")
            finite = series.where(~series.isin([float("inf"), float("-inf")]))
            value = getattr(finite, strategy)()
        elif strategy == "mode":
            if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series) and metadata[column]["role"] != "categorical":
                raise ValueError("نما فقط برای ستون دسته‌ای مجاز است.")
            modes = series.mode(dropna=True)
            value = modes.iloc[0] if len(modes) else None
        else:
            value = operation.get("value")
            if value is None or not isinstance(value, (str, int, float, bool)) or (isinstance(value, float) and not math.isfinite(value)):
                raise ValueError("مقدار ثابت باید یک مقدار صریح و متناهی باشد.")
            if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series) and (isinstance(value, (str, bool)) or not isinstance(value, (int, float))):
                raise ValueError("مقدار ثابت برای ستون عددی باید عدد باشد.")
            if pd.api.types.is_bool_dtype(series) and not isinstance(value, bool):
                raise ValueError("مقدار ثابت برای ستون منطقی باید true یا false باشد.")
        if value is None or pd.isna(value):
            fills[column] = {"value": None, "filled": 0, "note": "No observed value; missing values retained."}
            continue
        if pd.api.types.is_numeric_dtype(series) and not math.isfinite(float(value)):
            raise ValueError("برآورد جای‌گذاری عددی متناهی نیست؛ مقیاس داده را بررسی کنید.")
        if isinstance(series.dtype, pd.CategoricalDtype) and value not in series.cat.categories:
            series = series.cat.add_categories([value])
        if strategy in {"mean", "median", "constant"} and pd.api.types.is_integer_dtype(series) and isinstance(value, (int, float)) and float(value) % 1:
            series = series.astype("Float64")
        result[column] = series.fillna(value)
        count = int(mask.sum())
        cells += count
        positions.update(frame.index[mask].tolist())
        fills[column] = {"value": scalar(value), "filled": count}
    return result, {"affected_cells": cells, "affected_positions": sorted(positions), "fills": fills}
