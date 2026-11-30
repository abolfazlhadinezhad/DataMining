"""Verify local real NHANES in an isolated library; never overwrite sources."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.data.nhanes_loader import load_prepared_adults, sha256_file
from src.storage.active import ActiveDatasetService
from src.storage.catalog import DatasetCatalogService
from src.storage.processing import ProcessingRunService


def main():
    source = PROJECT_ROOT / "data/processed/nhanes_adults.csv"
    output = PROJECT_ROOT / "reports/phase5"
    output.mkdir(parents=True, exist_ok=True)
    if not source.is_file():
        print("Real NHANES unavailable; not substituted with synthetic data.")
        return
    baseline_path = output / "original-data-hashes.json"
    prior = json.loads(baseline_path.read_text(encoding="utf-8")) if baseline_path.is_file() else {
        str(p.relative_to(PROJECT_ROOT)): sha256_file(p) for p in (PROJECT_ROOT / "data").rglob("*")
        if p.is_file() and p.suffix.lower() in {".csv", ".xlsx", ".xpt"}}
    checksum = sha256_file(source)
    catalog = DatasetCatalogService(output / "nhanes-library", source)
    record = catalog.ensure_builtin()
    runs = ProcessingRunService(catalog)
    unchanged, unchanged_sha = runs.preview(record["id"], {})
    assert unchanged.frame.shape == load_prepared_adults(source).shape
    unchanged_run = runs.save(record["id"], "Original full-table verification", {}, confirmed=True, expected_output_sha256=unchanged_sha)
    config = {"operations": [{"type": "missing", "strategy": "drop_rows", "columns": ["avg_systolic", "avg_diastolic"]}]}
    result, result_sha = runs.preview(record["id"], config)
    cleaned_run = runs.save(record["id"], "Explicit complete-BP-row verification", config, confirmed=True, expected_output_sha256=result_sha)
    state = {}
    active = ActiveDatasetService(catalog)
    active.activate(record["id"], state)
    active.activate_processing(cleaned_run["id"], state)
    # A fresh Python process verifies durable selection and output loading.
    code = """
import json,sys
from pathlib import Path
from src.storage.catalog import DatasetCatalogService
from src.storage.active import ActiveDatasetService
c=DatasetCatalogService(Path(sys.argv[1]),Path(sys.argv[2]))
s={}; f=ActiveDatasetService(c).load_working(s)
print(json.dumps({'dataset_id':s['active_dataset_id'],'run_id':s['active_processing_run_id'],'shape':list(f.shape)}))
"""
    restarted = json.loads(subprocess.check_output([sys.executable, "-c", code, str(output / "nhanes-library"), str(source)], cwd=PROJECT_ROOT, text=True))
    assert restarted["run_id"] == cleaned_run["id"]
    assert restarted["shape"] == list(result.frame.shape)
    assert sha256_file(source) == checksum
    integrity = {name: sha256_file(PROJECT_ROOT / name) == value for name, value in prior.items()}
    assert all(integrity.values())
    report = unchanged.report["before"]
    summary = {"dataset": "Actual local CDC NHANES 2021-2023 adult extract", "source_sha256": checksum,
               "profile": report["profile"]["overview"],
               "duplicates": {k: v for k, v in report["duplicates"].items() if not k.endswith("positions")},
               "invalid_cells": report["validation"]["invalid_cells"], "suspicious_rows": report["validation"]["suspicious_rows"],
               "validation_counts": [{"code": i["code"], "column": i["column"], "count": i["count"]} for i in report["validation"]["issues"]],
               "iqr_flagged_rows": report["outliers"]["flagged_rows"], "iqr_flagged_cells": report["outliers"]["flagged_cells"],
               "iqr_columns": [b["column"] for b in report["outliers"]["bounds"]],
               "protected_questionnaire_missing": {c: int(unchanged.frame[c].isna().sum()) for c in ("BPQ030", "BPQ150")},
               "explicit_drop_missing_bp": {"input_shape": list(unchanged.frame.shape), "output_shape": list(result.frame.shape),
                   "removed_rows": len(unchanged.frame) - len(result.frame)},
               "unchanged_run_id": unchanged_run["id"], "cleaned_run_id": cleaned_run["id"],
               "fresh_process_restoration": restarted, "original_integrity": integrity}
    (output / "verification.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
