"""NHANES August 2021-August 2023 sources, integrity checks, and preparation."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from http.client import HTTPException
import json
from pathlib import Path
from typing import BinaryIO
import struct
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CDC_BASE = "https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles"
CYCLE = "August 2021-August 2023"
SOURCE_COLUMNS = {
    "BPXO_L": ("SEQN", "BPXOSY1", "BPXOSY2", "BPXOSY3", "BPXODI1", "BPXODI2", "BPXODI3", "BPXOPLS1", "BPXOPLS2", "BPXOPLS3"),
    "DEMO_L": ("SEQN", "RIDAGEYR", "RIAGENDR", "RIDRETH3", "INDFMPIR", "WTMEC2YR", "SDMVSTRA", "SDMVPSU"),
    "BMX_L": ("SEQN", "BMXBMI", "BMXWT", "BMXHT", "BMXWAIST", "BMXARMC"),
    "BPQ_L": ("SEQN", "BPQ020", "BPQ030", "BPQ150", "BPQ080", "BPQ101D"),
}
SELECTED_COLUMNS = tuple(dict.fromkeys(column for columns in SOURCE_COLUMNS.values() for column in columns))
QUESTIONNAIRE_FEATURES = {
    "hypertension_self_reported": "BPQ020",
    "hypertension_told_twice": "BPQ030",
    "taking_bp_medication": "BPQ150",
    "high_cholesterol_self_reported": "BPQ080",
}
DERIVED_COLUMNS = (
    "avg_systolic", "avg_diastolic", "avg_pulse", "pulse_pressure",
    "mean_arterial_pressure", "bp_readings_count", "pulse_readings_count",
    *QUESTIONNAIRE_FEATURES,
)
XPT_HEADER = b"HEADER RECORD*******LIBRARY HEADER RECORD!!!!!!!"


class NhanesDataError(ValueError):
    """A source, its provenance, or the research data failed validation."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_text_atomic(path: Path, text: str) -> None:
    """Publish a complete UTF-8 document without truncating an existing file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp", mode="w", encoding="utf-8", newline="\n") as handle:
            temporary = Path(handle.name)
            handle.write(text)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_manifest(path: Path) -> dict:
    if not path.exists():
        return {"schema_version": 1, "cycle": CYCLE, "sources": {}}
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise NhanesDataError(f"Cannot read manifest {path}: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1 or manifest.get("cycle") != CYCLE or not isinstance(manifest.get("sources"), dict):
        raise NhanesDataError(f"Unsupported or malformed manifest: {path}")
    return manifest


def validate_seqn(frame: pd.DataFrame, source: str) -> None:
    if "SEQN" not in frame:
        raise NhanesDataError(f"{source}: SEQN is absent.")
    identifiers = frame["SEQN"]
    if not pd.api.types.is_numeric_dtype(identifiers):
        raise NhanesDataError(f"{source}: SEQN must be numeric.")
    if identifiers.isna().any() or not np.isfinite(identifiers).all() or (identifiers <= 0).any() or (identifiers % 1 != 0).any():
        raise NhanesDataError(f"{source}: missing, non-finite, non-positive, or non-integer SEQN.")
    duplicates = identifiers.duplicated(keep=False)
    if duplicates.any():
        raise NhanesDataError(f"{source}: {int(duplicates.sum())} rows have duplicate SEQN ({identifiers[duplicates].nunique()} duplicated identifiers); merge refused.")


def select_variables(frame: pd.DataFrame, source: str) -> pd.DataFrame:
    """Select the codebook-verified analysis variables without changing values."""
    missing = set(SOURCE_COLUMNS[source]) - set(frame.columns)
    if missing:
        raise NhanesDataError(f"{source}: required variables missing: {', '.join(sorted(missing))}")
    selected = frame.loc[:, list(SOURCE_COLUMNS[source])].copy()
    if any(not pd.api.types.is_numeric_dtype(selected[column]) or pd.api.types.is_bool_dtype(selected[column]) for column in selected):
        raise NhanesDataError(f"{source}: selected variables must be numeric.")
    return selected


def load_xpt(path: Path, source: str) -> pd.DataFrame:
    """Read a complete SAS transport file using Pandas' built-in XPORT reader."""
    try:
        if path.stat().st_size < 640 or path.stat().st_size % 80:
            raise NhanesDataError(f"{path.name}: truncated or invalid XPT record length.")
        with path.open("rb") as handle:
            if not handle.read(80).startswith(XPT_HEADER):
                raise NhanesDataError(f"{path.name}: not an XPT file (possibly an HTML error page).")
        frame = pd.read_sas(path, format="xport", encoding="utf-8")
    except (OSError, ValueError, UnicodeError, TypeError, OverflowError, struct.error) as exc:
        raise NhanesDataError(f"Cannot load {path}: {exc}") from exc
    if frame.empty or not frame.columns.is_unique:
        raise NhanesDataError(f"{source}: empty source or duplicate column names.")
    # SAS character missing values are blank, not numeric dot codes. Normalize
    # only whitespace-only strings; preserve every nonblank source value.
    for column in frame.select_dtypes(include=["object", "string"]):
        frame[column] = frame[column].mask(frame[column].str.fullmatch(r"\s*", na=False))
    validate_seqn(frame, source)
    select_variables(frame, source)
    return frame


def verify_manifest_entry(path: Path, source: str, entry: dict) -> None:
    """Fail closed when a local source differs from its recorded provenance."""
    expected_url = f"{CDC_BASE}/{source}.xpt"
    if not isinstance(entry, dict) or entry.get("filename") != path.name or entry.get("url") != expected_url:
        raise NhanesDataError(f"{source}: filename or official source URL does not match manifest.")
    if entry.get("sha256") != sha256_file(path) or entry.get("size_bytes") != path.stat().st_size:
        raise NhanesDataError(f"{source}: checksum or size mismatch; restore the recorded file or explicitly use --force.")


def download_source(source: str, data_dir: Path, *, force: bool = False, timeout: float = 60, register_existing: bool = False) -> dict:
    """Download atomically; reuse verified files unless --force was requested.

    Explicit registration supports manually downloaded CDC files without
    inventing a download timestamp. The original file is never rewritten.
    """
    if source not in SOURCE_COLUMNS:
        raise NhanesDataError(f"Unknown source: {source}")
    raw_dir = data_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / f"{source}.xpt"
    manifest_path = data_dir / "metadata" / "source_manifest.json"
    manifest = read_manifest(manifest_path)
    entry = manifest["sources"].get(source)
    if path.exists() and not force:
        frame = load_xpt(path, source)
        if entry is not None:
            verify_manifest_entry(path, source, entry)
            return {**entry, "action": "reused"}
        if not register_existing:
            raise NhanesDataError(f"{path}: valid but unregistered file; use --register-existing for a manual CDC download, or --force to download again.")
        entry = {
            "filename": path.name, "url": f"{CDC_BASE}/{source}.xpt",
            "codebook_url": f"{CDC_BASE}/{source}.htm", "downloaded_at_utc": None,
            "registered_at_utc": utc_now(), "acquisition": "manual_registration",
            "sha256": sha256_file(path), "size_bytes": path.stat().st_size,
            "records": len(frame), "columns": list(frame.columns),
        }
        manifest["sources"][source] = entry
        write_text_atomic(manifest_path, json.dumps(manifest, indent=2) + "\n")
        return {**entry, "action": "registered"}

    temporary = None
    url = f"{CDC_BASE}/{source}.xpt"
    try:
        request = Request(url, headers={"User-Agent": "BloodPressureResearch/Phase2", "Accept-Encoding": "identity"})
        with urlopen(request, timeout=timeout) as response:
            if response.status != 200:
                raise NhanesDataError(f"{url}: expected HTTP 200, got {response.status}.")
            if not response.url.startswith(CDC_BASE + "/"):
                raise NhanesDataError(f"{url}: redirected outside the official CDC data directory: {response.url}")
            content_length = response.headers.get("Content-Length")
            with tempfile.NamedTemporaryFile(dir=raw_dir, delete=False, suffix=".part") as handle:
                temporary = Path(handle.name)
                for chunk in iter(lambda: response.read(1024 * 1024), b""):
                    handle.write(chunk)
            if content_length is not None and temporary.stat().st_size != int(content_length):
                raise NhanesDataError(f"{url}: incomplete HTTP body; expected {content_length} bytes, received {temporary.stat().st_size}.")
            frame = load_xpt(temporary, source)
            entry = {
                "filename": path.name, "url": url, "resolved_url": response.url,
                "codebook_url": f"{CDC_BASE}/{source}.htm", "downloaded_at_utc": utc_now(),
                "acquisition": "official_https_download", "http_status": response.status,
                "content_type": response.headers.get("Content-Type"),
                "last_modified": response.headers.get("Last-Modified"),
                "sha256": sha256_file(temporary), "size_bytes": temporary.stat().st_size,
                "records": len(frame), "columns": list(frame.columns),
            }
        # Failed downloads/validation leave any previously valid destination intact.
        if force:
            temporary.replace(path)
        else:
            # Hard-link creation is atomic and refuses an unexpected existing file.
            path.hardlink_to(temporary)
        manifest["sources"][source] = entry
        write_text_atomic(manifest_path, json.dumps(manifest, indent=2) + "\n")
        return {**entry, "action": "downloaded"}
    except (HTTPError, URLError, HTTPException, TimeoutError, OSError, ValueError) as exc:
        raise NhanesDataError(f"{source} acquisition failed for {url}: {exc}. See docs/dataset_provenance.md for manual CDC acquisition.") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def merge_sources(sources: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, list[dict]]:
    """Keep all BPXO rows and all original columns, with one-to-one joins."""
    for source in SOURCE_COLUMNS:
        validate_seqn(sources[source], source)
        select_variables(sources[source], source)
    merged = sources["BPXO_L"].copy()
    audit = []
    for source in ("DEMO_L", "BMX_L", "BPQ_L"):
        right = sources[source]
        overlapping = (set(merged.columns) & set(right.columns)) - {"SEQN"}
        if overlapping:
            raise NhanesDataError(f"{source}: conflicting source columns: {sorted(overlapping)}")
        before = len(merged)
        missing_on_right = ~merged["SEQN"].isin(right["SEQN"])
        missing_on_left = ~right["SEQN"].isin(merged["SEQN"])
        merged = merged.merge(right, on="SEQN", how="left", validate="one_to_one", indicator="_join_status", sort=False)
        audit.append({
            "source": source, "left_records": before, "right_records": len(right),
            "after_records": len(merged), "matched": int((merged["_join_status"] == "both").sum()),
            "left_unmatched": int(missing_on_right.sum()), "right_not_in_bpxo": int(missing_on_left.sum()),
        })
        merged = merged.drop(columns="_join_status")
        if len(merged) != before:
            raise NhanesDataError(f"{source}: left merge changed the number of participants.")
    validate_seqn(merged, "merged")
    return merged, audit


def parse_measurements(series):
    """Parse numeric measurements without treating logical or temporal values as readings."""
    if (pd.api.types.is_bool_dtype(series) or pd.api.types.is_datetime64_any_dtype(series)
            or pd.api.types.is_timedelta64_dtype(series)):
        return pd.Series(np.nan, index=series.index)
    if pd.api.types.is_object_dtype(series) or isinstance(series.dtype, pd.CategoricalDtype):
        series = series.astype(object)
        series = series.mask(series.map(lambda value: isinstance(value, (bool, np.bool_))).fillna(False))
    return pd.to_numeric(series, errors="coerce")


def valid_readings(frame: pd.DataFrame, prefix: str) -> pd.DataFrame:
    """Only finite positive numeric readings; no statistical outlier trimming."""
    readings = frame[[f"{prefix}{number}" for number in (1, 2, 3)]].apply(parse_measurements).astype("float64")
    return readings.where(np.isfinite(readings) & (readings > 0))


def average_readings(frame: pd.DataFrame, prefix: str) -> pd.Series:
    """Shared Phase 2 rule: a mean requires at least two valid readings."""
    readings = valid_readings(frame, prefix)
    return readings.mean(axis=1).where(readings.count(axis=1) >= 2)


def recode_questionnaire(series: pd.Series) -> pd.Series:
    """Keep CDC Yes=1/No=2; replace refused/unknown/missing with NaN."""
    unexpected = series.dropna()[~series.dropna().isin([1, 2, 7, 9])]
    if not unexpected.empty:
        raise NhanesDataError(f"Unexpected questionnaire codes: {sorted(unexpected.unique())}")
    return series.map({1: 1.0, 2: 2.0, 7: np.nan, 9: np.nan}).astype(float)


MEASUREMENT_DEPENDENCIES = {
    "avg_systolic": tuple(f"BPXOSY{i}" for i in (1, 2, 3)),
    "avg_diastolic": tuple(f"BPXODI{i}" for i in (1, 2, 3)),
    "avg_pulse": tuple(f"BPXOPLS{i}" for i in (1, 2, 3)),
    "pulse_pressure": ("avg_systolic", "avg_diastolic"),
    "mean_arterial_pressure": ("avg_systolic", "avg_diastolic"),
    "bp_readings_count": tuple(f"BPXO{kind}{i}" for kind in ("SY", "DI") for i in (1, 2, 3)),
    "pulse_readings_count": tuple(f"BPXOPLS{i}" for i in (1, 2, 3)),
}


def calculate_measurement_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Single source of the exact seven Phase 2 numerical formulas."""
    result = pd.DataFrame(index=frame.index)
    groups = {name: valid_readings(frame, prefix) for name, prefix in (("systolic", "BPXOSY"), ("diastolic", "BPXODI"), ("pulse", "BPXOPLS"))}
    for name, prefix in (("systolic", "BPXOSY"), ("diastolic", "BPXODI"), ("pulse", "BPXOPLS")):
        result[f"avg_{name}"] = average_readings(frame, prefix)
    result["pulse_pressure"] = result["avg_systolic"] - result["avg_diastolic"]
    result["mean_arterial_pressure"] = (result["avg_systolic"] + 2 * result["avg_diastolic"]) / 3
    # A BP reading is a complete same-occasion systolic/diastolic pair.
    result["bp_readings_count"] = (groups["systolic"].notna().to_numpy() & groups["diastolic"].notna().to_numpy()).sum(axis=1)
    result["pulse_readings_count"] = groups["pulse"].count(axis=1)
    return result


def add_derived_features(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    for column, values in calculate_measurement_features(frame).items():
        result[column] = values
    for feature, original in QUESTIONNAIRE_FEATURES.items():
        result[feature] = recode_questionnaire(result[original])
    return result


def select_adults(frame: pd.DataFrame) -> pd.DataFrame:
    """Use screening age >=20; do not drop adults with missing measurements."""
    return frame.loc[frame["RIDAGEYR"].ge(20)].copy()


def load_prepared_adults(path: Path | BinaryIO | None = None) -> pd.DataFrame:
    """Read the local prepared extract, without network access or rebuilding."""
    path = path or PROJECT_ROOT / "data" / "processed" / "nhanes_adults.csv"
    try:
        frame = pd.read_csv(path)
    except (OSError, ValueError) as exc:
        raise NhanesDataError("فایل آمادهٔ NHANES قابل خواندن نیست؛ مسیر و اجرای اسکریپت‌های فاز ۲ را بررسی کنید.") from exc
    for source in SOURCE_COLUMNS:
        select_variables(frame, source)
    if frame.empty or not frame.RIDAGEYR.ge(20).all() or set(DERIVED_COLUMNS) - set(frame):
        raise NhanesDataError("ساختار فایل آمادهٔ بزرگسالان NHANES معتبر نیست؛ فایل را با اسکریپت فاز ۲ بازسازی کنید.")
    validate_seqn(frame, "nhanes_adults.csv")
    return frame
