"""Exact row duplicates and repeated identifiers are different concepts."""

import pandas as pd


def participant_column(frame, mapping=None):
    selection = (mapping or {}).get("participant_id")
    if isinstance(selection, str) and selection in frame:
        return selection
    return next((c for c in ("participant_id", "SEQN") if c in frame), None)


def duplicate_report(frame, mapping=None, columns=None):
    if columns is not None and (not columns or any(c not in frame for c in columns)):
        raise ValueError("ستون‌های بررسی تکرار معتبر نیستند.")
    exact = frame.duplicated(subset=columns, keep=False)
    identifier = participant_column(frame, mapping)
    repeated = frame[identifier].notna() & frame[identifier].duplicated(keep=False) if identifier else pd.Series(False, index=frame.index)
    return {"exact_extra_rows": int(frame.duplicated(subset=columns).sum()),
            "exact_positions": exact.to_numpy().nonzero()[0].tolist(), "participant_column": identifier,
            "duplicate_id_records": int(repeated.sum()),
            "duplicate_id_count": int(frame.loc[repeated, identifier].nunique()) if identifier else 0,
            "participant_positions": repeated.to_numpy().nonzero()[0].tolist()}


def remove_duplicates(frame, operation, mapping=None):
    if operation.get("confirmed") is not True:
        raise ValueError("حذف تکرار به تأیید صریح نیاز دارد.")
    kind = operation.get("kind", "exact")
    keep = operation.get("keep", "first")
    if keep not in ("first", "last"):
        raise ValueError("انتخاب رکورد باقی‌مانده معتبر نیست.")
    columns = operation.get("columns") or None
    duplicate_report(frame, mapping, columns)
    if kind == "participant":
        column = participant_column(frame, mapping)
        if column is None:
            raise ValueError("ستون شناسه موجود نیست.")
        mask = frame[column].notna() & frame[column].duplicated(keep=keep)
    elif kind == "exact":
        mask = frame.duplicated(subset=columns, keep=keep)
    else:
        raise ValueError("نوع تکرار ناشناخته است.")
    return frame.loc[~mask].copy(), {"removed_positions": frame.index[mask].tolist(), "affected_cells": int(mask.sum() * len(frame.columns))}
