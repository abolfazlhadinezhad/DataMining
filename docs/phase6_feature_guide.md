# Phase 6 — feature engineering and selection

This implements the reviewed scientific specification supplied in the Phase 6
implementation request. There was no separate Phase 6 design file in the
checkout. The original **38-column adult NHANES table** is the reference input;
Phase 5 processing outputs are never implicitly substituted for that table.

## Scientific configuration

| Set | Predictors in X | Purpose |
| --- | --- | --- |
| A | RIDAGEYR, RIAGENDR, BMXBMI, BMXWAIST | Primary research dataset |
| B | All A predictors plus INDFMPIR, BPQ020, BPQ150, BPQ080 | Expanded history/treatment scenario |

The only supported target is `avg_systolic` (mmHg). The original target is checked
against the existing Phase 2 mean of at least two finite, positive BPXOSY1–3
readings. An inconsistent target blocks generation; Phase 6 does not repair or
impute it. Participants with missing targets are excluded from both sets. Missing
predictor values remain missing; no complete-case filtering, outlier trimming,
imputation, scaling, splitting, or model training is performed.

`SEQN` is retained separately for traceability, never in X. Traceability also
includes the zero-based position in the original source table. X, y, and trace
use the same ordered rows. Missing or duplicate IDs and nonadult records block
generation rather than silently redefining the cohort.

RIAGENDR and BPQ responses are **nominal categories despite their numeric CSV
dtypes**. RIAGENDR retains 1=male and 2=female. BPQ columns retain 1=yes, 2=no,
7=refused, 9=unknown, and empty=missing. Unknown nonmissing codes block generation.
No dummy encoding is fitted here; Phase 7 must honor these roles in its training
pipeline. The previously derived questionnaire indicators are excluded because
they collapse distinct nonresponses and duplicate the selected raw questions.

The [official BPQ_L codebook](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BPQ_L.htm)
was retrieved on December 1, 2026. BPQ020 codes 2/7/9 route to BPQ080, skipping
BPQ150. BPQ030 does not gate medication eligibility and is not a predictor.
Missing BPQ150 values in documented skip paths, eligible respondents, and unknown
eligibility are counted separately **in the report only**. No response or missing
value is changed. Responses inconsistent with routing are flagged for review.

B contains prior diagnosis awareness and current treatment, which can influence
measured pressure and depend on access to care. Its use requires that these
answers are available at the proposed prediction time. A remains primary. These
are cross-sectional associations, not causal or untreated-pressure estimates.

## Optional waist representation

Enabling `waist_to_height_ratio` replaces BMXWAIST in either set; it never adds
both measurements to X. BMI remains part of the prespecified design. The
original [BMX_L units](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BMX_L.htm)
are cm for both circumference and standing height. Missing, nonnumeric,
nonfinite, zero, or negative inputs give a missing ratio. No division by zero or
unit guessing is allowed. Uploaded tables require explicit confirmation of the
native NHANES schema, units, codes, and prediction-time availability; this page
does not generalize arbitrary Phase 3 mappings into new scientific designs.

## Leakage and inspection

Both proposed and constructed X columns pass an allowlist check. All nine raw
BP/pulse readings, the target, all pressure/pulse aggregates, both reading
counts, identifiers, survey weights/design variables, and unreviewed fields are
blocked. BPQ030 and all other nonselected fields are excluded with reasons.
Arbitrary target-derived or future fields cannot enter through the allowlist.
This simple check guards the reviewed schema; it cannot establish when an
externally supplied value was actually collected.

The page reports feature names, scientific roles, storage dtypes, missing counts
and percentages, distinct and singleton-value counts, all observed categorical
frequencies including nonresponse, and continuous descriptive statistics. The
Pearson heatmap uses only continuous X variables and pairwise complete rows;
pair counts are provided. All summaries are unweighted and descriptive. They do
not estimate national prevalence or select features automatically. No selection
threshold is learned from the full dataset. Age 80 and income ratio 5 remain
the original top-coded values.

## Interface and reproducibility

Open **مهندسی و انتخاب ویژگی**, select the original library dataset, retain the
approved systolic target, choose the optional waist representation, and generate
A or B. Each generation writes a new UUID bundle. The history selector supports
both sets and waist alternatives; changing generation options does not change
an existing selected result. The page uses the existing RTL and typography
helpers, including the pending local IRANSansX migration.

Bundles follow the existing filesystem/library pattern without a new SQLite
table or dependency:

```text
data/storage/datasets/<source UUID>/features/runs/<run UUID>/
    X.csv                 # predictors only
    y.csv                 # avg_systolic only
    traceability.csv      # source_row_position, SEQN
    dataset.csv           # SEQN + X + avg_systolic, for convenient review/export
    configuration.json
    inspection.json
    metadata.json
```

`dataset.csv` includes the identifier and target: **do not pass every column to
a future estimator**. Use X.csv and y.csv, or the explicit predictors recorded
in metadata. CSV empty cells mean missing. The manifest records source UUID,
SHA-256, source file hashes, working-input hash, output file hashes, dtypes,
roles, configuration, engine version, Pandas version, and creation time. Files
are staged and atomically published in a new folder, never over an existing
run. Interrupted `.pending-<UUID>` folders are ignored by history. All output
hashes and the registered source are checked before export. The local library
has no independent tamper-proof audit authority; protect and back up it as in
Phase 4. Deleting an uploaded source through the existing library also deletes
its subordinate feature bundles.

## Executable checks

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe scripts/verify_phase6.py
.venv\Scripts\python.exe scripts/verify_phase6_browser.py
```

The reference script generates four new real-data bundles and verifies source
and previous run integrity, dimensions, export round trips, and forbidden-field
rejection. Its detailed evidence stays in `reports/phase6/` outside Git, along
with the local research outputs. The optional browser script uses Playwright
and installed Chrome for QA only (no new application dependency), an isolated
catalog, and the original CDC source. Screenshots show aggregate interface
views, not participant previews. See the [Persian completion report](phase6_report_fa.md)
for executed results and artifact links.
