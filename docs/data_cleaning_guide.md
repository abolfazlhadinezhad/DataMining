# Phase 5: data quality, cleaning and validation

This phase provides technical data-quality screening and explicit transformations,
not medical diagnosis, hypertension classification, inferential analysis or data
mining. Research source files and historical processed versions are never replaced.
The page is **پاک‌سازی و آماده‌سازی داده‌ها** (`pages/4_Data_Cleaning.py`).

## Researcher workflow

1. Import and confirm a mapping in Phase 3, then save it in the Phase 4 library;
   alternatively use the existing locally prepared NHANES dataset.
2. Select a library dataset on the cleaning page. Selection changes the active
   original dataset ID, without changing any source data.
3. Choose the missingness warning threshold (default 50%) and IQR multiplier
   (default 1.5). Press **اجرای پروفایل کیفیت** to calculate quality statistics.
4. Review column profiles, missingness, duplicates, validation and statistical
   flags. Review and explicitly confirm custom measurement units.
5. Select operations in their intended order. No operation is selected initially;
   the missing-data strategy, when added, defaults to **حفظ بدون تغییر**.
6. Request a preview. Inspect actual before/after counts, affected cells/rows,
   output values, types and the operation audit. Changing configuration invalidates
   the profile, preview and execution confirmation.
7. Confirm the preview and execute. The result is still a separate in-memory copy.
8. Inspect the executed result, supply a run name, and save a separate version.
   Saving re-executes the configuration from verified original files and checks
   the expected output checksum. It does not automatically activate the result.
9. Select the saved run from history to inspect, download, compare or explicitly
   activate it. Use **بازگشت به نسخهٔ اصلی برای تحلیل** to select the full original.

Every run starts from the **full original table**, not from the 12-field canonical
view and not implicitly from the active processed version. Chaining transformations
is expressed as ordered operations in one configuration. A researcher must review
those operations before publishing research conclusions.

## Profiling

`src/data/profiling.py` reports dimensions, non-null/missing counts, percentages,
types, exact duplicate rows, empty columns, constant columns, high missingness,
potentially duplicate columns and shared missingness patterns.

Per-column `distinct_values` counts distinct nonmissing values. `unique_values`
counts values occurring exactly once. Empty columns are reported separately from
constant columns; a constant column has one distinct nonmissing value.

Numeric statistics are minimum, maximum, mean, median, Q1, Q3 and sample standard
deviation (`ddof=1`). They exclude nonfinite values; non-null/distinct counts still
describe the original data, including infinite values. Categorical profiles include
the most frequent value and frequency, category counts and up to ten top categories.
Numeric-coded categories remain numeric in the dtype counts; this is not a claim
that questionnaire, sex, race or survey-design codes are continuous measurements.

**Astra remediation:** `column_roles.py` distinguishes `identifier`, `continuous`,
`categorical`, `questionnaire`, `survey_design`, `survey_weight`, `count`,
`unclassified_numeric` and `other`. Profiles include both role and dtype.
Unknown numeric columns are excluded from automatic IQR until explicitly
selected or declared continuous in `column_roles`. Known IDs, category codes,
questionnaire fields, survey design/weights and reading counts cannot be
reclassified as continuous to bypass safeguards.

Column hashes narrow candidate pairs before exact duplicate-column comparison.
Shared missingness is a review prompt, not proof of a missingness mechanism.
Profiling does not establish MCAR, MAR or MNAR and does not run hypothesis tests.

The UI caches full-table reads by dataset ID and verified source/manifest signature.
Quality caching also includes the complete configuration, units and mappings.
Caches have bounded entries and a ten-minute lifetime. Expensive calculations run
on request, not on every rerun. Original checksums are verified before cached reads.
Table/flag previews are capped at 100–200 rows, charts at 60 columns, and optional
missingness matrices at the first 200 rows and 60 columns. Counts use all rows;
the complete flags and lineage remain in the downloadable quality report.

## Missing values and structural missingness

Supported explicit operations are keep, remove rows with any missing value in
selected columns, remove selected columns whose percentage is **strictly greater
than** a threshold, numeric mean/median, categorical mode and a JSON scalar constant.
No rows or columns are removed by merely profiling or changing a threshold.
Removing all columns is rejected; a valid result may contain zero rows.

Every imputation requires both selected columns and an explicit acknowledgment of
research risk. Mean/median use finite observed numeric values; they do not turn
invalid strings into numbers or replace infinity. All-missing columns remain
missing because there is no observed estimate. Tied modes use the first
Pandas-sorted mode reproducibly. Non-numeric constants cannot be placed into numeric
columns; integers may explicitly become nullable floating types for fractional fills.

Participant IDs (`SEQN`, identifier aliases and explicitly mapped custom IDs)
reject mean, median, mode **and constant imputation**. This prevents fractional or
invented IDs and preserves leading zeros. Survey design, weights and reading
counts also reject imputation. Numeric categories cannot receive mean/median;
categorical mode is an explicit option for nonprotected categories. Nullable
`Int64`/`Float64` and `pd.NA` are supported without coercing missing masks to truth.

All `BPQ*` columns, existing questionnaire indicators, mapped questionnaire fields
and researcher-selected structural columns reject **all imputation strategies**.
There is no override switch in this phase. They also reject invalid-value
replacement that would collapse response distinctions. Researchers can explicitly
exclude rows/columns, with the removal documented, but should first investigate
questionnaire eligibility and skip logic. Selecting structural-missingness row
removal now displays a selection-bias warning and stores it, with the structural
columns, in the operation audit. A skip must not be interpreted as No.

The official [BPQ_L codebook](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BPQ_L.htm)
documents questionnaire skip patterns and codes. Preserve Yes=1, No=2, refused=7,
unknown=9 and missing as separate states in original BPQ columns. Do not infer that
a missing BPQ030 or BPQ150 means No or infer applicability from missingness alone.
Literal labels such as `NA`, `unknown`, `refused` and `not applicable` are retained
as literal values. No generic missing-value sentinel recoding is introduced.

## Duplicate handling

Exact duplicates can be evaluated over all columns or a chosen subset. Reports
distinguish extra duplicate rows (`keep='first'`) from all records in a duplicate
group. Removal requires an explicitly confirmed operation and a first/last policy.

Participant identifiers come from the canonical mapping, or fall back to
`participant_id`/`SEQN`. Missing IDs do not constitute repeated participant IDs.
Counts include the number of affected records and distinct repeated IDs; their
records are inspectable. ID repetition can represent visits or repeated measures;
even exact duplicates are preserved unless removal is explicitly requested.

## Technical validation and units

`src/data/validation.py` reuses the earlier numeric conversion utility for
inspection without changing data. It distinguishes:

- **Integrity errors:** non-numeric representations and infinity in numeric or
  explicitly selected numeric columns; negative age; nonpositive mapped pressure,
  pulse and body measurements. Zero survey weights are not classified as invalid.
- **Missing measurements:** reported separately from invalid numeric cells.
- **Review flags:** systolic less than or equal to diastolic, incomplete pressure
  pairs, documented NHANES capture-limit violations and researcher-documented
  technical ranges. Unusual observations may be correct.

Individual pressure pairs are inspected when matching measurement indexes, single mapped pressure fields, numbered
BPXO columns or explicit `measurement_pairs` identify them. This catches
inconsistent individual readings even if averages appear consistent. Missing required mapped
pressure fields and unexpected types are reported, including after an explicit
column removal. Explicit invalid-to-missing replacement accepts only selected
columns and the selected nonnumeric/infinite/negative/zero rules; review flags
alone are never converted or removed automatically.

For uploads the initial unit is empty and unconfirmed. Confirming `kPa`, for
example, records that assertion; it does **not** convert it to mmHg. This phase
performs no unit conversion. **Pressure is compared only when both units are
confirmed and exactly compatible.** Unknown/different units generate
`unperformed_checks` with `unknown_units`/`incompatible_units`; zero flags must
not be interpreted as completed validation. Uploaded per-column `column_units`
can document mixed units without comparing or converting them. NHANES column
metadata cannot contradict its documented mapped or raw-reading units.

An explicit pair can be declared as
`measurement_pairs: [{"systolic": "visit1_sy", "diastolic": "visit1_di"}]`, with
each entry in `column_units` containing `unit`, `confirmed`, and optional
`source`. A mmHg/kPa pair is deliberately skipped. No conversion is inferred.

The existing NHANES data dictionary and official codebooks provide mmHg for
pressure, beats/minute for pulse, kg for weight, cm for height/waist, kg/m² for BMI
and years for age. Sources are retained with the unit metadata:
[BPXO_L](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BPXO_L.htm),
[BMX_L](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BMX_L.htm), and
[DEMO_L](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/DEMO_L.htm).
The NHANES systolic capture ceiling of 300 mmHg is a documented recording check,
not a clinical diagnostic cutoff and not a blanket limit for custom data.

The advanced JSON editor supports `numeric_columns`, `protected_columns`,
`outlier_columns`, `column_roles`, `column_units`, `measurement_pairs`, and
`technical_ranges`. Every technical range needs at least
one `min`/`max`, a nonempty `rationale` and a `unit` matching that mapped field's
confirmed unit metadata. No custom clinical ranges are supplied by the app.

## IQR screening

Finite numeric values define Q1 and Q3. A flag is outside
`[Q1 - k * (Q3 - Q1), Q3 + k * (Q3 - Q1)]`; `k` must be positive and finite.
Fewer than four finite observations are explicitly reported as insufficient for
this basic screening. When IQR is zero, any value different from the common
quartile can be flagged; this is especially important for coded variables.

The report includes original values, row positions, columns, bounds, cell counts,
affected row counts and percentages. The box plot uses the selected multiplier.
Default screening excludes participant IDs, questionnaires, numeric-coded
gender/race, survey design, **survey weights**, reading counts and unclassified
numeric columns. Explicit IQR requests for protected noncontinuous roles are
rejected. Unclassified numeric measurements require explicit selection or a
reviewed role declaration.

Profiling and operations share one selector and screening function. The overview
uses the first configured IQR operation's columns/multiplier, or global defaults
when none is configured. Every operation records its exact columns, multiplier,
bounds and row/cell sets on its own input. Later operations may have changed
inputs or explicitly different parameters; the audit identifies them. A default
flag-only operation and the overview on the same input have identical row sets.

Flagging leaves the table and original values unchanged. Row removal is optional
and requires an explicitly confirmed operation. Outliers are not diagnoses,
invalid measurements or automatic exclusion criteria. Bounds in before/after
reports are recomputed on each respective dataset, so changing flags does not
in itself demonstrate improved quality.

## Pipeline and reproducibility

The independent modules in `src/data/cleaning/` implement missing values,
duplicates, invalid values and outliers. `pipeline.py` validates versioned JSON,
deep-copies the full input and executes its `operations` array in order.
Unknown options, invalid confirmation values and unsupported versions are rejected.
Failure returns no partial output and never publishes an active dataset.

Example: an explicit row-completeness rule, not a recommendation:

```python
from src.data.cleaning.pipeline import execute_pipeline

configuration = {
    "schema_version": 1,
    "operations": [
        {"type": "missing", "strategy": "drop_rows",
         "columns": ["avg_systolic", "avg_diastolic"]},
        {"type": "outliers", "action": "flag",
         "columns": ["avg_systolic", "avg_diastolic"], "multiplier": 1.5},
    ],
}
result = execute_pipeline(full_original_frame, configuration, column_mapping,
                          source_type="builtin_nhanes")
```

Column removal uses `threshold` and explicit `columns`; imputation uses a strategy,
`columns`, and `confirm_medical_risk: true`. Constant values use `value` as a JSON
scalar. Duplicate removal uses `kind: exact|participant`, `keep: first|last`,
optional subset `columns`, and `confirmed: true`. Invalid replacement uses
`action: set_missing`, `columns`, `codes` and `confirmed: true`. Outlier removal
uses `action: remove` and `confirmed: true`. The advanced editor permits multiple
steps of one type and precise ordering without implementing a different engine.

The audit records configuration, step order, input/output dimensions, changed
status, affected cells, fill values/counts, removed original row positions and
removed columns. `output_original_row_positions` maps each output row back to its
zero-based position in the full input; the original table and mappings remain
recoverable. This is positional lineage, not a participant-ID surrogate.
Pandas and engine versions are recorded. Identical input, configuration and engine
produce the same values and deterministic internal CSV checksum; UUIDs/timestamps
identify each independently saved run.

`input_original_row_positions` maps each step input to the original source.
`removed_input_positions` and `removed_original_positions` distinguish the two
spaces. IQR flags include `input_position` and `original_position`; validation
issues include `position_space` and `original_positions`. Legacy
`removed_positions` remains an original-position alias; legacy IQR `position`
and `positions` refer to operation-input positions.

### Derived measurement dependencies (Astra C1)

Engine **version 3** reconciles existing Phase 2 measurement features before the
first operation and after every operation. Configuration and database row schema
remain version 1; the engine version is separately recorded. Exact formulas have
one implementation, `calculate_measurement_features`, also used by Phase 2:

| Existing feature | Dependency / exact rule |
| --- | --- |
| avg_systolic | BPXOSY1–3; mean of finite positive readings when at least two exist |
| avg_diastolic | BPXODI1–3; same mean rule |
| avg_pulse | BPXOPLS1–3; same mean rule |
| pulse_pressure | avg_systolic − avg_diastolic |
| mean_arterial_pressure | (avg_systolic + 2 × avg_diastolic) / 3 |
| bp_readings_count | Number of occasions with both finite positive systolic and diastolic |
| pulse_readings_count | Number of finite positive pulse readings |

This maintains existing features and introduces no new modeling feature. All
seven are managed for NHANES; uploaded NHANES-shaped tables with existing
features/raw readings are tracked too. Optional `derived_features` adds members
of this fixed registry, never disables known dependencies. The original column
registry freezes that contract through saving/reload, even if all raw columns
are explicitly removed.

A removed required source/intermediate column makes affected retained features
NA and `unavailable`, propagating through the dependency graph. Removed features
are not silently recreated. Unknown/incompatible source units or a contradictory
declared result unit also prevent a valid derived result. Missing observations
within a complete schema still follow the exact Phase 2 minimum-reading rules.

The audit records initial and per-operation corrections with original positions,
final consistency and units. Float consistency uses `rtol=1e-14, atol=0` for
historical CSV round trips; counts are exact. Reconciliation records every exact
change, including smaller serialization differences. Originals/history are never
rewritten. Legacy stale runs remain inspectable/exportable but analytical
activation is blocked; create a new verified run to correct them. All managed
features are required by default. Callers may explicitly declare a
`required_features` subset, checked on every analytical load.

## Persistence, history and active analytical data

An additive, idempotent savepoint migration creates `schema_migrations` version 5
and `preprocessing_runs`. Existing dataset rows, originals, canonical snapshots
and settings are retained. Foreign keys are enabled on every connection.

Runs contain UUID, dataset foreign key, run name/time, original input SHA-256,
output SHA-256, input/output dimensions, operations/configuration/quality JSON,
metadata JSON, managed storage path, success status and schema version. Only fully
successful runs are registered. Failed previews/executions appear as errors and do
not create misleading successful history entries.

```text
data/storage/datasets/<dataset_uuid>/
    original/                     # existing uploaded files, never replaced
    canonical.csv                 # existing Phase 4 view, never replaced
    metadata.json                 # existing dataset metadata
    processing/runs/<run_uuid>/
        cleaned.csv
        configuration.json
        quality_report.json
        metadata.json
```

NHANES continues referencing its existing prepared source file, as in Phase 4.
Each run's metadata stores original dimensions/names, mappings, original checksum,
full working-input checksum, source-file hashes, output dtypes/column names and
artifact hashes. Internal CSV snapshots use a deterministic, collision-checked
missing token. Literal `NA` and padded identifiers remain distinguishable from
missing values. A round-trip check refuses a save if values/types cannot be
restored accurately.

Files are staged in a separate UUID directory, written atomically with flush/fsync,
then renamed under a database transaction. Ordinary failures roll back the row
and remove only that attempt's staged output. Saving never overwrites an existing
destination. A process/host crash between rename and commit can leave an
unregistered directory; it is never automatically treated as a valid run or
activated. Back up SQLite and the full dataset folders together. Inspect such
directories manually against `preprocessing_runs` after a backup; no auto-delete or
automatic recovery is provided. File/directory durability under sudden power loss
also depends on the filesystem and host. `ProcessingRunService.consistency(id)`
and the history page now provide a read-only inventory of registered/corrupt runs
and unregistered processing directories. Unknown directories are not traversed,
adopted, activated or deleted; the report includes safe backup/recovery guidance.

Read/export/activation verify the source and all artifact checksums. Historical
rows reject SQL UPDATE/DELETE. Source datasets with processing history cannot be
deleted through the Phase 4 service or its database state transition. This
deliberately protects all successful runs and source recoverability. Filesystem
administrators can still modify files externally; checksums detect that condition.

`app_settings.active_dataset_id` continues identifying the original dataset.
`active_processing_run_id` stores the selected successful run separately. Cross-
dataset activation is rejected; switching the active parent clears its run.
A missing/corrupt processed selection raises an explicit error. It never falls
back to another analytical version. Returning to the original requires a
deliberate action, available on the cleaning page even after a processing error.

Each ongoing session binds its own dataset/run/SHA reference once. It never
adopts another session's selection during loading. Durable preferences are only
initial defaults for fresh sessions; atomic `active_selection_revision`
compare-and-swap prevents an old session from clearing/replacing a newer
preference. A stale session's deliberate choice remains local with a warning.
Loading and error handling never change durable preferences. This is isolation
of analytical input selection, not user authentication or access control. An
existing cleared session stays unbound until deliberate selection; clearing it
does not turn its next read into a fresh-session restore of another input.

Future analytical pages should use:

```python
from src.storage import get_catalog
from src.storage.active import ActiveDatasetService

frame = ActiveDatasetService(get_catalog()).load_working(st.session_state)
```

For a reproducible, explicit analytical contract:

```python
service = ActiveDatasetService(get_catalog())
reference = service.get_reference(st.session_state)
# Immutable AnalyticalInputReference(dataset_id, processing_run_id, output_sha256)
frame = service.load_input(reference, required_features=["avg_systolic", "avg_diastolic"])
```

Every load verifies parent/run UUIDs, the output SHA-256, artifact integrity and
required derived-feature consistency. For an original uploaded table, the SHA
identifies its verified full-table snapshot; for NHANES it identifies the source
CSV. It cannot silently substitute another version after failure.

`load_working` returns an independent full-column DataFrame for the selected run
or original. The existing `load_active` method remains the Phase 4 canonical view
for backward compatibility; it is not the analytical-version loader. Restoring
canonical state does not erase the durable processing selection.

## Exports and interpreting reports

History provides UTF-8 BOM CSV, configuration JSON and the complete quality JSON,
with run-specific filenames. Human-readable CSV exports use blank missing cells;
re-import using the configuration/metadata if exact literal-empty versus missing
distinctions matter. The internal snapshot/checksum is authoritative and may
differ from a public export's bytes. No PDF reporting is added.

Examples of responsible interpretation:

- A fall in missing cells after deleting rows can simply reflect excluding people
  with incomplete measurements. It is not proof of less biased research data.
- Many missing BPQ150 answers may reflect skips. They are not evidence that all
  excluded respondents were untreated or had no hypertension.
- A high pulse flagged by IQR warrants inspection of collection context and units;
  it is not evidence of an incorrect reading or a diagnosis.
- A repeated ID warrants reviewing visits and measurement dates before a
  first/last policy is applied.
- A no-op run has unchanged quality statistics. The interface says so and does
  not claim an improvement.

NHANES descriptive statistics here are **unweighted**. Nationally representative
inference requires the relevant weights, strata, PSU and survey methods. All 38
columns, including `WTMEC2YR`, `SDMVSTRA`, `SDMVPSU`, `INDFMPIR`, `RIDRETH3` and
original BPQ responses, remain present by default. No scaling, encoding,
new feature, correlation, hypothesis test, model or diagnosis is implemented.

## Verification

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe -m compileall -q app.py src pages scripts tests
.venv\Scripts\python.exe scripts/verify_phase5.py
.venv\Scripts\python.exe scripts/verify_phase5_remediation.py
# Optional development-only Chrome QA (not a runtime dependency):
.venv\Scripts\python.exe -m pip install playwright
.venv\Scripts\python.exe scripts/verify_phase5_browser.py
```

The real-data check uses `reports/phase5/nhanes-library` and a fresh Python process,
not the application library. It requires a local prepared adult file; it compares
available baseline hashes or captures current original-file hashes on startup. The browser check
uses `reports/phase5/browser-library` with an explicitly labeled synthetic fixture;
it never presents that fixture as NHANES research data. Chrome must be installed.
All QA libraries, research outputs and logs remain ignored by Git.

See [Phase 5 verification results](phase5_verification.md) for executed checks,
real NHANES aggregate results, screenshots and remaining limitations.

### Final Phase 5 safeguards

Logical values in measurement columns count as invalid, including individual
booleans mixed with numeric readings. A mean still requires two positive,
finite measurements. Repeated readings are paired by a shared measurement
index. For custom groups without identifiable indexes, supply explicit pairs.
Column-specific units take precedence. A technical range with an unknown or
mismatched effective unit is skipped and listed in the validation report.

An explicit questionnaire role protects a column from imputation and invalid
value replacement. Dropping rows on protected questionnaire or structural
columns requires `confirmed: true` when rows would be removed. The preview
records the selection-bias warning. Invalid-value replacement rejects identifiers.

The catalog verifies the SHA-256 of the in-memory bytes passed to the parser
for original and canonical loads, including the built-in NHANES source.
