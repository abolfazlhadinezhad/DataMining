"""Independent NumPy reference + isolated real-NHANES persistence verification."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.data.cleaning.pipeline import execute_pipeline
from src.data.nhanes_loader import MEASUREMENT_DEPENDENCIES, sha256_file
from src.data.schema import detect_columns
from src.storage.active import ActiveDatasetService
from src.storage.catalog import DatasetCatalogService
from src.storage.processing import ProcessingRunService


# Explicit research-role reference, intentionally independent of column_roles.py.
CONTINUOUS_REFERENCE = [*(f"BPXO{kind}{i}" for kind in ("SY", "DI", "PLS") for i in (1, 2, 3)),
    "RIDAGEYR", "INDFMPIR", "BMXBMI", "BMXWT", "BMXHT", "BMXWAIST", "BMXARMC",
    "avg_systolic", "avg_diastolic", "avg_pulse", "pulse_pressure", "mean_arterial_pressure"]


def independent_features(frame):
    groups, values = {}, {}
    for kind, prefix in (("systolic", "BPXOSY"), ("diastolic", "BPXODI"), ("pulse", "BPXOPLS")):
        raw = frame[[f"{prefix}{i}" for i in (1, 2, 3)]].to_numpy(dtype=float, na_value=np.nan)
        valid = np.isfinite(raw) & (raw > 0)
        count = valid.sum(axis=1)
        mean = np.full(len(frame), np.nan)
        np.divide(np.where(valid, raw, 0.).sum(axis=1), count, out=mean, where=count >= 2)
        values["avg_" + kind] = mean
        groups[kind] = valid
    values["pulse_pressure"] = values["avg_systolic"] - values["avg_diastolic"]
    values["mean_arterial_pressure"] = (values["avg_systolic"] + 2 * values["avg_diastolic"]) / 3
    values["bp_readings_count"] = (groups["systolic"] & groups["diastolic"]).sum(axis=1)
    values["pulse_readings_count"] = groups["pulse"].sum(axis=1)
    return values


def verify_seven(frame):
    expected = independent_features(frame)
    return {name: bool(np.allclose(frame[name].to_numpy(dtype=float, na_value=np.nan), expected[name], rtol=1e-14, atol=0, equal_nan=True)) for name in MEASUREMENT_DEPENDENCIES}


def reference_flags(frame, multiplier=1.5):
    flags = set()
    for column in CONTINUOUS_REFERENCE:
        raw = frame[column].to_numpy(dtype=float)
        finite = raw[np.isfinite(raw)]
        if len(finite) < 4:
            continue
        q1, q3 = np.quantile(finite, [.25, .75], method="linear")
        low, high = q1 - multiplier * (q3 - q1), q3 + multiplier * (q3 - q1)
        flags.update((int(p), column) for p in np.flatnonzero(np.isfinite(raw) & ((raw < low) | (raw > high))))
    return flags


def main():
    output = PROJECT_ROOT / "reports/phase5-remediation"
    output.mkdir(parents=True, exist_ok=True)
    source = PROJECT_ROOT / "data/processed/nhanes_adults.csv"
    if not source.is_file():
        raise SystemExit("Real NHANES is unavailable; no synthetic research results substituted.")
    manifest_path = output / "research-hashes.json"
    hashes = json.loads(manifest_path.read_text()) if manifest_path.exists() else {
        str(p.relative_to(PROJECT_ROOT)): sha256_file(p) for p in (PROJECT_ROOT / "data").rglob("*")
        if p.is_file() and p.suffix.lower() in {".csv", ".xpt", ".xlsx"}}
    frame = pd.read_csv(source)
    expected_flags = reference_flags(frame)
    expected_rows = {p for p, _ in expected_flags}
    mapping = {field: item["selection"] for field, item in detect_columns(list(frame)).items()}
    result = execute_pipeline(frame, {"operations": [{"type": "outliers", "action": "flag"}]}, mapping, source_type="builtin_nhanes")
    overview, operation = result.report["before"]["outliers"], result.report["operations"][0]["screening"]
    actual_flags = {(flag["input_position"], flag["column"]) for flag in overview["flags"]}
    operation_flags = {(flag["input_position"], flag["column"]) for flag in operation["flags"]}
    assert expected_flags == actual_flags == operation_flags
    assert set(overview["positions"]) == set(operation["positions"]) == expected_rows
    assert set(overview["columns"]) == set(CONTINUOUS_REFERENCE)
    assert all(verify_seven(result.frame).values())
    library = output / ("nhanes-library-" + str(uuid4()))
    catalog = DatasetCatalogService(library, source)
    parent = catalog.ensure_builtin()
    runs = ProcessingRunService(catalog)
    unchanged, checksum = runs.preview(parent["id"], {})
    first = runs.save(parent["id"], "Dependency reconciliation verification", {}, confirmed=True, expected_output_sha256=checksum)
    first_hash = sha256_file(runs.path(parent["id"], first["id"], "cleaned.csv"))
    config = {"operations": [{"type": "missing", "strategy": "median", "columns": ["BPXOSY2", "BPXODI2", "BPXOPLS2"], "confirm_medical_risk": True}]}
    modified, checksum = runs.preview(parent["id"], config)
    checks = verify_seven(modified.frame)
    assert all(checks.values())
    second = runs.save(parent["id"], "Explicit raw-reading imputation QA only", config, confirmed=True, expected_output_sha256=checksum)
    service, state = ActiveDatasetService(catalog), {}
    service.activate(parent["id"], state)
    service.activate_processing(second["id"], state)
    code = """
import json,sys
from pathlib import Path
from scripts.verify_phase5_remediation import verify_seven
from src.storage.catalog import DatasetCatalogService
from src.storage.active import ActiveDatasetService
c=DatasetCatalogService(Path(sys.argv[1]),Path(sys.argv[2])); s={}; a=ActiveDatasetService(c); f=a.load_working(s)
print(json.dumps({'features':verify_seven(f),'shape':list(f.shape),'run':a.get_reference(s).processing_run_id,'sha':a.get_reference(s).output_sha256}))
"""
    restarted = json.loads(subprocess.check_output([sys.executable, "-c", code, str(library), str(source)], cwd=PROJECT_ROOT, text=True))
    assert all(restarted["features"].values()) and restarted["run"] == second["id"] and restarted["sha"] == second["output_sha256"]
    assert sha256_file(runs.path(parent["id"], first["id"], "cleaned.csv")) == first_hash
    integrity = {name: sha256_file(PROJECT_ROOT / name) == checksum for name, checksum in hashes.items()}
    assert all(integrity.values())
    summary = {"source": "Actual local CDC NHANES adult extract", "shape": list(frame.shape),
        "source_sha256": sha256_file(source), "missing_cells": int(frame.isna().sum().sum()),
        "missing_percent": float(frame.isna().to_numpy().mean() * 100), "exact_extra_duplicates": int(frame.duplicated().sum()),
        "duplicate_id_records": int(frame.SEQN.duplicated(keep=False).sum()),
        "iqr_reference_columns": CONTINUOUS_REFERENCE, "iqr_reference_rows": len(expected_rows), "iqr_reference_cells": len(expected_flags),
        "exact_flag_row_and_cell_sets_match": True,
        "flagged_row_set_sha256": hashlib.sha256(json.dumps(sorted(expected_rows)).encode()).hexdigest(),
        "all_seven_after_source_edits": checks, "restart": restarted,
        "raw_imputation_affected_cells": modified.report["operations"][0]["affected_cells"],
        "derived_reconciliation_affected_cells": modified.report["operations"][0]["derived_affected_cells"],
        "previous_run_preserved": True, "original_file_integrity": integrity,
        "limitations": "Explicit median imputation is an isolated software QA exercise, not an endorsed research analysis. No nationally representative estimates or diagnoses."}
    (output / "nhanes-verification.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
