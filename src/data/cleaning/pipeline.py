"""Ordered, reproducible transformations of an independent full-table copy."""

from dataclasses import dataclass
import json
import math

import pandas as pd

from ..profiling import check_frame, profile_dataframe
from ..validation import validate_dataframe
from ..derived import assess_derived, managed_features
from .duplicates import duplicate_report, remove_duplicates
from .invalid_values import handle_invalid
from .missing_values import handle_missing
from .outliers import handle_outliers, screen_iqr


ENGINE_VERSION = 3
CONFIGURATION_VERSION = 1
ALLOWED = {
    "missing": {"type", "strategy", "columns", "threshold", "value", "confirmed", "confirm_medical_risk"},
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
    if not isinstance(config, dict) or set(config) - {"schema_version", "operations", "units", "numeric_columns", "technical_ranges", "protected_columns", "missing_threshold", "iqr_multiplier", "outlier_columns", "column_roles", "column_units", "measurement_pairs", "derived_features"}:
        raise CleaningError("گزینهٔ ناشناخته در پیکربندی وجود دارد.")
    config.setdefault("schema_version", CONFIGURATION_VERSION)
    config.setdefault("operations", [])
    if type(config["schema_version"]) is not int or config["schema_version"] != CONFIGURATION_VERSION or not isinstance(config["operations"], list) or len(config["operations"]) > 50:
        raise CleaningError("نسخه یا تعداد عملیات پیکربندی معتبر نیست.")
    for key, default in (("missing_threshold", 50), ("iqr_multiplier", 1.5)):
        value = config.get(key, default)
        if type(value) not in (int, float) or not math.isfinite(value) or (key == "missing_threshold" and not 0 <= value <= 100) or (key == "iqr_multiplier" and value <= 0):
            raise CleaningError("آستانهٔ گمشدگی یا ضریب IQR معتبر نیست.")
    for key in ("numeric_columns", "protected_columns", "outlier_columns"):
        if key in config and (not isinstance(config[key], list) or any(not isinstance(c, str) for c in config[key]) or len(set(config[key])) != len(config[key])):
            raise CleaningError("فهرست ستون‌ها معتبر نیست.")
    for key in ("units", "technical_ranges", "column_roles", "column_units"):
        if key in config and not isinstance(config[key], dict):
            raise CleaningError("واحدها و بازه‌ها باید شیء JSON باشند.")
    if "measurement_pairs" in config and (not isinstance(config["measurement_pairs"], list) or any(not isinstance(p, dict) or set(p) != {"systolic", "diastolic"} or any(not isinstance(c, str) for c in p.values()) for p in config["measurement_pairs"])):
        raise CleaningError("فرادادهٔ جفت خوانش‌ها معتبر نیست.")
    for op in config["operations"]:
        if not isinstance(op, dict) or not isinstance(op.get("type"), str) or op["type"] not in ALLOWED or set(op) - ALLOWED[op["type"]]:
            raise CleaningError("عملیات یا پارامتر ناشناخته در خط لوله وجود دارد.")
        if "columns" in op and (not isinstance(op["columns"], list) or any(not isinstance(c, str) for c in op["columns"]) or len(set(op["columns"])) != len(op["columns"])):
            raise CleaningError("ستون‌های عملیات باید فهرست نام‌های یکتا باشند.")
        for key in ("confirmed", "confirm_medical_risk"):
            if key in op and type(op[key]) is not bool:
                raise CleaningError("تأیید عملیات باید مقدار منطقی صریح باشد.")
    return config


def quality_report(frame, mapping, config, source_type, *, original_positions=None, derived_features=None):
    profile = profile_dataframe(frame, missing_threshold=config.get("missing_threshold", 50), mapping=mapping,
        roles={c: r for c, r in config.get("column_roles", {}).items() if c in frame})
    validation = validate_dataframe(frame, mapping, units=config.get("units"),
        numeric_columns=[c for c in config.get("numeric_columns", []) if c in frame],
        technical_ranges={c: r for c, r in config.get("technical_ranges", {}).items() if c in frame}, source_type=source_type,
        column_units={c: m for c, m in config.get("column_units", {}).items() if c in frame},
        measurement_pairs=[p for p in config.get("measurement_pairs", []) if all(c in frame for c in p.values())])
    for issue in validation["issues"]:
        issue["position_space"] = "operation_input"
        issue["original_positions"] = [original_positions[p] for p in issue["positions"]] if original_positions is not None else None
    screening_config = {**config, "column_roles": {c: r for c, r in config.get("column_roles", {}).items() if c in frame}}
    if "outlier_columns" in config:
        screening_config["outlier_columns"] = [c for c in config["outlier_columns"] if c in frame]
    operation = next((op for op in config.get("operations", []) if op["type"] == "outliers"), {})
    screening_operation = {"action": "flag", **{k: v for k, v in operation.items() if k in {"columns", "multiplier"}}}
    if "columns" in screening_operation:
        screening_operation["columns"] = [c for c in screening_operation["columns"] if c in frame]
    _, screening = handle_outliers(frame, screening_operation, mapping, configuration=screening_config, original_positions=original_positions)
    _, derived = assess_derived(frame, source_type=source_type, features=derived_features,
        mapping=mapping, units=config.get("units"), column_units=config.get("column_units"))
    return {"profile": profile, "duplicates": duplicate_report(frame, mapping), "validation": validation,
            "outliers": screening["screening"], "derived_consistency": derived,
            "dtypes": {c: str(t) for c, t in frame.dtypes.items()}}


def execute_pipeline(frame, configuration, mapping=None, *, source_type="uploaded"):
    check_frame(frame)
    config = validate_configuration(configuration)
    mapping = mapping or {}
    for key in ("numeric_columns", "protected_columns", "outlier_columns", "column_roles", "column_units"):
        if any(c not in frame for c in config.get(key, [])):
            raise CleaningError("ستون انتخاب‌شدهٔ پیکربندی در دادهٔ اصلی وجود ندارد.")
    if any(not pd.api.types.is_numeric_dtype(frame[c]) or pd.api.types.is_bool_dtype(frame[c]) for c in config.get("outlier_columns", [])):
        raise CleaningError("ستون‌های غربالگری IQR باید عددی باشند.")
    work = frame.copy(deep=True).reset_index(drop=True)
    original_columns = list(work)
    features = managed_features(work, source_type, config.get("derived_features"))
    before = quality_report(work, mapping, config, source_type, original_positions=work.index.tolist(), derived_features=features)
    work, initial_reconciliation = assess_derived(work, source_type=source_type, features=features, mapping=mapping,
        units=config.get("units"), column_units=config.get("column_units"), reconcile=True)
    audit = []
    for index, op in enumerate(config["operations"]):
        try:
            dimensions = list(work.shape)
            input_positions = work.index.tolist()
            input_offsets = {position: offset for offset, position in enumerate(input_positions)}
            fingerprint = pd.util.hash_pandas_object(work, index=True).to_numpy().tobytes()
            old_columns = list(work)
            if op["type"] == "missing":
                work, details = handle_missing(work, op, mapping, config.get("protected_columns", []),
                    roles={c: r for c, r in config.get("column_roles", {}).items() if c in work})
            elif op["type"] == "duplicates":
                work, details = remove_duplicates(work, op, mapping)
            elif op["type"] == "invalid":
                work, details = handle_invalid(work, op, mapping, units=config.get("units"), source_type=source_type,
                    protected=config.get("protected_columns", []), roles={c: r for c, r in config.get("column_roles", {}).items() if c in work},
                    original_positions=input_positions,
                    column_units={c: m for c, m in config.get("column_units", {}).items() if c in work},
                    measurement_pairs=[p for p in config.get("measurement_pairs", []) if all(c in work for c in p.values())],
                    numeric_columns=[c for c in config.get("numeric_columns", []) if c in work])
            else:
                work, details = handle_outliers(work, op, mapping, configuration=config, original_positions=input_positions)
            work, reconciliation = assess_derived(work, source_type=source_type, features=features, mapping=mapping,
                units=config.get("units"), column_units=config.get("column_units"), reconcile=True)
            details["derived_affected_cells"] = sum(len(s["changed_original_positions"]) for s in reconciliation["features"].values())
            changed = old_columns != list(work) or fingerprint != pd.util.hash_pandas_object(work, index=True).to_numpy().tobytes()
            for key in ("removed_positions", "affected_positions"):
                if key in details:
                    stem = key.removesuffix("_positions")
                    details[stem + "_original_positions"] = details[key]
                    details[stem + "_input_positions"] = [input_offsets[p] for p in details[key]]
            audit.append({"step": index + 1, "operation": op, "input_dimensions": dimensions, "output_dimensions": list(work.shape), "changed": changed,
                "input_original_row_positions": input_positions, "derived_reconciliation": reconciliation, **details})
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            raise CleaningError(f"عملیات {index + 1} کامل نشد: {exc}") from exc
    output_positions = work.index.tolist()
    work = work.reset_index(drop=True)
    after = quality_report(work, mapping, config, source_type, original_positions=output_positions, derived_features=features)
    return CleaningResult(work, config, {"schema_version": ENGINE_VERSION, "original_columns": original_columns,
        "column_mapping": mapping, "source_type": source_type, "before": before, "after": after,
        "operations": audit, "output_original_row_positions": output_positions,
        "engine_version": ENGINE_VERSION, "initial_derived_reconciliation": initial_reconciliation,
        "limitations": ["Descriptive quality statistics are unweighted, not nationally representative estimates.",
                         "Flags are technical/statistical screening, not diagnosis.",
                         "Existing Phase 2 measurement features are reconciled after every operation; unavailable dependencies block required analytical features.",
                         "Deterministic mode uses the first Pandas-sorted mode in a tie; all-missing columns remain missing."]})
