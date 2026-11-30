"""Ordered, reproducible transformations of an independent full-table copy."""

from dataclasses import dataclass
import json
import math

import pandas as pd

from ..profiling import check_frame, profile_dataframe
from ..validation import validate_dataframe
from .duplicates import duplicate_report, remove_duplicates
from .invalid_values import handle_invalid
from .missing_values import handle_missing
from .outliers import handle_outliers, screen_iqr


ENGINE_VERSION = 1
ALLOWED = {
    "missing": {"type", "strategy", "columns", "threshold", "value", "confirm_medical_risk"},
    "duplicates": {"type", "kind", "columns", "keep", "confirmed"},
    "invalid": {"type", "action", "columns", "codes", "confirmed"},
    "outliers": {"type", "action", "columns", "multiplier", "confirmed"},
}


class CleaningError(ValueError):
    """No partial output is returned when a pipeline operation fails."""


@dataclass
class CleaningResult:
    frame: pd.DataFrame
    configuration: dict
    report: dict


def validate_configuration(configuration):
    try:
        config = json.loads(json.dumps(configuration, allow_nan=False))
    except (ValueError, TypeError) as exc:
        raise CleaningError("پیکربندی باید JSON معتبر با مقادیر متناهی باشد.") from exc
    if not isinstance(config, dict) or set(config) - {"schema_version", "operations", "units", "numeric_columns", "technical_ranges", "protected_columns", "missing_threshold", "iqr_multiplier", "outlier_columns"}:
        raise CleaningError("گزینهٔ ناشناخته در پیکربندی وجود دارد.")
    config.setdefault("schema_version", ENGINE_VERSION)
    config.setdefault("operations", [])
    if type(config["schema_version"]) is not int or config["schema_version"] != ENGINE_VERSION or not isinstance(config["operations"], list) or len(config["operations"]) > 50:
        raise CleaningError("نسخه یا تعداد عملیات پیکربندی معتبر نیست.")
    for key, default in (("missing_threshold", 50), ("iqr_multiplier", 1.5)):
        value = config.get(key, default)
        if type(value) not in (int, float) or not math.isfinite(value) or (key == "missing_threshold" and not 0 <= value <= 100) or (key == "iqr_multiplier" and value <= 0):
            raise CleaningError("آستانهٔ گمشدگی یا ضریب IQR معتبر نیست.")
    for key in ("numeric_columns", "protected_columns", "outlier_columns"):
        if key in config and (not isinstance(config[key], list) or any(not isinstance(c, str) for c in config[key]) or len(set(config[key])) != len(config[key])):
            raise CleaningError("فهرست ستون‌ها معتبر نیست.")
    for key in ("units", "technical_ranges"):
        if key in config and not isinstance(config[key], dict):
            raise CleaningError("واحدها و بازه‌ها باید شیء JSON باشند.")
    for op in config["operations"]:
        if not isinstance(op, dict) or not isinstance(op.get("type"), str) or op["type"] not in ALLOWED or set(op) - ALLOWED[op["type"]]:
            raise CleaningError("عملیات یا پارامتر ناشناخته در خط لوله وجود دارد.")
        if "columns" in op and (not isinstance(op["columns"], list) or any(not isinstance(c, str) for c in op["columns"]) or len(set(op["columns"])) != len(op["columns"])):
            raise CleaningError("ستون‌های عملیات باید فهرست نام‌های یکتا باشند.")
        for key in ("confirmed", "confirm_medical_risk"):
            if key in op and type(op[key]) is not bool:
                raise CleaningError("تأیید عملیات باید مقدار منطقی صریح باشد.")
    return config


def quality_report(frame, mapping, config, source_type):
    profile = profile_dataframe(frame, missing_threshold=config.get("missing_threshold", 50))
    validation = validate_dataframe(frame, mapping, units=config.get("units"),
        numeric_columns=[c for c in config.get("numeric_columns", []) if c in frame],
        technical_ranges={c: r for c, r in config.get("technical_ranges", {}).items() if c in frame}, source_type=source_type)
    # Questionnaire codes, identifiers and survey design categories are excluded
    # from default continuous-variable screening, but remain explicitly selectable.
    from .missing_values import protected_columns
    from .duplicates import participant_column
    excluded = protected_columns(frame, mapping, config.get("protected_columns", [])) | {participant_column(frame, mapping), "SDMVSTRA", "SDMVPSU", "RIAGENDR", "RIDRETH3", "bp_readings_count", "pulse_readings_count"}
    candidates = config.get("outlier_columns", [c for c in frame if c not in excluded])
    outlier_columns = [c for c in candidates if c in frame and pd.api.types.is_numeric_dtype(frame[c]) and not pd.api.types.is_bool_dtype(frame[c])]
    return {"profile": profile, "duplicates": duplicate_report(frame, mapping), "validation": validation,
            "outliers": screen_iqr(frame, outlier_columns, config.get("iqr_multiplier", 1.5)),
            "dtypes": {c: str(t) for c, t in frame.dtypes.items()}}


def execute_pipeline(frame, configuration, mapping=None, *, source_type="uploaded"):
    check_frame(frame)
    config = validate_configuration(configuration)
    mapping = mapping or {}
    for key in ("numeric_columns", "protected_columns", "outlier_columns"):
        if any(c not in frame for c in config.get(key, [])):
            raise CleaningError("ستون انتخاب‌شدهٔ پیکربندی در دادهٔ اصلی وجود ندارد.")
    if any(not pd.api.types.is_numeric_dtype(frame[c]) or pd.api.types.is_bool_dtype(frame[c]) for c in config.get("outlier_columns", [])):
        raise CleaningError("ستون‌های غربالگری IQR باید عددی باشند.")
    work = frame.copy(deep=True).reset_index(drop=True)
    original_columns = list(work)
    before = quality_report(work, mapping, config, source_type)
    audit = []
    for index, op in enumerate(config["operations"]):
        try:
            dimensions = list(work.shape)
            fingerprint = pd.util.hash_pandas_object(work, index=True).to_numpy().tobytes()
            old_columns = list(work)
            if op["type"] == "missing":
                work, details = handle_missing(work, op, mapping, config.get("protected_columns", []))
            elif op["type"] == "duplicates":
                work, details = remove_duplicates(work, op, mapping)
            elif op["type"] == "invalid":
                work, details = handle_invalid(work, op, mapping, units=config.get("units"), source_type=source_type,
                    protected=config.get("protected_columns", []),
                    numeric_columns=[c for c in config.get("numeric_columns", []) if c in work])
            else:
                work, details = handle_outliers(work, op)
            changed = old_columns != list(work) or fingerprint != pd.util.hash_pandas_object(work, index=True).to_numpy().tobytes()
            audit.append({"step": index + 1, "operation": op, "input_dimensions": dimensions, "output_dimensions": list(work.shape), "changed": changed, **details})
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            raise CleaningError(f"عملیات {index + 1} کامل نشد: {exc}") from exc
    output_positions = work.index.tolist()
    work = work.reset_index(drop=True)
    after = quality_report(work, mapping, config, source_type)
    return CleaningResult(work, config, {"schema_version": ENGINE_VERSION, "original_columns": original_columns,
        "column_mapping": mapping, "source_type": source_type, "before": before, "after": after,
        "operations": audit, "output_original_row_positions": output_positions,
        "limitations": ["Descriptive quality statistics are unweighted, not nationally representative estimates.",
                         "Flags are technical/statistical screening, not diagnosis.",
                         "Existing Phase 2 derived columns are preserved, not recalculated after source edits.",
                         "Deterministic mode uses the first Pandas-sorted mode in a tie; all-missing columns remain missing."]})
