"""Generate real CDC Phase 6 bundles and record measured integrity evidence."""

import io
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from pandas.testing import assert_frame_equal

from src.data.features import FeatureError, FORBIDDEN, check_leakage
from src.data.nhanes_loader import sha256_file
from src.storage import get_catalog
from src.storage.features import FeatureRunService
from src.storage.processing import ProcessingRunService


def main():
    catalog = get_catalog()
    record = catalog.ensure_builtin()
    if record is None:
        raise RuntimeError("Prepare the original CDC adult dataset first")
    dataset_id = record["id"]
    original = catalog.load(dataset_id, original=True)
    source_sha = sha256_file(catalog.nhanes_path)
    parent = catalog.storage.directory(dataset_id)
    preserved = {p: sha256_file(p) for p in parent.rglob("*") if p.is_file()}
    previous_processing = ProcessingRunService(catalog).list(dataset_id)
    service = FeatureRunService(catalog)
    outputs = []
    for name in ("A", "B"):
        for ratio in (False, True):
            manifest, result = service.generate(dataset_id, name, use_ratio=ratio)
            restored = pd.read_csv(io.BytesIO(service.export(dataset_id, manifest["id"], "X.csv")))
            assert_frame_equal(restored, result.X, check_exact=False, rtol=1e-14, atol=0)
            outputs.append({"run_id": manifest["id"], "set": name, "ratio": ratio,
                            "X_shape": list(result.X.shape), "y_shape": list(result.y.shape),
                            "export_shape": list(result.export_frame().shape),
                            "excluded_target_rows": result.report["excluded_target_rows"],
                            "missing_counts": result.X.isna().sum().to_dict(),
                            "category_frequencies": result.report["inspection"]["categories"],
                            "questionnaire_skip_logic": result.report.get("questionnaire_skip_logic"),
                            "path": str(service.path(dataset_id, manifest["id"]))})
    blocked = []
    for column in [*sorted(FORBIDDEN), "SEQN", "WTMEC2YR", "SDMVSTRA", "SDMVPSU", "future_diagnosis"]:
        try:
            check_leakage([column], original)
        except FeatureError:
            blocked.append(column)
        else:
            raise AssertionError("Forbidden feature accepted: " + column)
    assert source_sha == sha256_file(catalog.nhanes_path)
    assert_frame_equal(original, catalog.load(dataset_id, original=True))
    assert previous_processing == ProcessingRunService(catalog).list(dataset_id)
    for path, checksum in preserved.items():
        assert sha256_file(path) == checksum
    evidence = {"source_dataset_uuid": dataset_id, "source_sha256": source_sha,
                "source_shape": list(original.shape), "valid_target_rows": int(original.avg_systolic.notna().sum()),
                "missing_target_rows": int(original.avg_systolic.isna().sum()),
                "source_and_existing_runs_unchanged": True, "blocked_features": blocked, "outputs": outputs}
    output = PROJECT_ROOT / "reports/phase6"
    output.mkdir(parents=True, exist_ok=True)
    (output / "reference-verification.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in evidence.items() if k != "outputs"}, indent=2))
    for run in outputs:
        print(run["set"], "ratio=" + str(run["ratio"]), run["X_shape"], run["run_id"])


if __name__ == "__main__":
    main()
