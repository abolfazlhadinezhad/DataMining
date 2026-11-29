"""Initial quality checks and a separate canonical view, without row deletion."""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .nhanes_loader import NhanesDataError, average_readings, recode_questionnaire
from .schema import READING_PREFIXES, SCHEMA, Selection, normalize_name, reading_group


@dataclass
class ValidationResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    canonical: pd.DataFrame = field(default_factory=pd.DataFrame)
    conversions: dict[str, int] = field(default_factory=dict)

    @property
    def valid(self) -> bool:
        return not self.errors


def quality_summary(frame: pd.DataFrame) -> dict:
    numeric = sum(pd.api.types.is_numeric_dtype(frame[column]) and not pd.api.types.is_bool_dtype(frame[column]) for column in frame)
    return {
        "rows": len(frame), "columns": len(frame.columns),
        "numeric_columns": numeric, "categorical_columns": len(frame.columns) - numeric,
        "duplicate_rows": int(frame.duplicated().sum()),
        "profile": pd.DataFrame({
            "ستون": list(frame.columns), "نوع داده": [str(frame[column].dtype) for column in frame],
            "مقدار گمشده": frame.isna().sum().to_numpy(),
            "درصد گمشده": (frame.isna().mean() * 100).to_numpy(),
        }),
    }


def numeric_series(series: pd.Series) -> tuple[pd.Series, int]:
    if pd.api.types.is_datetime64_any_dtype(series) or pd.api.types.is_timedelta64_dtype(series) or pd.api.types.is_bool_dtype(series):
        return pd.Series(np.nan, index=series.index), int(series.notna().sum())
    numeric = pd.to_numeric(series, errors="coerce")
    invalid = int((series.notna() & (numeric.isna() | ~np.isfinite(numeric))).sum())
    return numeric.where(np.isfinite(numeric)), invalid


def validate_mapping(frame: pd.DataFrame, mapping: dict[str, Selection]) -> ValidationResult:
    result = ValidationResult(canonical=pd.DataFrame(index=frame.index))
    if frame.empty:
        result.errors.append("جدول خالی است؛ ابتدا یک مجموعه‌دادهٔ دارای ردیف وارد کنید.")
    used = {}
    for canonical, selection in mapping.items():
        if canonical not in SCHEMA:
            result.errors.append("نگاشت شامل نام استاندارد ناشناخته است.")
            continue
        if selection is None:
            continue
        columns = selection if isinstance(selection, tuple) else (selection,)
        if not columns or any(column not in frame for column in columns):
            result.errors.append(f"ستون مبدأ برای «{SCHEMA[canonical].label}» در جدول موجود نیست.")
            continue
        if isinstance(selection, tuple) and (len(selection) < 2 or selection != reading_group(list(frame.columns), canonical)):
            result.errors.append(f"گروه خوانش‌ها برای «{SCHEMA[canonical].label}» معتبر نیست.")
            continue
        for column in columns:
            if column in used:
                result.errors.append(f"ستون «{column}» هم‌زمان به دو فیلد متفاوت نگاشت شده است.")
            used[column] = canonical
    for canonical, definition in SCHEMA.items():
        if definition.required and mapping.get(canonical) is None:
            result.errors.append(f"انتخاب ستون «{definition.label}» الزامی است.")
    if result.errors:
        return result

    for canonical, definition in SCHEMA.items():
        selection = mapping.get(canonical)
        if selection is None:
            continue
        invalid = 0
        if isinstance(selection, tuple):
            prefix = READING_PREFIXES[canonical]
            temporary = pd.DataFrame(index=frame.index)
            for number in (1, 2, 3):
                if number <= len(selection):
                    temporary[f"{prefix}{number}"], count = numeric_series(frame[selection[number - 1]])
                    invalid += count
                else:
                    temporary[f"{prefix}{number}"] = np.nan
            values = average_readings(temporary, prefix)
        elif definition.numeric:
            values, invalid = numeric_series(frame[selection])
            if pd.api.types.is_bool_dtype(frame[selection]):
                result.errors.append(f"«{definition.label}» نباید از ستون منطقی درست/نادرست گرفته شود.")
        else:
            values = frame[selection].copy()
            if normalize_name(selection) in {"bpq020", "bpq150"} and canonical in {"hypertension_self_reported", "taking_bp_medication"}:
                try:
                    numeric, invalid = numeric_series(values)
                    values = recode_questionnaire(numeric)
                except NhanesDataError:
                    result.errors.append("کد پرسش‌نامهٔ NHANES معتبر نیست؛ فقط ۱، ۲، ۷، ۹ یا مقدار گمشده مجاز است.")
        result.conversions[canonical] = invalid
        if invalid:
            result.warnings.append(f"«{definition.label}»: {invalid:,} مقدار قابل تبدیل به عدد متناهی نیست؛ فقط در پیش‌نمایش استاندارد گمشده نمایش داده می‌شود.")
        result.canonical[canonical] = values
        if definition.required and not (pd.to_numeric(values, errors="coerce") > 0).any():
            result.errors.append(f"«{definition.label}» هیچ مقدار عددی مثبت و قابل استفاده‌ای ندارد.")
        missing = int(values.isna().sum())
        if missing:
            result.warnings.append(f"«{definition.label}»: {missing:,} مقدار گمشده در پیش‌نمایش استاندارد وجود دارد.")

    canonical = result.canonical
    if "participant_id" in canonical:
        identifiers = canonical.participant_id.dropna()
        duplicates = int(identifiers.duplicated(keep=False).sum())
        if duplicates:
            result.warnings.append(f"شناسهٔ تکراری: {duplicates:,} ردیف دارای شناسهٔ تکرارشده است؛ هیچ ردیفی حذف نشد.")
        if canonical.participant_id.isna().any():
            result.warnings.append("بعضی شناسه‌های شرکت‌کنندگان گمشده‌اند.")
    duplicates = int(frame.duplicated().sum())
    if duplicates:
        result.warnings.append(f"{duplicates:,} ردیف کاملاً تکراری در دادهٔ اصلی وجود دارد؛ هیچ ردیفی حذف نشد.")
    # Numerical consistency checks, not diagnosis thresholds or outlier removal.
    for name in (name for name, definition in SCHEMA.items() if definition.numeric and name in canonical):
        values = canonical[name]
        suspicious = (values < 0) if name == "age" else (values <= 0)
        if name == "systolic_bp":
            suspicious |= values > 300  # Phase 2 CDC recording limit, not a diagnosis.
        if suspicious.any():
            result.warnings.append(f"«{SCHEMA[name].label}»: {int(suspicious.sum()):,} مقدار نیازمند بازبینی عددی یا واحد اندازه‌گیری است؛ مقادیر حفظ شدند.")
    if {"systolic_bp", "diastolic_bp"}.issubset(canonical):
        if (canonical.systolic_bp <= canonical.diastolic_bp).any():
            result.warnings.append("در برخی ردیف‌ها سیستولیک از دیاستولیک بیشتر نیست؛ این ردیف‌ها حفظ شدند و نیازمند بازبینی‌اند.")
        if not ((canonical.systolic_bp > 0) & (canonical.diastolic_bp > 0)).any():
            result.warnings.append("هیچ ردیفی هر دو فشار خون مثبت را هم‌زمان ندارد؛ کاربرد تحلیلی باید بازبینی شود.")
    return result
