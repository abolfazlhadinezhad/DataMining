"""Flag invalid numeric cells, or explicitly replace selected cells with NA."""

import pandas as pd

from ..column_roles import column_roles
from ..validation import validate_dataframe
from .missing_values import protected_columns


def handle_invalid(frame, operation, mapping=None, *, protected=(), roles=None, original_positions=None, **validation_options):
    report = validate_dataframe(frame, mapping, **validation_options)
    for issue in report["issues"]:
        issue["position_space"] = "operation_input"
        issue["original_positions"] = [original_positions[p] for p in issue["positions"]] if original_positions is not None else None
    action = operation.get("action", "flag")
    if action == "flag":
        return frame.copy(deep=True), {"affected_cells": 0, "validation": report}
    if action != "set_missing" or operation.get("confirmed") is not True:
        raise ValueError("تغییر مقدار نامعتبر به انتخاب و تأیید صریح نیاز دارد.")
    columns, codes = operation.get("columns", []), operation.get("codes", [])
    if not columns or any(c not in frame for c in columns) or not codes or set(codes) - {"non_numeric", "infinite", "negative", "zero"}:
        raise ValueError("ستون‌ها و قواعد فنی تغییر به گمشده را صریح انتخاب کنید.")
    metadata = column_roles(frame, mapping, roles)
    if any(metadata[c]["role"] == "identifier" for c in columns):
        raise ValueError("شناسهٔ شرکت‌کننده نباید به مقدار گمشده تبدیل شود.")
    if protected_columns(frame, mapping, protected, roles).intersection(columns):
        raise ValueError("پاسخ‌های پرسش‌نامه و متغیرهای ساختاری محافظت‌شده قابل تبدیل ضمنی به گمشده نیستند.")
    result, changed = frame.copy(deep=True), set()
    for issue in report["issues"]:
        if issue["column"] not in columns or issue["code"] not in codes:
            continue
        column = issue["column"]
        positions = issue["positions"]
        if pd.api.types.is_integer_dtype(result[column]):
            result[column] = result[column].astype("Int64")
        result.loc[result.index[positions], column] = pd.NA
        changed.update((int(frame.index[p]), column) for p in positions)
    return result, {"affected_cells": len(changed), "affected_positions": sorted({p for p, _ in changed}), "changed_cells": [{"position": p, "original_position": p, "position_space": "original_source", "column": c} for p, c in sorted(changed)]}
