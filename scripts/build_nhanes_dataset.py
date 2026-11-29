"""Build verified full and adult NHANES extracts and the data quality report."""

import argparse
import importlib.metadata
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data.nhanes_loader import (
    PROJECT_ROOT, SELECTED_COLUMNS, SOURCE_COLUMNS, NhanesDataError,
    add_derived_features, load_xpt, merge_sources, read_manifest, select_adults,
    sha256_file, utc_now, verify_manifest_entry, write_text_atomic,
)
from src.data.nhanes_report import make_quality_report


def build_dataset() -> None:
    data_dir = PROJECT_ROOT / "data"
    manifest = read_manifest(data_dir / "metadata" / "source_manifest.json")
    sources = {}
    for source in SOURCE_COLUMNS:
        path = data_dir / "raw" / f"{source}.xpt"
        entry = manifest["sources"].get(source)
        if entry is None:
            raise NhanesDataError(f"{source} is not registered. Run scripts/download_nhanes.py first (or --register-existing for manual CDC downloads).")
        verify_manifest_entry(path, source, entry)
        sources[source] = load_xpt(path, source)
        if len(sources[source]) != entry["records"] or list(sources[source].columns) != entry["columns"]:
            raise NhanesDataError(f"{source}: source dimensions differ from the manifest.")
        print(f"{source}: {len(sources[source])} records; unique SEQN verified")
    merged, audit = merge_sources(sources)
    for step in audit:
        print(f"Merge {step['source']}: {step['left_records']} left + {step['right_records']} right -> {step['after_records']} records; {step['left_unmatched']} left unmatched; {step['right_not_in_bpxo']} right outside BPXO")
    adults = add_derived_features(select_adults(merged.loc[:, list(SELECTED_COLUMNS)]))
    # All validation precedes publication. CSV writes use same-volume staging.
    processed = data_dir / "processed"
    processed.mkdir(parents=True, exist_ok=True)
    outputs = {}
    with tempfile.TemporaryDirectory(dir=processed) as staging_dir:
        staging = Path(staging_dir)
        for name, frame in (("nhanes_merged.csv", merged), ("nhanes_adults.csv", adults)):
            frame.to_csv(staging / name, index=False, encoding="utf-8", lineterminator="\n")
            outputs[name] = {"records": len(frame), "columns": len(frame.columns), "sha256": sha256_file(staging / name)}
        report = make_quality_report(sources, merged, adults, audit, manifest, utc_now(), outputs)
        for name in outputs:
            (staging / name).replace(processed / name)
    write_text_atomic(PROJECT_ROOT / "docs" / "data_quality_report.md", report)
    print(f"Full merge: {len(merged)} participants, {len(merged.columns)} columns")
    print(f"Adults aged >=20: {len(adults)} participants, {len(adults.columns)} columns")
    print("Adult columns: " + ", ".join(adults.columns))
    print("Versions: " + ", ".join(f"{name}={importlib.metadata.version(name)}" for name in ("pandas", "numpy")))
    print("Wrote data/processed/nhanes_merged.csv, data/processed/nhanes_adults.csv, docs/data_quality_report.md")
    print("UNWEIGHTED sample descriptions only; population inference requires survey design methods.")


def main() -> int:
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        build_dataset()
    except (NhanesDataError, OSError, KeyError, ValueError) as exc:
        print(f"ERROR: dataset build failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
