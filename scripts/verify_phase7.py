"""Execute Phase 7 against approved Phase 6 bundles; no model is trained."""

import io
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from pandas.testing import assert_frame_equal

from src.data.nhanes_loader import sha256_file
from src.data.preprocessing import prepare_data
from src.storage import get_catalog
from src.storage.preparation import PreparationService


def main():
    catalog = get_catalog()
    record = catalog.ensure_builtin()
    if record is None:
        raise RuntimeError("Original NHANES adult dataset is unavailable")
    service = PreparationService(catalog)
    root = catalog.storage.directory(record["id"])
    preserved = {p: sha256_file(p) for p in root.rglob("*") if p.is_file()}
    research = {p: sha256_file(p) for folder in ["raw", "processed"] for p in (PROJECT_ROOT / "data" / folder).iterdir() if p.is_file()}
    assignments, outputs = None, []
    for name in ["A", "B"]:
        eligible = service.eligible_features(record["id"], name)
        if not eligible:
            raise RuntimeError("Generate approved Phase 6 set " + name + " first")
        feature_id = eligible[0]["id"]
        run, result = service.generate(record["id"], name, feature_run_id=feature_id)
        if assignments is not None:
            assert_frame_equal(assignments, result.assignments)
        assignments = result.assignments
        for partition in ["train", "test"]:
            restored = pd.read_csv(io.BytesIO(service.export(record["id"], run["id"], "X_" + partition + ".csv")))
            assert_frame_equal(restored, getattr(result, "X_" + partition), rtol=1e-14, atol=1e-15)
        X, y, trace, _ = service.inputs(record["id"], name, feature_run_id=feature_id)
        changed = X.copy()
        continuous = [c for c in X if c not in {"RIAGENDR", "BPQ020", "BPQ150", "BPQ080"}]
        changed.loc[assignments.partition.eq("test"), continuous] = 1e9
        perturbed = prepare_data(changed, y, trace, feature_set=name, require_survey=True)
        assert_frame_equal(result.X_train, perturbed.X_train)
        assert result.report["numerical_statistics"] == perturbed.report["numerical_statistics"]
        outputs.append({"feature_set": name, "run_id": run["id"], "feature_run_id": feature_id,
                        "train_shape": list(result.X_train.shape), "test_shape": list(result.X_test.shape),
                        "report": result.report, "path": str(service.path(record["id"], run["id"]))})
    for path, checksum in {**preserved, **research}.items():
        assert sha256_file(path) == checksum
    evidence = {"source_dataset_id": record["id"], "source_sha256": record["sha256"],
                "original_research_and_previous_runs_unchanged": True, "shared_assignments": True,
                "test_perturbation_leaves_training_fit_unchanged": True, "outputs": outputs}
    destination = PROJECT_ROOT / "reports/phase7"
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "reference-verification.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in evidence.items() if k != "outputs"}, indent=2))
    for output in outputs:
        print(output["feature_set"], output["train_shape"], output["test_shape"], output["run_id"])


if __name__ == "__main__":
    main()
