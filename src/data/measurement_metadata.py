"""Explicit units and paired source measurements; no conversion or guessing."""

import re

from .schema import READING_PREFIXES

CDC_BASE = "https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/"
UNITS = {"systolic_bp": "mmHg", "diastolic_bp": "mmHg", "pulse": "beats/minute",
         "weight": "kg", "height": "cm", "bmi": "kg/m²", "waist_circumference": "cm", "age": "years"}


def source_columns(selection):
    return list(selection) if isinstance(selection, (tuple, list)) else [selection] if isinstance(selection, str) else []


def unit_metadata(mapping, source_type="uploaded"):
    result = {}
    for field, unit in UNITS.items():
        if mapping.get(field) is None:
            continue
        codebook = "BPXO_L" if field in READING_PREFIXES else "DEMO_L" if field == "age" else "BMX_L"
        builtin = source_type == "builtin_nhanes"
        result[field] = {"unit": unit if builtin else "", "confirmed": builtin,
                         "source": CDC_BASE + codebook + ".htm" if builtin else "User review required"}
    return result


def validate_units(mapping, units, source_type="uploaded"):
    expected, result = unit_metadata(mapping, source_type), {}
    if not isinstance(units, dict) or set(units) - set(expected):
        raise ValueError("فیلدهای فرادادهٔ واحدها معتبر نیستند.")
    for field, default in expected.items():
        item = validate_unit(units.get(field, default))
        if source_type == "builtin_nhanes" and (item["unit"] != default["unit"] or not item["confirmed"]):
            raise ValueError("واحد مستند NHANES در این فاز قابل تبدیل نیست.")
        result[field] = {**default, **item}
    return result


def validate_unit(item):
    if not isinstance(item, dict) or set(item) - {"unit", "confirmed", "source"} or not isinstance(item.get("unit", ""), str) or type(item.get("confirmed", False)) is not bool:
        raise ValueError("ساختار واحد اندازه‌گیری معتبر نیست.")
    if item.get("confirmed") and not item.get("unit", "").strip():
        raise ValueError("برای تأیید واحد، نام واحد لازم است.")
    return {"unit": item.get("unit", "").strip(), "confirmed": item.get("confirmed", False), "source": item.get("source", "User declaration")}


def column_unit(column, mapping, units, column_units=None, source_type="uploaded"):
    explicit = (column_units or {}).get(column)
    known = next((field for field, prefix in READING_PREFIXES.items() if column in {f"{prefix}{i}" for i in (1, 2, 3)}), None)
    candidates = [units[field] for field, selection in mapping.items() if column in source_columns(selection) and field in units]
    native_unit = UNITS[known] if known else candidates[0]["unit"] if len(candidates) == 1 else None
    if explicit is not None:
        item = validate_unit(explicit)
        if source_type == "builtin_nhanes" and native_unit and (not item["confirmed"] or item["unit"] != native_unit):
            raise ValueError("واحد خوانش NHANES با مستند رسمی تطابق ندارد.")
        return item
    if source_type == "builtin_nhanes" and known:
        return {"unit": UNITS[known], "confirmed": True, "source": CDC_BASE + "BPXO_L.htm"}
    return candidates[0] if len(candidates) == 1 else {"unit": "", "confirmed": False, "source": "Unknown"}


def compatible_units(items):
    if not items or any(not m["confirmed"] or not m["unit"] for m in items):
        return False, "unknown_units"
    if len({m["unit"] for m in items}) != 1:
        return False, "incompatible_units"
    return True, None


def pressure_pairs(frame, mapping, explicit=None):
    pairs = []
    for i in (1, 2, 3):
        sy, di = f"BPXOSY{i}", f"BPXODI{i}"
        if sy in frame and di in frame:
            pairs.append((sy, di))
    sy, di = source_columns(mapping.get("systolic_bp")), source_columns(mapping.get("diastolic_bp"))
    # A number can precede or follow the measurement name (visit2_sy, BPXOSY2).
    # Infer a repeated pair only when its index identifies one column on each side.
    def indexed(columns):
        visits = {}
        for column in columns:
            numbers = re.findall(r"\d+", column)
            if column in frame and len(numbers) == 1:
                visits.setdefault(int(numbers[0]), []).append(column)
        return visits

    systolic, diastolic = indexed(sy), indexed(di)
    for visit, sources in systolic.items():
        targets = diastolic.get(visit, [])
        if len(sources) == len(targets) == 1:
            pairs.append((sources[0], targets[0]))
    if len(sy) == len(di) == 1 and sy[0] in frame and di[0] in frame and not re.search(r"\d", sy[0] + di[0]):
        pairs.append((sy[0], di[0]))
    if explicit is not None:
        if not isinstance(explicit, list):
            raise ValueError("فرادادهٔ جفت خوانش‌ها باید فهرست باشد.")
        for pair in explicit:
            if not isinstance(pair, dict) or set(pair) != {"systolic", "diastolic"} or any(pair[k] not in frame for k in pair):
                raise ValueError("جفت خوانش فشار خون معتبر نیست.")
            s, d = pair["systolic"], pair["diastolic"]
            si, di_index = indexed([s]), indexed([d])
            if si and di_index and si.keys() != di_index.keys():
                raise ValueError("شمارهٔ نوبت خوانش سیستول و دیاستول یکسان نیست.")
            pairs.append((s, d))
    return list(dict.fromkeys(pairs))
