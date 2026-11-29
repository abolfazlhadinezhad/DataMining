"""Generate an auditable, unweighted description of the research extracts."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .nhanes_loader import QUESTIONNAIRE_FEATURES, valid_readings


def markdown_table(headers: list[str], rows: list[list]) -> str:
    def cell(value) -> str:
        if value is None or (isinstance(value, (int, float, np.number)) and pd.isna(value)):
            return "—"
        if isinstance(value, (float, np.floating)):
            return f"{value:.4f}".rstrip("0").rstrip(".")
        return str(value).replace("|", "\\|").replace("\n", " ")
    return "\n".join([
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
        *("| " + " | ".join(cell(value) for value in row) + " |" for row in rows),
    ]) + "\n"


def profile_table(frame: pd.DataFrame) -> str:
    """Missingness and basic summaries without optional Markdown dependencies."""
    rows = []
    for column in frame:
        series = frame[column]
        missing = int(series.isna().sum())
        summary = [None] * 7
        if pd.api.types.is_numeric_dtype(series) and series.notna().any():
            numeric = series.replace([np.inf, -np.inf], np.nan)
            summary = [numeric.min(), numeric.max(), numeric.mean(), numeric.std(), numeric.quantile(.25), numeric.median(), numeric.quantile(.75)]
        rows.append([column, str(series.dtype), int(series.count()), missing, 100 * missing / len(frame) if len(frame) else 0, *summary])
    return markdown_table(["Variable", "dtype", "Nonmissing", "Missing", "Missing %", "Min", "Max", "Mean", "SD", "25%", "Median", "75%"], rows)


def measurement_summary(frame: pd.DataFrame) -> str:
    systolic = valid_readings(frame, "BPXOSY")
    diastolic = valid_readings(frame, "BPXODI")
    pulse = valid_readings(frame, "BPXOPLS")
    counts = {
        "Systolic": systolic.count(axis=1),
        "Diastolic": diastolic.count(axis=1),
        "Complete BP pairs": (systolic.notna().to_numpy() & diastolic.notna().to_numpy()).sum(axis=1),
        "Pulse": pulse.count(axis=1),
    }
    rows = [[group, *[int((values == count).sum()) for count in range(4)]] for group, values in counts.items()]
    return markdown_table(["Measurement", "0 valid", "1 valid", "2 valid", "3 valid"], rows)


def make_quality_report(sources: dict[str, pd.DataFrame], merged: pd.DataFrame, adults: pd.DataFrame, audit: list[dict], manifest: dict, built_at: str, outputs: dict) -> str:
    parts = [
        "# NHANES data quality report\n",
        f"Generated at {built_at} from the four actual CDC August 2021–August 2023 XPT files.\n",
        "**All summaries below are unweighted sample descriptions, not nationally representative estimates. Population analyses require examination weights and design-aware methods using WTMEC2YR, SDMVSTRA, and SDMVPSU. No diagnosis or risk classification is produced.**\n",
        "## Source integrity and record counts\n",
        "SEQN validation rejects missing, invalid, or duplicate identifiers before any joins. Duplicate rows below count all rows belonging to a duplicated ID. Original source columns and values are preserved in the full merge.\n",
        markdown_table(["Source", "Records", "Columns", "Unique IDs", "Duplicate rows", "Duplicated IDs", "Missing IDs"], [
            [name, len(frame), len(frame.columns), frame.SEQN.nunique(), int(frame.SEQN.duplicated(keep=False).sum()), frame.loc[frame.SEQN.duplicated(keep=False), "SEQN"].nunique(), int(frame.SEQN.isna().sum())] for name, frame in sources.items()
        ]),
        "## Merge audit\n",
        "BPXO_L is the left/primary dataset. Every join uses `how='left', validate='one_to_one'`. Right-side participants outside BPXO are counted but not appended.\n",
        markdown_table(["Right source", "Left before", "Right records", "After", "Matched", "Left unmatched", "Right outside BPXO"], [[step[key] for key in ("source", "left_records", "right_records", "after_records", "matched", "left_unmatched", "right_not_in_bpxo")] for step in audit]),
        "## Cohort accounting\n",
        markdown_table(["Measure", "Count"], [
            ["Complete BPXO-based merged participants", len(merged)],
            ["Adults (RIDAGEYR >= 20)", len(adults)],
            ["Excluded: known screening age <20", int(merged.RIDAGEYR.lt(20).sum())],
            ["Excluded: missing screening age", int(merged.RIDAGEYR.isna().sum())],
            ["Merged duplicate participant IDs", int(merged.SEQN.duplicated().sum())],
            ["Adult duplicate participant IDs", int(adults.SEQN.duplicated().sum())],
        ]),
        "Adults with missing measurements or questionnaire answers remain in the analytical dataset. The age cutoff defines this project's adult cohort; it is not a diagnostic rule. Pediatric interpretation requires different age/development considerations and a separate study design.\n",
        "## Valid measurement counts\n",
        "Finite, positive readings are used independently for each mean; at least two are required. BP count means complete same-occasion systolic/diastolic pairs. No statistical outlier trimming is applied. See the data dictionary for edge cases.\n",
        "### All BPXO participants\n", measurement_summary(merged),
        "### Adults\n", measurement_summary(adults),
        "### Measurement integrity flags (all BPXO participants)\n",
    ]
    measurement_columns = [f"{prefix}{number}" for prefix in ("BPXOSY", "BPXODI", "BPXOPLS") for number in (1, 2, 3)]
    readings = merged[measurement_columns]
    parts.append(markdown_table(["Check", "Affected readings/pairs"], [
        ["Nonmissing non-finite readings (excluded only from derivation)", int((~np.isfinite(readings) & readings.notna()).sum().sum())],
        ["Nonpositive readings (excluded only from derivation)", int((readings <= 0).sum().sum())],
        ["Systolic >300 mmHg (flag only)", int((merged[[f"BPXOSY{i}" for i in (1, 2, 3)]] > 300).sum().sum())],
        ["Systolic <= diastolic on same occasion (flag only)", sum(int((merged[f"BPXOSY{i}"] <= merged[f"BPXODI{i}"]).sum()) for i in (1, 2, 3))],
    ]))
    parts.extend([
        "## Adult questionnaire encoding audit\n",
        "Blank/skipped answers, refusals (7), and don't-know answers (9) are missing in derived indicators. Original codes remain available. Follow-up nonresponse is not inferred to mean No.\n",
        markdown_table(["Indicator", "Source", "Raw Yes (1)", "Raw No (2)", "Refused (7)", "Unknown (9)", "Raw missing", "Derived missing"], [
            [feature, original, *[int((adults[original] == code).sum()) for code in (1, 2, 7, 9)], int(adults[original].isna().sum()), int(adults[feature].isna().sum())] for feature, original in QUESTIONNAIRE_FEATURES.items()
        ]),
        "## Variable profiles\n",
        "Missingness includes structural skips, ineligibility, nonresponse, and absent source matches. Numeric summaries of category/identifier codes are mechanical checks only, not substantive averages. SD is the sample standard deviation; NaN is shown as —. CSV stores missing values as empty fields.\n",
        "### Full merged source dataset\n", profile_table(merged),
        "### Adult analytical dataset\n", profile_table(adults),
        "### Missingness and summaries within each original source\n",
    ])
    for source, frame in sources.items():
        parts.extend([f"#### {source}\n", profile_table(frame)])
    parts.extend([
        "## Reproducibility\n",
        "Run `python scripts/download_nhanes.py` then `python scripts/build_nhanes_dataset.py`. Source hashes below must match `data/metadata/source_manifest.json`; the builder refuses mismatches. Checksums identify local bytes and are not publisher-signed authenticity certificates. No participant-level data are included in this report.\n",
        markdown_table(["Source", "Bytes", "SHA-256"], [[source, entry["size_bytes"], entry["sha256"]] for source, entry in manifest["sources"].items()]),
        markdown_table(["Generated file", "Rows", "Columns", "SHA-256"], [[Path(name).name, entry["records"], entry["columns"], entry["sha256"]] for name, entry in outputs.items()]),
        "## Limitations\n",
        "These are public-use cross-sectional survey data, subject to nonresponse and component eligibility. Age is top-coded at 80; income-to-poverty ratio is top-coded at 5. Questionnaire responses describe reported history and treatment, not diagnosis. Potential targets must not be used with direct recodings or related follow-up questions as predictors without assessing leakage. MAP is an algebraic approximation from averages, not a directly observed arterial measurement. Pregnant participants are not excluded. Additional source-only variables retain their CDC meanings; consult their official codebooks before use. No imputation, survey-weighted inference, or modeling is implemented.\n",
        "Sources and interpretation: [provenance](dataset_provenance.md), [data dictionary](data_dictionary.md).\n",
    ])
    return "\n".join(parts)
