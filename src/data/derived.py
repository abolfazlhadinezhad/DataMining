"""Reconcile existing Phase 2 features and reject stale analytical inputs."""

import numpy as np
import pandas as pd

from .measurement_metadata import column_unit, compatible_units, validate_units
from .nhanes_loader import MEASUREMENT_DEPENDENCIES, calculate_measurement_features


def raw_dependencies(feature):
    result = []
    for dependency in MEASUREMENT_DEPENDENCIES[feature]:
        result.extend(raw_dependencies(dependency) if dependency in MEASUREMENT_DEPENDENCIES else [dependency])
    return list(dict.fromkeys(result))


def managed_features(frame, source_type="uploaded", declared=None):
    if declared is not None:
        if not isinstance(declared, list) or any(c not in MEASUREMENT_DEPENDENCIES for c in declared):
            raise ValueError("وابستگی مشتق‌شدهٔ ناشناخته است.")
    raw = {d for feature in MEASUREMENT_DEPENDENCIES for d in raw_dependencies(feature)}
    return list(MEASUREMENT_DEPENDENCIES) if source_type == "builtin_nhanes" else [c for c in MEASUREMENT_DEPENDENCIES if c in (declared or []) or (c in frame and raw.intersection(frame.columns))]


def assess_derived(frame, *, source_type="uploaded", features=None, mapping=None, units=None, column_units=None, reconcile=False):
    names = managed_features(frame, source_type, features)
    mapping = mapping or {}
    units = validate_units(mapping, units or {}, source_type)
    result = frame.copy(deep=True) if reconcile else frame
    raw = list(dict.fromkeys(d for name in MEASUREMENT_DEPENDENCIES for d in raw_dependencies(name)))
    expected = calculate_measurement_features(frame.reindex(columns=raw)) if names else None
    statuses = {}
    for name in names:
        missing = list(dict.fromkeys(d for d in [*MEASUREMENT_DEPENDENCIES[name], *raw_dependencies(name)] if d not in frame))
        groups = [[d for d in raw_dependencies(name) if d.startswith(prefix)] for prefix in ("BPXOSY", "BPXODI", "BPXOPLS")]
        unit_problem = None
        derived_unit = "count" if name.endswith("count") else None
        for group in groups:
            if group:
                metadata = [column_unit(c, mapping, units, column_units, source_type) for c in group]
                ok, reason = compatible_units(metadata)
                if not ok:
                    unit_problem = reason
                elif not name.endswith("count"):
                    derived_unit = metadata[0]["unit"]
        if name in {"pulse_pressure", "mean_arterial_pressure"}:
            ok, reason = compatible_units([column_unit(c, mapping, units, column_units, source_type) for c in raw_dependencies(name)])
            if not ok:
                unit_problem = reason
        declared_unit = column_unit(name, mapping, units, column_units, source_type)
        if declared_unit["confirmed"] and derived_unit is not None and declared_unit["unit"] != derived_unit:
            unit_problem = "incompatible_derived_unit"
        unavailable_dependencies = [d for d in MEASUREMENT_DEPENDENCIES[name] if d in statuses and statuses[d]["status"] == "unavailable"]
        reason = "missing_source_columns" if missing else "unavailable_dependency" if unavailable_dependencies else unit_problem
        if name not in frame:
            statuses[name] = {"status": "unavailable", "reason": "removed_feature_column", "missing_source_columns": missing, "changed_original_positions": []}
            continue
        target = pd.Series(pd.NA, index=frame.index, dtype="Int64") if reason and name.endswith("count") else pd.Series(np.nan, index=frame.index) if reason else expected[name]
        current = pd.to_numeric(frame[name], errors="coerce").astype("float64")
        target_numeric = target.astype("float64")
        exact_equal = (current.eq(target_numeric) | (frame[name].isna() & target.isna())).fillna(False)
        equal = exact_equal.copy()
        # Float serialization may differ by one representable unit in historical
        # CSVs. Counts are exact; means use a strict numerical round-trip tolerance.
        if not name.endswith("count"):
            equal |= pd.Series(np.isclose(current, target_numeric, rtol=1e-14, atol=0, equal_nan=False), index=frame.index)
        changed = frame.index[~(exact_equal if reconcile else equal)].tolist()
        if reconcile:
            result[name] = target
        statuses[name] = {"status": "unavailable" if reason else "consistent" if reconcile or not changed else "inconsistent",
                          "reason": reason, "missing_source_columns": missing,
                          "unit": derived_unit,
                          "unavailable_dependencies": unavailable_dependencies,
                          "changed_original_positions": changed, "dependencies": list(MEASUREMENT_DEPENDENCIES[name])}
    report = {"features": statuses, "managed_features": names,
              "analytical_ready": all(s["status"] == "consistent" for s in statuses.values()),
              "reconciled": reconcile, "formula_version": "phase2-exact-v1"}
    return result, report


def require_consistent_features(frame, *, required_features=None, **options):
    _, report = assess_derived(frame, **options)
    required = report["managed_features"] if required_features is None else required_features
    if not isinstance(required, (list, tuple)) or any(not isinstance(c, str) for c in required):
        raise ValueError("فهرست متغیرهای لازم برای تحلیل معتبر نیست.")
    invalid = [c for c in required if c not in frame or (c in report["features"] and report["features"][c]["status"] != "consistent")]
    if invalid:
        raise ValueError("فعال‌سازی تحلیلی مسدود شد؛ متغیرهای مشتق‌شدهٔ ناسازگار یا ناموجود: " + "، ".join(invalid))
    return report
