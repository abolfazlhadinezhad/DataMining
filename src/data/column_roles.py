"""Scientific column roles are independent of numeric storage dtypes."""

import pandas as pd

from .nhanes_loader import QUESTIONNAIRE_FEATURES
from .schema import SCHEMA, READING_PREFIXES, normalize_name


ROLES = {"identifier", "continuous", "categorical", "questionnaire", "survey_design", "survey_weight", "count", "unclassified_numeric", "other"}
LOCKED = {"identifier", "questionnaire", "survey_design", "survey_weight", "categorical", "count"}


def column_roles(frame, mapping=None, overrides=None):
    mapping, overrides = mapping or {}, overrides or {}
    if not isinstance(overrides, dict) or any(c not in frame or r not in ROLES for c, r in overrides.items()):
        raise ValueError("فرادادهٔ نقش ستون معتبر نیست.")
    identifiers = {normalize_name(s) for s in SCHEMA["participant_id"].aliases}
    questionnaire = {normalize_name(c) for c in QUESTIONNAIRE_FEATURES}
    categorical = {normalize_name(s) for s in SCHEMA["gender"].aliases} | {"ridreth3"}
    continuous = {normalize_name(s) for field, definition in SCHEMA.items() if definition.numeric for s in definition.aliases}
    continuous |= {"pulsepressure", "meanarterialpressure", "bmxarmc", "indfmpir"}
    continuous |= {normalize_name(f"{prefix}{i}") for prefix in READING_PREFIXES.values() for i in (1, 2, 3)}
    mapped = {}
    for field, selection in mapping.items():
        sources = selection if isinstance(selection, (list, tuple)) else [selection]
        for source in sources:
            if source in frame and field in SCHEMA:
                mapped[source] = "identifier" if field == "participant_id" else "continuous" if SCHEMA[field].numeric else "questionnaire" if field in {"hypertension_self_reported", "taking_bp_medication"} else "categorical"
    result = {}
    for column in frame:
        name = normalize_name(column)
        role = "unclassified_numeric" if pd.api.types.is_numeric_dtype(frame[column]) else "other"
        basis = "Storage dtype only; researcher review required"
        if name in continuous:
            role, basis = "continuous", "Known measurement field"
        if name in categorical:
            role, basis = "categorical", "Known categorical field"
        if name in {"bpreadingscount", "pulsereadingscount"}:
            role, basis = "count", "Discrete reading count"
        if name in {"sdmvstra", "sdmvpsu"}:
            role, basis = "survey_design", "NHANES survey design metadata"
        if name.startswith(("wtmec", "wtint")):
            role, basis = "survey_weight", "NHANES sampling weight"
        if name.startswith("bpq") or name in questionnaire:
            role, basis = "questionnaire", "Questionnaire response / skip logic"
        if column in mapped and role not in LOCKED:
            role, basis = mapped[column], "Explicit canonical mapping"
        if name in identifiers or mapped.get(column) == "identifier":
            role, basis = "identifier", "Participant identifier; no statistical imputation"
        if pd.api.types.is_bool_dtype(frame[column]) and role not in LOCKED:
            role, basis = "categorical", "Boolean categorical values"
        if role == "other" and (pd.api.types.is_string_dtype(frame[column]) or isinstance(frame[column].dtype, pd.CategoricalDtype)):
            role = "categorical"
        if column in overrides:
            if role in LOCKED and basis != "Storage dtype only; researcher review required" and overrides[column] != role:
                raise ValueError("نقش شناسه، کد دسته‌ای، پرسش‌نامه یا طراحی پیمایش قابل تبدیل ضمنی به اندازه‌گیری پیوسته نیست.")
            role, basis = overrides[column], "Explicit researcher role declaration"
        result[column] = {"role": role, "basis": basis}
    return result


def screening_columns(frame, columns=None, *, mapping=None, roles=None):
    metadata = column_roles(frame, mapping, roles)
    selected = [c for c, m in metadata.items() if m["role"] == "continuous" and pd.api.types.is_numeric_dtype(frame[c]) and not pd.api.types.is_bool_dtype(frame[c])] if columns is None else columns
    if not isinstance(selected, list) or len(set(selected)) != len(selected):
        raise ValueError("ستون‌های غربالگری باید فهرست یکتا باشند.")
    for column in selected:
        if column not in frame or not pd.api.types.is_numeric_dtype(frame[column]) or pd.api.types.is_bool_dtype(frame[column]):
            raise ValueError("ستون‌های IQR باید عددی باشند.")
        if metadata[column]["role"] not in {"continuous", "unclassified_numeric"}:
            raise ValueError("IQR برای شناسه، کد دسته‌ای یا متغیر طراحی و وزن پیمایش مجاز نیست.")
    return selected
