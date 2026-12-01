"""Train six Phase 8 models using existing Phase 7 runs; keep data local."""

import io
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pandas as pd

from src.data.nhanes_loader import sha256_file
from src.storage import get_catalog
from src.storage.modeling import ModelRunService
from src.storage.preparation import PreparationService


def render_plots(metrics, predictions, output):
    """Portable aggregate research charts; no participant-level file goes in Git."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    test = metrics[metrics.partition.eq("test")]
    labels = [r.feature_set + " / " + r.model for r in test.itertuples()]
    figure, axes = plt.subplots(figsize=(10, 5), layout="constrained")
    axes.bar(labels, test.RMSE, color=["#0F766E"] * 3 + ["#75A9BD"] * 3)
    axes.set(title="Phase 8: holdout RMSE", ylabel="RMSE (mmHg)", ylim=(0, max(test.RMSE) * 1.15))
    axes.bar_label(axes.containers[0], fmt="%.3f")
    figure.savefig(output / "performance.png", dpi=160)
    plt.close(figure)
    figure, axes = plt.subplots(2, 3, figsize=(12, 8), layout="constrained")
    residual_figure, residual_axes = plt.subplots(2, 3, figsize=(12, 7), layout="constrained")
    for i, (name, model) in enumerate(( (name, model) for name in ["A", "B"] for model in ["baseline", "linear", "ridge"])):
        rows = predictions[predictions.feature_set.eq(name) & predictions.model.eq(model) & predictions.partition.eq("test")]
        ax = axes.flat[i]
        ax.scatter(rows.actual, rows.predicted, s=5, alpha=.25, color="#0F766E", rasterized=True)
        bounds = [min(rows.actual.min(), rows.predicted.min()), max(rows.actual.max(), rows.predicted.max())]
        ax.plot(bounds, bounds, "--", color="#64748B")
        ax.set(title=name + " / " + model, xlabel="Actual (mmHg)", ylabel="Predicted (mmHg)")
        ax = residual_axes.flat[i]
        ax.hist(rows.residual, bins=35, color="#0F766E")
        ax.axvline(0, linestyle="--", color="#64748B")
        ax.set(title=name + " / " + model, xlabel="Actual - predicted (mmHg)", ylabel="Count")
    figure.savefig(output / "actual-predicted.png", dpi=160)
    residual_figure.savefig(output / "residuals.png", dpi=160)
    plt.close("all")


def main():
    catalog = get_catalog()
    record = catalog.ensure_builtin()
    if record is None:
        raise RuntimeError("Original dataset is unavailable")
    parent = catalog.storage.directory(record["id"])
    preserved = {p: sha256_file(p) for p in parent.rglob("*") if p.is_file()}
    original_hashes = {p: sha256_file(p) for folder in ["raw", "processed"] for p in (PROJECT_ROOT / "data" / folder).iterdir() if p.is_file()}
    preparations = PreparationService(catalog).list(record["id"])
    references = [next(r["id"] for r in preparations if r["configuration"]["feature_set"] == name
                       and r["configuration"]["standardize"] and r["configuration"]["seed"] == 42) for name in ["A", "B"]]
    service = ModelRunService(catalog)
    run, report = service.generate(record["id"], references)
    reloaded = service.load(record["id"], run["id"])
    predictions = pd.read_csv(io.BytesIO(service.export(record["id"], run["id"], "predictions.csv")))
    for reference in references:
        X, y, assignments, ref = service.inputs(record["id"], reference)
        name = ref["feature_set"]
        test = assignments.partition.eq("test")
        for model in ["baseline", "linear", "ridge"]:
            rows = predictions[predictions.feature_set.eq(name) & predictions.model.eq(model) & predictions.partition.eq("test")]
            np.testing.assert_allclose(reloaded[name + "__" + model].predict(X.loc[test]), rows.predicted, atol=1e-12)
            np.testing.assert_allclose(rows.actual, y.loc[test], rtol=1e-14, atol=0)
    for path, checksum in {**preserved, **original_hashes}.items():
        assert sha256_file(path) == checksum
    output = PROJECT_ROOT / "reports/phase8"
    output.mkdir(parents=True, exist_ok=True)
    metrics = pd.DataFrame(report["metrics"])
    render_plots(metrics, predictions, output)
    evidence = {"run_id": run["id"], "source_sha256": record["sha256"], "preparation_ids": references,
                "original_and_previous_run_files_unchanged": True, "model_reload_predictions_match": True,
                "model_path": str(service.path(record["id"], run["id"])), "report": report}
    (output / "reference-verification.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    print(metrics.to_string(index=False))
    print("alphas:", {name: r["ridge_cv"]["best_alpha"] for name, r in report["feature_sets"].items()})
    print("run_id:", run["id"], "unchanged inputs and matching reload: verified")


if __name__ == "__main__":
    main()
