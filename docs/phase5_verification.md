# Phase 5 verification — November 30, 2026

Only Phase 5 was implemented. No Phase 6 analysis or model workflow was started.
Checks below were executed on the actual working repository, not inferred from
the historical count of 101 passing tests.

## Automated and application checks

| Check | Executed result |
| --- | --- |
| Initial baseline | 110 tests ran; one pre-existing navigation assertion omitted the uncommitted typography page |
| Final complete suite | **182 tests passed**, 14.502 seconds, no failures or skipped tests |
| Previous phases | Existing home, NHANES preparation, CSV/XLSX import, mapping, SQLite library and active original-dataset tests passed |
| Phase 5 services | Profiling, missing strategies, structural protection, duplicates, validation, units, IQR, order, lineage, immutability, migration, files, checksums, rollback and restoration tests passed |
| Phase 5 interface | Explicit selection/profile/preview/confirmation/execution/save/history/download/activation AppTests passed |
| Typography | All nine existing typography tests passed, including local font validation and existing export-helper regressions |
| Python compilation | `python -m compileall -q app.py src pages scripts tests` passed |
| Dependency compatibility | `python -m pip check` returned `No broken requirements found.` |
| Git whitespace | `git diff --check` and staged whitespace checks passed |
| Independent committed source | All three cleaning UI tests passed against a clean index export without the uncommitted typography package |

Tests use synthetic fixtures only for software verification. The real NHANES
results below were calculated separately from the existing local CDC extract.
The final full-suite log is `reports/phase5/tests.log` (ignored).

## Live browser and actual Streamlit restart

`scripts/verify_phase5_browser.py` started the existing application with an
isolated `BP_DATA_HOME`, using installed Chrome through development-only
Playwright. It exercised:

- The new page, library selection and full-table profiling.
- Native controls for explicit missing-row removal, preview, confirmation,
  execution and separate version saving.
- Processing history and successful run activation.
- An actual CSV browser download, parsed back as the expected **6 rows × 7
  columns** from a **7-row × 7-column synthetic QA fixture**.
- Termination and restart of that Streamlit server, followed by a fresh mobile
  browser context that restored the same processing-run selection from SQLite.
- Desktop **1440 × 1100** and mobile **390 × 844** screenshots.
- Loaded IRANSansX, RTL on the cleaning content, Material Symbols Rounded on
  Streamlit icon elements, no browser page errors, no rendered exception, and
  no document-level horizontal overflow at mobile width.

Rendered screenshots were visually inspected. Desktop quality metrics,
before/after tables, missingness labels, protected questionnaire values and mobile
wrapping were checked. A narrow selector was added to the existing uncommitted
typography module for Streamlit's actual `[data-testid="stIconMaterial"]` spans;
otherwise that migration's generic span rule rendered icon names as text.
No font binaries or typography migration files are included in Phase 5 commits.

The screenshots below contain **synthetic software fixtures, not research data
or NHANES results**:

- [Desktop original quality](screenshots/phase5-desktop-before.png)
- [Desktop proposed result](screenshots/phase5-desktop-after.png)
- [Missingness chart](screenshots/phase5-missingness.png)
- [Mobile after application restart](screenshots/phase5-mobile.png)

The machine-readable browser outcome and local server log remain under
`reports/phase5/`; the temporary QA server was stopped after verification.

## Actual local NHANES findings

`scripts/verify_phase5.py` read the existing adult CSV and used an isolated library
under `reports/phase5/nhanes-library`. It did not clean, replace or activate a
processed version in the user's application library.

| Full original table check | Actual result |
| --- | ---: |
| Rows | 6,064 |
| Columns preserved | 38 |
| Missing cells | 19,502 |
| Missing percentage | 8.463234273% |
| Exact extra duplicate rows | 0 |
| Records with repeated participant IDs | 0 |
| Numeric dtypes / other dtypes | 38 / 0 |
| Empty columns / constant columns | 0 / 0 |
| Invalid numeric/infinite/nonpositive mapped measurement cells | 0 |
| Suspicious rows under the implemented consistency rules | 0 |
| Rows flagged by default 1.5-IQR screening | 1,069 |
| Cells flagged by that screening | 2,513 |
| Missing BPQ030 values preserved | 3,752 |
| Missing BPQ150 values preserved | 3,751 |

Numeric dtype counts describe storage types, not the semantic type of coded
questionnaire or survey variables. The default IQR overview screened 22
continuous numeric columns, excluding participant IDs and known questionnaire,
categorical survey and reading-count codes. The flags above are **unweighted
statistical screening**, not diagnoses, errors or proposed automatic exclusions.
No integrity errors found under implemented checks does not establish that the
dataset is clinically correct, unbiased or complete.

At the default strict `>50%` threshold, BPQ030, BPQ150,
`hypertension_told_twice` and `taking_bp_medication` were flagged for high
missingness. No questionnaire value was imputed or recoded by Phase 5.

Two separate real-data QA runs were persisted:

1. A no-operation run preserved **6,064 × 38** exactly.
2. An explicitly configured removal of rows missing `avg_systolic` or
   `avg_diastolic` removed **207** rows, producing **5,857 × 38**. All 38 columns,
   including unmapped research and survey variables, remained present.

This second operation is a software verification of a researcher-selected rule,
not an endorsement of complete-case analysis. A new Python process restored that
run and loaded its expected dimensions. The browser verification also separately
tested an actual Streamlit process restart with the synthetic QA library.

## Original integrity

The original adult CSV SHA-256 before and after verification was:

```text
49baf748aa6b76a841fb00522c843e9a2655a1ee1ffde083371c0f25b73ebadc
```

All seven pre-existing research files matched their baseline checksums:

- `data/raw/BMX_L.xpt`
- `data/raw/BPQ_L.xpt`
- `data/raw/BPXO_L.xpt`
- `data/raw/DEMO_L.xpt`
- `data/processed/nhanes_adults.csv`
- `data/processed/nhanes_merged.csv`
- The existing built-in dataset's `canonical.csv` snapshot.

Storage tests additionally verified unchanged uploaded original bytes, original
table snapshots and metadata through successful and failed processing attempts.
The raw aggregate check record and full reports are retained locally in
`reports/phase5/verification.json` and the isolated processing-run folders, not Git.

## Git separation and limits

Work began on `main`. The pre-existing typography edits, font/static setup,
screenshots, dependencies and untracked migration files were preserved. A baseline
patch and hashes remain under ignored `reports/phase5/`. Phase 5 uses explicit
file staging; only its Plotly dependency, navigation additions and documentation
sections are staged from files that overlap the migration. No datasets,
databases, environment, temporary outputs or licensed fonts are staged.

The tracked pre-migration `src/ui.py` receives only Phase 5 navigation and status;
the working tree's uncommitted `src/ui/` replacement receives matching navigation
and the narrow Material icon repair. The migration remains independently
uncommitted. Phase 5's optional Plotly typography helper falls back safely to the
existing UI when that separate package is absent.

Remaining deliberate limitations:

- No unit conversion or imputation of protected structural questionnaire data.
- No recalculation of the pre-existing Phase 2 derived fields after input edits;
  the page/report warn researchers to review such consistency.
- No inference of a missingness mechanism or questionnaire applicability.
- No survey-weighted population estimates, diagnoses or modeling algorithms.
- Public CSV has blank missing cells; internal typed snapshots preserve the
  stronger missing/literal-value distinction and have different byte checksums.
- A host crash during publication can leave an unregistered output directory.
  Such directories are never activated automatically; recovery is manual.
- History immutability is enforced by application/database controls and verified
  checksums; filesystem administrators can still modify files externally.
- Existing Phase 4 local-installation privacy and shared-selection limits apply.

The [cleaning guide](data_cleaning_guide.md) documents interpretation, APIs,
configuration, storage and reproducibility details.
