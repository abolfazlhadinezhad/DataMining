"""Canonical field definitions and explicit, conservative column suggestions."""

from dataclasses import dataclass
import re
import unicodedata


@dataclass(frozen=True)
class Field:
    label: str
    aliases: tuple[str, ...]
    unit: str = ""
    required: bool = False
    numeric: bool = False


SCHEMA = {
    "participant_id": Field("شناسهٔ شرکت‌کننده", ("participant_id", "id", "subject_id", "patient_id", "SEQN")),
    "age": Field("سن", ("age", "age_years", "RIDAGEYR"), "سال", numeric=True),
    "gender": Field("جنسیت", ("gender", "sex", "RIAGENDR")),
    "systolic_bp": Field("فشار خون سیستولیک", ("systolic_bp", "systolic", "sbp", "avg_systolic", "BPXSY"), "mmHg", True, True),
    "diastolic_bp": Field("فشار خون دیاستولیک", ("diastolic_bp", "diastolic", "dbp", "avg_diastolic", "BPXDI"), "mmHg", True, True),
    "pulse": Field("نبض", ("pulse", "heart_rate", "bpm", "avg_pulse"), "ضربه در دقیقه", numeric=True),
    "bmi": Field("شاخص تودهٔ بدنی", ("bmi", "BMXBMI"), "kg/m²", numeric=True),
    "weight": Field("وزن", ("weight", "weight_kg", "BMXWT"), "kg", numeric=True),
    "height": Field("قد", ("height", "height_cm", "BMXHT"), "cm", numeric=True),
    "waist_circumference": Field("دور کمر", ("waist_circumference", "waist", "waist_cm", "BMXWAIST"), "cm", numeric=True),
    "hypertension_self_reported": Field("سابقهٔ خوداظهاری فشار خون بالا", ("hypertension_self_reported", "BPQ020")),
    "taking_bp_medication": Field("مصرف داروی فشار خون", ("taking_bp_medication", "BPQ150")),
}
READING_PREFIXES = {"systolic_bp": "BPXOSY", "diastolic_bp": "BPXODI", "pulse": "BPXOPLS"}
# A tuple denotes a derived mean, never an original column name.
Selection = str | tuple[str, ...] | None


def normalize_name(name: str) -> str:
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", name).casefold())


def reading_group(columns: list[str], field: str) -> tuple[str, ...]:
    prefix = READING_PREFIXES.get(field)
    if prefix is None:
        return ()
    result = []
    for number in (1, 2, 3):
        matches = [column for column in columns if normalize_name(column) == normalize_name(f"{prefix}{number}")]
        if len(matches) > 1:
            return ()  # A normalized collision must not pick an arbitrary reading.
        result.extend(matches)
    return tuple(result)


def detect_columns(columns: list[str]) -> dict:
    """Suggest exact normalized aliases; never make fuzzy clinical inferences."""
    result = {}
    for canonical, field in SCHEMA.items():
        aliases = {normalize_name(alias) for alias in field.aliases}
        direct = [column for column in columns if normalize_name(column) in aliases]
        if canonical in {"hypertension_self_reported", "taking_bp_medication"}:
            prepared = [column for column in direct if normalize_name(column) == normalize_name(canonical)]
            if prepared:
                direct = prepared  # Prefer the prepared indicator to its raw BPQ question.
        group = reading_group(columns, canonical)
        if direct:
            candidates = direct
        elif len(group) >= 2:
            candidates = [group]
        else:
            # Include every individual alias, even if a collision prevented a group.
            prefix = READING_PREFIXES.get(canonical)
            candidates = [column for column in columns if prefix and normalize_name(column) in {normalize_name(f"{prefix}{i}") for i in (1, 2, 3)}]
        result[canonical] = {
            "selection": candidates[0] if len(candidates) == 1 else None,
            "candidates": candidates,
            "status": "detected" if len(candidates) == 1 else "ambiguous" if candidates else "missing",
        }
    return result


def describe_selection(selection: Selection) -> str:
    if selection is None:
        return "انتخاب نشده"
    if isinstance(selection, tuple):
        return "میانگین (حداقل دو خوانش): " + "، ".join(selection)
    return selection


def csv_template() -> bytes:
    """Headers only; no sample patients or measurements."""
    return (",".join(SCHEMA) + "\n").encode("utf-8-sig")
