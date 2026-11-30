# Phase 5 Astra remediation verification — November 30, 2026

This report supersedes the original Phase 5 completion conclusions at `588b6fa`.
Astra rejected that version for C1 and M1–M5. Those findings were treated as
implementation defects, not documentation exceptions. Only Phase 5 remediation
was performed; no Phase 6 algorithm or workflow was started. Independent audit
acceptance has not been claimed.

## Final implementation verification (engine version 3)

Both complete suites ran in temporary project copies with isolated application
storage. The publishable source passed 208 tests. The local integration with the
pending IRANSansX migration passed 217 tests. Six additional regressions cover
boolean readings (including upload through analytical activation), original-byte
checksum verification, incomplete numbered visits, effective range units, and
questionnaire/identifier protection.

The real NHANES verification reproduced 6,064 rows, 38 columns, 19,502 missing
cells and exactly 2,141 IQR flags across 726 rows. All seven measurement features
matched the independent formulas after edits and after process restart.
All seven existing research files matched the established Phase 5 SHA-256
baseline, including the original canonical snapshot.

The checkpoints below describe the earlier remediation and its test inventory.

## Executed test environments

| Environment | Historical Astra context | Executed full-suite checkpoint | Final affected-suite confirmation |
| --- | ---: | --- | --- |
| Committed source without the uncommitted typography migration | 173 tests reported by Astra | **201 passed**, 19.182 seconds | **69 passed**, 16.159 seconds |
| Actual local working tree including the typography migration | 182 tests reported by Astra | **210 passed**, 20.247 seconds | **69 passed**, 15.562 seconds |

The 9-test difference is the existing uncommitted typography test file. There
are **29 added regressions**: 18 engine/metadata tests, 10 persistence/session
checks and one UI corruption/recovery test. Existing tests were retained;
expectations requiring the audited unsafe behavior were changed explicitly:
unknown units are no longer compared, unclassified numeric IQR fixtures select
columns explicitly, failed loads do not mutate shared preferences, and corrupt
processed inputs no longer fall back automatically. Every reported run completed
without failures or skips.

After the full-suite checkpoints, final review found one more M1 edge: a cleared
legacy-view session could otherwise restore a foreign durable default on its next
read. Commit `a4e3837` preserves a cleared-selection marker until deliberate
selection, with one additional regression. The four affected suites (dataset
library, processing runs, processing remediation, cleaning UI) were then rerun
in both environments: 69 passed each. Current discovery inventories are 202
committed / 211 local tests. A single full invocation with those final counts is
not claimed; the full checkpoints plus final affected-suite executions are
reported separately rather than inflating executed results.

The committed suite ran from a clean `git archive` of code commit `e00d8a8`, with
no `src/ui/` migration package or typography test file. Actual research source
files were copied byte-for-byte into that ignored verification checkout so real
NHANES tests executed rather than being skipped. The local suite ran on the
actual working tree. Every suite used a separate temporary `BP_DATA_HOME`.
No existing application database was replaced or used as integration-test storage.

Commands executed:

```text
python -m unittest discover -s tests -v
python -m pip check
python -m compileall -q app.py src pages scripts tests
python scripts/verify_phase5_remediation.py
```

`pip check` returned `No broken requirements found.` Compilation and Git
whitespace checks passed. Logs and machine-readable outcomes are local under
ignored `reports/phase5-remediation/`, including `local-tests.log`,
`committed-tests.log`, `local-test-result.json`, and `committed-test-result.json`.
The new UI failure path was executed with Streamlit AppTest. Existing screenshots
were preserved unchanged; no claim is made that new Chrome screenshots were
captured during this remediation.

## Finding-by-finding result

| Finding | Implemented behavior | Regression evidence |
| --- | --- | --- |
| C1: stale derived features | Explicit dependency graph; exact Phase 2 formulas shared by preparation and cleaning; reconciliation after each step; missing/conflicting dependencies invalidate descendants; analytical activation/load rechecks actual values | All seven checked after source edits, save, activation and a fresh process; removed raw/intermediate/all-raw cases; legacy stale run blocked without rewriting history |
| M1: cross-session interference | Immutable dataset/run/SHA input references; session-bound loading; atomic revision/CAS preference writes; stale choices remain local with warning; no implicit original fallback | Two sessions/two datasets, stale clear prevention, explicit SHA enforcement, corrupt input failure, actual read-buffer checksum and deliberate original selection |
| M2: inconsistent IQR | Shared role-aware selector and multiplier; exact column/row/cell sets; no default identifiers, category codes, weights/design, counts or unknown numeric fields | Exact row sets compared across overview, operation and independent NumPy reference, including gender and NHANES weights |
| M3: nullable numeric failure | Missing boolean masks are filled False before positional conversion; nullable Int64/Float64 supported across profiling/validation/execution/JSON reports | Five-row missing-value reproducer, all-missing nullable columns, zero-row inputs and empty configuration |
| M4: invalid pressure comparisons | Confirmed compatible units required; per-column unit metadata and explicit/numbered/ordered pairs; individual readings checked; unperformed checks reported | Unknown/mixed units, hidden individual inconsistency, explicit pairs, legitimate extremes retained and contradictory NHANES metadata rejected |
| M5: identifier imputation | Known/mapped IDs protected from mean/median/mode/constant; separate scientific roles; leading zeros retained | Nullable numeric and zero-padded custom IDs/SEQN reject imputation and remain unchanged |
| S1: unregistered run directories | Read-only processing consistency inventory and backup/manual-recovery guidance | Simulated interrupted directory reported without traversing, registering or deleting it; prior run verified |
| S2: ambiguous positions | Explicit input/original position spaces and per-step lineage | IQR after row removal reports input position 4 and original position 5 for the same record |
| S3: structural deletion risk | Selection-bias warning in UI and persisted operation audit | BPQ150-based removal records affected structural columns and warning |
| S4: numeric dtype mistaken for measurement | Explicit role metadata in profiles/configuration/selection | ID, gender code, survey weight/design, continuous BMI and unknown numeric code have distinct roles |

Representative regression files:

- `tests/test_phase5_remediation.py`: 18 engine/unit/role/nullable/lineage checks.
- `tests/test_processing_remediation.py`: 10 persistence/restart/session/SHA checks.
- `tests/test_cleaning_page.py`: additional corrupt-run error and deliberate
  original-selection scenario.
- Existing `test_data_cleaning.py`, `test_processing_runs.py` and
  `test_dataset_library.py` continue exercising previous behavior with the
  intentional safety changes described above.

## Independently recalculated NHANES reference

The existing local CDC adult extract was read as-is. NumPy reference calculations
use an explicit list of 21 continuous fields, independently of the engine's
column-role resolver and IQR function. No survey weight or coded category is in
that reference. Full row **and cell sets**, not just counts, were compared.

| Original-table check | Executed result |
| --- | ---: |
| Rows / retained columns | 6,064 / 38 |
| Missing cells | 19,502 |
| Missing percentage | 8.463234273% |
| Extra exact duplicates | 0 |
| Records with repeated SEQN | 0 |
| Corrected default IQR columns | 21 |
| Corrected default IQR rows | **726** |
| Corrected default IQR cells | **2,141** |
| Reference/overview/operation exact sets | Identical |

The old 1,069-row overview included a survey weight; its default operation
screened every numeric field and flagged 3,471 rows. Both old counts were
reproduced before remediation. The corrected 726-row result follows the reviewed
continuous-field policy and is not an improvement claim or automatic exclusion.
The flagged-row set SHA-256 is:

```text
5bdc3961bd4850049ed506cfa81ee9f3bc188ed21b2156214347c6e82733ce49
```

In an isolated real-data QA run, explicit median imputation of missing
`BPXOSY2`, `BPXODI2` and `BPXOPLS2` changed 624 raw cells. The seven existing
measurement features were recomputed, with 451 exact per-step derived-cell
changes recorded. All seven matched separately written NumPy formulas after
saving/activation and again in a fresh Python process. Output dimensions remained
6,064 by 38. A prior successful run's checksum remained unchanged.

This imputation was solely a configured software QA exercise, not an endorsed
research treatment of missing medical measurements. No questionnaire field was
imputed. All statistics are unweighted descriptive quality screening, not
national estimates or diagnoses.

The same NHANES reference and persistence checks ran against the clean committed
engine in its separate checkout. Row-set fingerprints, counts and source SHA
matched the working-tree check; all seven features were restored consistently.
Results are in local `nhanes-verification.json` and
`committed-nhanes-verification.json`.

## Reproduced nullable failure

The full Astra executable/report fixture was not supplied. A minimal five-row
Int64 case matching the reported defect was reconstructed, including `pd.NA`
and an IQR-eligible sample. Executing the original `588b6fa` outlier function
against it produced exactly:

```text
TypeError: boolean value of NA is ambiguous
```

The Int64 and Float64 forms now run with `{}` configuration through profiling,
validation, execution and strict JSON serialization. Baseline trace and the
original 1,069/3,471 mismatch are retained in local `reproductions.json`.

## Original-data and workspace integrity

All seven research files retained their baseline SHA-256 hashes:

- Four original `BMX_L`, `BPQ_L`, `BPXO_L`, `DEMO_L` XPT files.
- `data/processed/nhanes_adults.csv` and `nhanes_merged.csv`.
- The pre-existing built-in dataset's `canonical.csv`.

The adult-source checksum remains:

```text
49baf748aa6b76a841fb00522c843e9a2655a1ee1ffde083371c0f25b73ebadc
```

The existing uncommitted typography files, scripts, screenshots, requirements,
font/static configuration and pending `src/ui.py` replacement were preserved.
Only the requested remediation block overlaps README; its typography edits stay
unstaged. Tests used temporary homes or new UUID-specific QA libraries, never
an existing database. No research table, database, virtual environment, temporary
artifact or font binary is part of these commits.

Code commits:

- `159b4f3`: derived dependencies, roles, units and shared nullable-safe screening.
- `e00d8a8`: session-bound inputs, activation/SHA guards, consistency inventory and UI.
- `a4e3837`: cleared sessions cannot silently rebind to another session's default.

The documentation/verification commit follows those code commits. Remote history
was fetched and checked as an ancestor before publication; no force push or
history reset is used. The completion report records the final commit/push state.

## Remaining limits and independent re-audit

- No automatic unit conversion. Unknown or nonidentical labels require researcher
  review; the app explicitly reports checks that were not performed.
- Legacy inconsistent runs cannot be repaired in place. They remain historical
  artifacts; a new run is required for analytical use.
- No automatic orphan adoption/deletion. Recovery is a backed-up manual process.
- Unknown column roles and custom pairing/unit metadata require scientific review.
- Session isolation is not authentication. Durable defaults remain installation-
  wide and existing local-storage privacy limitations still apply.
- No new interactive-browser screenshot pass was claimed for this remediation;
  AppTest verifies the changed UI control/error paths.

No supplied C1, M1–M5 or S1–S4 implementation finding remains knowingly unaddressed
within the tested scope. This is engineering verification for a new independent
Astra audit, not a claim of independent acceptance. See the
[data cleaning guide](data_cleaning_guide.md) for formulas and API contracts.
