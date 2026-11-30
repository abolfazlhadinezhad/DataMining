"""IQR statistical screening, never medical diagnosis or automatic deletion."""

import math

import pandas as pd

from ..dataset_validation import numeric_series
from ..profiling import scalar


def screen_iqr(frame, columns=None, multiplier=1.5):
    if isinstance(multiplier, bool) or not isinstance(multiplier, (int, float)) or not math.isfinite(multiplier) or multiplier <= 0:
        raise ValueError("ضریب IQR باید مثبت و متناهی باشد.")
    columns = columns if columns is not None else [c for c in frame if pd.api.types.is_numeric_dtype(frame[c]) and not pd.api.types.is_bool_dtype(frame[c])]
    if any(c not in frame or not pd.api.types.is_numeric_dtype(frame[c]) or pd.api.types.is_bool_dtype(frame[c]) for c in columns):
        raise ValueError("ستون‌های IQR باید عددی باشند.")
    bounds, flags, positions = [], [], set()
    for column in columns:
        values, _ = numeric_series(frame[column])
        observed = values.dropna()
        if len(observed) < 4:
            bounds.append({"column": column, "lower": None, "upper": None, "flagged": 0, "note": "Fewer than four finite observations; screening skipped."})
            continue
        q1, q3 = observed.quantile([.25, .75])
        low, high = q1 - multiplier * (q3 - q1), q3 + multiplier * (q3 - q1)
        if not math.isfinite(low) or not math.isfinite(high):
            raise ValueError("محاسبهٔ حدود IQR سرریز کرده است؛ مقیاس داده و ضریب را بررسی کنید.")
        mask = (values < low) | (values > high)
        bounds.append({"column": column, "q1": scalar(q1), "q3": scalar(q3), "lower": scalar(low), "upper": scalar(high), "flagged": int(mask.sum())})
        for pos in mask.to_numpy().nonzero()[0]:
            positions.add(int(pos))
            flags.append({"position": int(pos), "column": column, "value": scalar(frame[column].iloc[pos]), "lower": scalar(low), "upper": scalar(high)})
    return {"multiplier": multiplier, "bounds": bounds, "flags": flags, "flagged_cells": len(flags),
            "positions": sorted(positions), "flagged_rows": len(positions),
            "flagged_percent": 100 * len(positions) / len(frame) if len(frame) else 0.0,
            "note": "Statistical screening only. Extreme observations may be valid. No medical diagnosis."}


def handle_outliers(frame, operation):
    report = screen_iqr(frame, operation.get("columns"), operation.get("multiplier", 1.5))
    action = operation.get("action", "flag")
    if action == "flag":
        return frame.copy(deep=True), {"affected_cells": 0, "screening": report}
    if action != "remove" or operation.get("confirmed") is not True:
        raise ValueError("حذف دادهٔ پرت به انتخاب و تأیید صریح نیاز دارد.")
    removed = frame.index[report["positions"]].tolist()
    return frame.drop(index=removed).copy(), {"removed_positions": removed, "affected_cells": len(removed) * len(frame.columns), "screening": report}
