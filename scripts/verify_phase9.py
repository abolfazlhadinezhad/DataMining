"""Train all five algorithms on saved Phase 7 assignments; verify fresh-process reload."""

import io
import json
from pathlib import Path
import subprocess
import sys
import time

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pandas as pd

from src.data.modeling import ALL_MODELS
from src.data.nhanes_loader import sha256_file
from src.storage import get_catalog
from src.storage.modeling import ModelRunService
from src.storage.preparation import PreparationService


def reload_check(dataset_id, run_id):
    service = ModelRunService(get_catalog())
    loaded = service.load(dataset_id, run_id)
    predictions = pd.read_csv(io.BytesIO(service.export(dataset_id, run_id, "predictions.csv")), dtype={"SEQN": object})
    report = json.loads(service.export(dataset_id, run_id, "report.json"))
    for reference in report["references"]:
        X, y, assignments, _ = service.inputs(dataset_id, reference["preparation_id"])
        name = reference["feature_set"]
        for model in ALL_MODELS:
            for partition in ["train", "test"]:
                mask = assignments.partition.eq(partition)
                rows = predictions[predictions.feature_set.eq(name) & predictions.model.eq(model) & predictions.partition.eq(partition)]
                np.testing.assert_allclose(loaded[name + "__" + model].predict(X.loc[mask]), rows.predicted, atol=1e-12)
                np.testing.assert_allclose(rows.actual, y.loc[mask], rtol=1e-14, atol=0)
                np.testing.assert_allclose(rows.residual, rows.actual - rows.predicted, atol=1e-12)
                assert rows.SEQN.astype(str).tolist() == assignments.SEQN.loc[mask].astype(str).tolist()
                np.testing.assert_array_equal(rows.source_row_position, assignments.source_row_position.loc[mask])
    assert len(loaded) == 10
    print("Fresh-process reload: all ten pipelines and prediction/ID/position/target alignment verified")


def render_plots(report, predictions, output):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    metrics = pd.DataFrame(report["metrics"])
    figure, axes = plt.subplots(1, 2, figsize=(13, 4.5), layout="constrained")
    for ax, name in zip(axes, ["A", "B"]):
        for offset, partition, label, color in [(-.18, "train", "Train", "#0F766E"), (.18, "test", "Test", "#75A9BD")]:
            scores = metrics[metrics.feature_set.eq(name) & metrics.partition.eq(partition)].set_index("model").loc[list(ALL_MODELS)]
            bars = ax.bar(np.arange(5) + offset, scores.RMSE, .36, label=label, color=color)
            ax.bar_label(bars, fmt="%.2f", fontsize=8)
        ax.set(xticks=np.arange(5), xticklabels=["Baseline", "Linear", "Ridge", "Tree", "Forest"],
               ylabel="RMSE (mmHg)", title="Feature set " + name, ylim=(0, 22))
        ax.legend()
    figure.savefig(output / "performance.png", dpi=160)
    plt.close(figure)
    figure, axes = plt.subplots(2, 2, figsize=(10, 8), layout="constrained")
    residual_figure, residual_axes = plt.subplots(2, 2, figsize=(10, 7), layout="constrained")
    for i, (name, model) in enumerate(( (name, model) for name in ["A", "B"] for model in ["decision_tree", "random_forest"])):
        rows = predictions[predictions.feature_set.eq(name) & predictions.model.eq(model) & predictions.partition.eq("test")]
        ax = axes.flat[i]
        ax.scatter(rows.actual, rows.predicted, s=5, alpha=.25, color="#0F766E", rasterized=True)
        ax.plot([70, 240], [70, 240], "--", color="#64748B")
        ax.set(title=name + " / " + model, xlabel="Actual (mmHg)", ylabel="Predicted (mmHg)")
        ax = residual_axes.flat[i]
        ax.hist(rows.residual, bins=35, color="#0F766E")
        ax.axvline(0, linestyle="--", color="#64748B")
        ax.set(title=name + " / " + model, xlabel="Actual - predicted (mmHg)", ylabel="Count")
    figure.savefig(output / "actual-predicted.png", dpi=160)
    residual_figure.savefig(output / "residuals.png", dpi=160)
    figure, axes = plt.subplots(1, 2, figsize=(11, 5), layout="constrained")
    for ax, name in zip(axes, ["A", "B"]):
        values = pd.DataFrame(report["feature_sets"][name]["forest_importance"]["original_features"]).sort_values("importance")
        ax.barh(values.feature, values.importance, color="#0F766E")
        ax.set(title=name + " / Random Forest", xlabel="Training impurity importance (MDI)", xlim=(0, 1))
    figure.savefig(output / "forest-importance.png", dpi=160)
    plt.close("all")


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--reload":
        reload_check(sys.argv[2], sys.argv[3])
        return
    catalog = get_catalog()
    source = catalog.ensure_builtin()
    if source is None:
        raise RuntimeError("Original NHANES source missing")
    dataset_id = source["id"]
    service = ModelRunService(catalog)
    # Use the exact Phase 7 references already used by the approved Phase 8 run.
    previous = next(r for r in reversed(service.list(dataset_id)) if set(r["models"]) ==
                    {name + "__" + model for name in ["A", "B"] for model in ["baseline", "linear", "ridge"]})
    previous_report = json.loads(service.export(dataset_id, previous["id"], "report.json"))
    references = [r["preparation_id"] for r in previous_report["references"]]
    parent = catalog.storage.directory(dataset_id)
    preserved = {p: sha256_file(p) for p in parent.rglob("*") if p.is_file()}
    original = {p: sha256_file(p) for folder in ["raw", "processed"] for p in (PROJECT_ROOT / "data" / folder).iterdir() if p.is_file()}
    started = time.perf_counter()
    run, report = service.generate(dataset_id, references, models=ALL_MODELS)
    elapsed = time.perf_counter() - started
    old = pd.DataFrame(previous_report["metrics"])
    current = pd.DataFrame(report["metrics"])
    pd.testing.assert_frame_equal(old, current[current.model.isin(["baseline", "linear", "ridge"])].reset_index(drop=True), rtol=1e-13, atol=1e-13)
    child = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--reload", dataset_id, run["id"]],
                           cwd=PROJECT_ROOT, check=True, capture_output=True, text=True, timeout=90)
    for path, checksum in {**preserved, **original}.items():
        assert sha256_file(path) == checksum
    output = PROJECT_ROOT / "reports/phase9"
    output.mkdir(parents=True, exist_ok=True)
    predictions = pd.read_csv(io.BytesIO(service.export(dataset_id, run["id"], "predictions.csv")))
    render_plots(report, predictions, output)
    evidence = {"run_id": run["id"], "phase8_reference_run_id": previous["id"], "preparation_ids": references,
                "fit_and_publish_seconds": elapsed, "original_and_previous_run_files_unchanged": True,
                "phase8_results_reproduced": True, "fresh_process_reload_verified": True,
                "reload_output": child.stdout.strip(), "report": report}
    (output / "reference-verification.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    print(current.to_string(index=False))
    for name, details in report["feature_sets"].items():
        print(name, {model: values["best_parameters"] for model, values in details["tree_cv"].items()})
    print("run_id", run["id"], "seconds", round(elapsed, 2), child.stdout.strip())


if __name__ == "__main__":
    main()
