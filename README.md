# Blood Pressure Data Mining

Phase 9 adds Decision Tree and Random Forest regression to the existing Persian
modeling page, with small training-only GroupKFold searches and saved Phase 7
assignments. See the [Phase 9 guide](docs/phase9_guide.md) and
[Persian verification report](docs/phase9_report_fa.md). Phase 10 is not started.

Phase 8 trains mean-baseline, Linear Regression and Ridge models on the saved
Phase 7 assignments, with training-only grouped Ridge cross-validation.
See the [Phase 8 guide](docs/phase8_guide.md) and
[Persian results report](docs/phase8_report_fa.md).

Phase 7 adds a reproducible group train/test split and training-only sklearn
preprocessing for the approved Phase 6 A/B datasets. See the
[Phase 7 guide](docs/phase7_guide.md) and
[Persian verification report](docs/phase7_report_fa.md).

Phase 6 now provides the prespecified NHANES feature sets A and B, a Persian
feature engineering page, leakage checks, and reproducible CSV bundles.
See the [Phase 6 guide](docs/phase6_feature_guide.md) and
[Persian completion report](docs/phase6_report_fa.md) for scientific definitions,
executed checks, screenshots, and local output locations.

A lightweight, web-based application for academic research on blood pressure
datasets. The application is being developed incrementally across twenty phases.
**Phases 1–5 are implemented: project initialization, official CDC NHANES
preparation, dataset import/schema review, a persistent local dataset library,
and an auditable data quality and cleaning engine.**

The initial application provides a Persian home page, a sidebar with home
navigation, a consistent light theme, and a research-use-only notice. The browser
title is **Blood Pressure Data Mining**; the visible heading is its Persian
equivalent. All application-authored interface text is Persian, except the
English product name. Source code and technical documentation use English.

**Research use only. This application is not a medical device and must not be
used for diagnosis, treatment, or clinical decisions.**

## Technology stack

- Python 3.11 or newer
- Streamlit for the web interface
- Pandas and NumPy for XPT reading, dataset integration, and feature preparation
- openpyxl for in-memory XLSX worksheet reading
- SQLite via Python's standard `sqlite3` for local dataset metadata
- Git for version control

The Phase 1 home content is preserved. The new Persian dataset management page
imports local prepared NHANES data or custom CSV/XLSX files in session memory.
Confirmed imports can be explicitly saved in the local SQLite/filesystem library;
no database server or machine learning library is required. Preparation scripts
download public-use data directly from the official CDC website; opening the
web page does not download datasets.

## Directory structure

```text
blood-pressure-data-mining/
|-- app.py
|-- pages/
|   |-- .gitkeep
|   |-- 1_Dataset_Management.py
|   `-- 2_Dataset_Library.py
|-- src/
|   |-- __init__.py
|   |-- ui.py
|   |-- dataset_page.py
|   |-- library_page.py
|   |-- storage/
|   |   |-- __init__.py
|   |   |-- repository.py
|   |   |-- files.py
|   |   |-- catalog.py
|   |   `-- active.py
|   `-- data/
|       |-- __init__.py
|       |-- schema.py
|       |-- dataset_import.py
|       |-- dataset_validation.py
|       |-- dataset_session.py
|       |-- nhanes_loader.py
|       `-- nhanes_report.py
|-- data/
|   |-- .gitkeep
|   |-- raw/
|   |   |-- .gitkeep
|   |   `-- {BPXO_L,DEMO_L,BMX_L,BPQ_L}.xpt  (local only)
|   |-- processed/
|   |   |-- .gitkeep
|   |   |-- nhanes_merged.csv  (local only)
|   |   `-- nhanes_adults.csv  (local only)
|   |-- metadata/
|   |   `-- source_manifest.json
|   |-- app.db                    (local only; created on use)
|   `-- storage/datasets/<UUID>/  (local only; saved originals, CSVs, metadata)
|-- scripts/
|   |-- download_nhanes.py
|   `-- build_nhanes_dataset.py
|-- docs/
|   |-- dataset_provenance.md
|   |-- data_dictionary.md
|   |-- data_quality_report.md
|   |-- dataset_import_guide.md
|   |-- dataset_library_guide.md
|   `-- screenshots/
|       `-- phase3-*.png, phase4-*.png
|-- tests/
|   |-- .gitkeep
|   |-- test_app.py
|   |-- test_dataset_import.py
|   |-- test_dataset_library.py
|   `-- test_nhanes_data.py
|-- .streamlit/
|   `-- config.toml
|-- requirements.txt
|-- .gitignore
`-- README.md
```

`app.py` is the application entry point and home page. `pages/` contains the
dataset management and library pages, `src/` holds shared Python modules, and `tests/` holds
automated tests. `.gitkeep` files preserve directories in Git. The local
`.venv/` environment is created during installation and is not tracked.

## Installation on Windows (PowerShell)

Install Python 3.11+ and Git first. Open PowerShell and enter the project folder:

```powershell
cd E:\PROJECTS\DataMining\blood-pressure-data-mining
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
streamlit run app.py
```

If Python is available as `py` instead, use `py -3 -m venv .venv` to create the
environment after confirming `py -3 --version` reports Python 3.11 or newer.

If PowerShell blocks activation, activation is optional. Use the virtual
environment's executables directly, without changing execution policy:

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\streamlit.exe run app.py
```

## Installation on Linux / WSL

Install Python 3.11+, its virtual environment support, and Git using your
distribution's package manager. For example, on Ubuntu/Debian, install
`python3-venv` if creating the environment reports that `venv` is unavailable.
Use a Python installation that satisfies the version requirement.

```bash
cd /path/to/blood-pressure-data-mining
# For the Windows workspace in WSL, this is:
# cd /mnt/e/PROJECTS/DataMining/blood-pressure-data-mining
python3 --version
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
streamlit run app.py
```

Windows and Linux/WSL need separate virtual environments; do not reuse a Windows
`.venv` from WSL. Without activation, use `.venv/bin/python -m pip install -r
requirements.txt` and `.venv/bin/streamlit run app.py`.

## Running the application

Always run from the project root so Streamlit reads `.streamlit/config.toml`:

```bash
streamlit run app.py
```

Open the local URL printed in the terminal (normally `http://localhost:8501`).
Press `Ctrl+C` in that terminal to stop the server. Use `deactivate` to leave an
activated virtual environment. For a local headless session:

```bash
streamlit run app.py --server.headless=true --server.address=127.0.0.1
```

The theme uses system fonts with Persian glyph support and does not download
third-party fonts. Application content and sidebar content use scoped CSS for
RTL direction and right alignment. The sidebar uses Streamlit's automatic
initial state so it can start collapsed on narrow screens. Streamlit's built-in browser controls and
system dialogs can still use English or left-to-right layout. RTL CSS relies
on Streamlit DOM attributes and should be rechecked when upgrading Streamlit.

## Phase 2: prepare the official research dataset

From the project root, with the virtual environment active:

```bash
python scripts/download_nhanes.py
python scripts/build_nhanes_dataset.py
python -m unittest discover -s tests -v
```

The downloader checks and reuses valid registered sources. Use
`python scripts/download_nhanes.py --force` only to deliberately download them
again. Network errors never cause a synthetic fallback; manual acquisition and
`--register-existing` are documented in the provenance guide.

The actual CDC August 2021–August 2023 files contain 7,801 BPXO records, 11,933
demographics records, 8,860 body measurement records, and 8,501 questionnaire
records. Left joins validated on SEQN retain 7,801 participants and all 64
original variables. The primary adult extract has **6,064 participants aged
20+ and 38 columns**. No adult is removed merely for incomplete measurements.

Seven numerical features require at least two valid readings for each mean;
four additional indicators encode reported history/treatment without inventing
diagnoses. Original readings and questionnaire codes remain available.

**All quality-report statistics are unweighted descriptions of these sample
records. Population-level estimates require appropriate examination weights
and design-aware methods using WTMEC2YR, SDMVSTRA, and SDMVPSU.**

- [Dataset provenance, reproducibility, and manual acquisition](docs/dataset_provenance.md)
- [Variable meanings, units, formulas, and missing-value rules](docs/data_dictionary.md)
- [Generated quality report with every variable's missingness and summaries](docs/data_quality_report.md)
- [Recorded official source URLs, timestamps, and SHA-256 checksums](data/metadata/source_manifest.json)

## Phase 3: dataset import and preview

Run `python -m pip install -r requirements.txt` to install the XLSX reader, then
start `streamlit run app.py` and choose **ورود و دریافت داده‌ها** in the sidebar.
The app requires Streamlit 1.50+ for the current interactive table sizing API.

- Load the local Phase 2 adult CSV on demand, or upload CSV/XLSX. If the prepared
  CSV is missing, the page displays the Phase 2 preparation commands.
- Select CSV encoding/delimiter or an Excel worksheet, then explicitly read the
  file. Invalid formats, malformed rows, empty tables, and duplicate/blank
  column names produce Persian error messages.
- Inspect the original first 20 rows, all column names/types, missingness,
  duplicate rows, and numeric/category column counts.
- Review all 12 automatic field suggestions and change mappings manually.
  Ambiguous aliases remain unselected. Required usable systolic/diastolic fields
  and mapping conflicts are checked before confirmation.
- Confirm to create a separate canonical preview in session memory. Individual
  NHANES reading groups reuse the Phase 2 mean with at least two valid readings.
  Missing values and all original columns/rows remain available.
- Download the header-only CSV template or clear the current session dataset.

Uploads are limited to 20 MiB, 100,000 rows, 200 columns, and 2,000,000 cells.
Unsaved imports remain in the current Streamlit session without a shared cache.
A restart, session expiration, or browser reload can lose unsaved data. Phase 4
adds explicit saving after confirmation; it never overwrites NHANES files.
Unknown questionnaire responses never become No; custom questionnaire encodings
remain the researcher's responsibility.

Full instructions, aliases, units, limits, validation rules, and a CSV header
example: [dataset import guide](docs/dataset_import_guide.md).

Screenshots contain interface controls and aggregate information only:
[desktop import](docs/screenshots/phase3-desktop.png),
[desktop mapping](docs/screenshots/phase3-mapping.png),
[mobile import](docs/screenshots/phase3-mobile.png), and
[mobile mapping](docs/screenshots/phase3-mobile-mapping.png).

## Phase 4: persistent Dataset Library

After confirming a Phase 3 mapping, enter a name/description and explicitly choose
**ذخیره در کتابخانه دیتاست‌ها**. Open **کتابخانه دیتاست‌ها** from the sidebar to
search, filter, sort, inspect, activate, rename, export, or delete saved uploads.
Duplicate names/content are warned about and never overwrite earlier UUIDs.

SQLite stores metadata in `data/app.db`; original uploads, canonical CSVs, and
metadata manifests live in `data/storage/datasets/<UUID>/`. Original CSV/XLSX
bytes are retained when available; otherwise a clearly labeled tabular CSV
fallback is saved. Invalid/unconfirmed mappings cannot be saved. All database
and research files remain outside Git. No new dependencies are required.

The library automatically registers an existing prepared NHANES adult file under
its official built-in name, reading actual dimensions and referencing the
existing source instead of copying it. This entry cannot be edited or deleted.
Missing or changed reference files are reported; there are no automatic downloads.

The catalog and files survive restarts and browser refreshes. The last active
UUID is saved in SQLite and restored into session state when intact. This is a
**shared local-installation preference**, not a per-user setting. Invalid active
selections are cleared gracefully. Only selected/active data are loaded; the
listing itself uses metadata. SHA-256 verification and a full consistency-check
action detect missing/modified files and interrupted operations.

**Privacy:** storage is on the machine hosting Streamlit. There is no
authentication, multi-user access control, or encryption at rest. Anyone with
sufficient access may read the files. Do not use identifiable patient data in a
public deployment without additional controls. The app sends no medical data
to external APIs and makes no HIPAA or production-security claim.

See the [Dataset Library guide](docs/dataset_library_guide.md) for the complete
SQLite schema, service interfaces, lifecycle/error handling, privacy limitations,
backup/restore instructions, and optional `BP_DATA_HOME` storage relocation.
Screenshots: [desktop library](docs/screenshots/phase4-desktop.png),
[built-in details](docs/screenshots/phase4-details.png), and
[mobile library](docs/screenshots/phase4-mobile.png).

## Phase 5: data quality, cleaning and validation

Open **پاک‌سازی و آماده‌سازی داده‌ها** and select an existing library dataset.
Run full-column profiling, inspect missingness and duplicates, review technical
validation and units, and screen numeric observations with configurable IQR.
These are data-quality checks, not diagnoses or nationally weighted estimates.

No cleaning is selected by default. Explicitly configure ordered operations,
preview actual before/after counts and affected records, confirm execution,
inspect the result, then save a separately named processing run. Optional actions
include selected row/column removal, mean/median/mode/constant imputation,
confirmed duplicate removal, selected invalid-to-missing replacement and
confirmed outlier removal. BPQ and other protected structural questionnaire
variables reject imputation; missing and unknown answers never become No.

Runs preserve all original columns by default, including the 38-column NHANES
table and survey variables. Original files and canonical snapshots remain
untouched. An additive SQLite migration stores immutable `preprocessing_runs`,
with separate atomic output folders, checksums, configurations, complete quality
reports and original-row lineage. Source datasets with processing history cannot
be deleted through the library. Historical versions can be inspected, compared,
downloaded as CSV/JSON, and explicitly activated without changing the original
dataset ID. Future analyses use `ActiveDatasetService.load_working(state)`;
the existing `load_active` remains the Phase 4 canonical view.

Plotly is the only runtime dependency added for Phase 5. Full instructions,
research cautions, storage details, service APIs, and configuration examples:
[data cleaning guide](docs/data_cleaning_guide.md). Executed checks and actual
NHANES aggregates: [Phase 5 verification](docs/phase5_verification.md).
Screenshots use an explicitly labeled **synthetic software fixture**:
[desktop before](docs/screenshots/phase5-desktop-before.png),
[desktop after](docs/screenshots/phase5-desktop-after.png),
[missingness chart](docs/screenshots/phase5-missingness.png), and
[mobile](docs/screenshots/phase5-mobile.png).

### Phase 5 independent-audit remediation

The Astra findings are addressed by engine version 2; configuration/database row
schema remains version 1. Existing Phase 2 measurement features are reconciled
with their original formulas after source changes. Removed/incompatible
dependencies become unavailable and block required analytical activation;
historical stale runs remain immutable and cannot bypass fresh consistency checks.

Each analytical input now has an explicit dataset UUID, processing-run UUID
(or deliberate original selection), and verified output SHA-256. Sessions retain
their own references; revision-checked preference writes prevent stale sessions
from overwriting newer selections. Corrupt processed inputs raise an error and
never silently fall back to originals.

Scientific column roles protect identifiers from imputation and exclude numeric
category codes, survey weights/design and unknown numeric fields from default
IQR. Overview/operation screening share exact column/multiplier selection.
Nullable numeric masks are safe. Pressure comparisons require confirmed matching
units and inspect individual paired readings; unknown/mixed units are reported
as checks not performed. Read-only processing consistency reports identify orphan
directories; row audits distinguish intermediate and original positions.

Run `python scripts/verify_phase5_remediation.py` for independent NumPy NHANES
references and isolated save/activate/restart checks. See the updated
[cleaning guide](docs/data_cleaning_guide.md) and
[verification report](docs/phase5_verification.md) for per-finding regressions,
separate committed/local test results, integrity checks and limitations.

## Future expansion (not implemented)

Later phases may add scaling/encoding, statistical analysis, correlation
analysis, clustering, association rule mining, machine learning, and report
generation. Add pages to `pages/` and put reusable logic in
`src/` when those phases are explicitly requested. There are no placeholder
module implementations, inactive action buttons, example patients, or invented
statistics in the interface. No scaling, statistical dashboard,
correlation analysis, clustering, association
rules, machine learning, or PDF report is implemented.

## Data and credentials

Keep research datasets under `data/`; raw XPT files, CSV extracts, SQLite databases
and journals, and managed library files are ignored. Only directory placeholders and the explicit source manifest are
tracked there. The documentation includes aggregate quality statistics without
participant-level records. Common dataset formats, local reports, environment
files, and Streamlit secrets are also ignored. Review `git status` and staged changes before
committing: ignore rules cannot identify every possible form of sensitive data.
Never commit credentials or personal medical information.

## Verification

After installation, check dependency compatibility and Python syntax:

```bash
python -m pip check
python -m compileall -q app.py pages src scripts tests
python -m unittest discover -s tests -v
```

Then launch the application and check the Persian home page, sidebar home link,
research notice, right alignment, and narrow-screen layout. Unit tests use
explicitly synthetic fixtures only inside temporary test directories. The real
CDC integration check runs when all four downloaded files exist; otherwise it
is explicitly reported as skipped. It checks source hashes, XPT loading, selected
variables, joins, and preservation of original source values.

### Phase 4 verification record

Executed on Windows with Python 3.13.13, SQLite 3.50.4, Streamlit 1.67.0, Pandas
3.1.1, NumPy 2.5.5, and openpyxl 3.1.5:

- The complete automated suite covers the preceding phases plus temporary
  SQLite/filesystem libraries, original-byte and typed-CSV persistence, hashes,
  duplicates, parameterized searches, atomic write failures, rollback, invalid
  paths, missing files, protected built-ins, partial deletion/retry, activation,
  fresh connections/state restoration, and Streamlit save/edit/export controls.
  **101 tests passed with no skips**, including all 68 preceding tests.
- No synthetic test fixture is saved into the real project's data directories;
  test services and AppTest use temporary libraries. Real NHANES integration
  tests read the existing source/extract without changing it.
- In headless Edge 158.0.4370.45, saved a two-row/four-column synthetic CSV using
  the real uploader and confirmed mappings in an isolated temporary library.
  Stopped the actual Streamlit process, started a fresh process, and confirmed
  the catalog entry survived. Activated it, refreshed the browser, verified
  active-ID restoration, renamed it without changing its UUID, downloaded the
  canonical CSV and byte-identical original, then deleted its files and DB row
  only after explicit confirmation.
- The built-in reference read the actual 6,064 rows and 38 original columns and
  exposed no rename/delete controls. Service and SQL protection are also tested.
- Desktop (1440 x 1200) and mobile (390 x 844) library layouts were checked and
  screenshots inspected; RTL/right alignment and the collapsed mobile sidebar
  worked, with no horizontal page overflow or JavaScript page errors.
- Re-ran the complete Phase 3 browser import/worksheet/mapping workflow after
  integration. Re-executed the Phase 2 build and confirmed both research CSV
  SHA-256 hashes were unchanged. Compilation and `pip check` passed.

The verification uploads lived only in temporary BP_DATA_HOME libraries. The
saved test entry was deleted; committed screenshots show built-in metadata and
aggregate counts only. Browser tools are not application dependencies. Windows
and the installed versions were exercised; Linux/WSL and Python 3.11 were not
separately run. The active preference is local-installation-wide, storage is
unencrypted, and hard crashes can require restoring a matching DB/files backup.

### Phase 3 verification record

Executed on November 29, 2026, with Python 3.13.13, Streamlit 1.67.0, Pandas
3.1.1, NumPy 2.5.5, and openpyxl 3.1.5 on Windows:

- Entire automated suite: **68 tests passed, no skips**, including all 25 Phase 2
  tests, the preserved Phase 1 home checks, and new import/schema/session tests.
- CSV/XLSX tests cover parsing, worksheet selection, encodings, malformed and
  empty files, duplicate headers, formulas, long textual IDs, size limits,
  detection, ambiguity, numeric compatibility, missingness, duplicates, manual
  conflicts, shared NHANES averages, and canonical generation.
- Actual prepared NHANES loading produced 6,064 rows and 38 original columns;
  all 12 canonical fields were detected. The canonical view retains 6,064 rows,
  with 207 missing systolic/diastolic/pulse averages.
- Streamlit AppTest verified no automatic data loading, absent-file commands,
  load reuse, confirmation, conflict errors, invalidation on changed mappings,
  navigation persistence, and clear behavior.
- Headless Microsoft Edge 158.0.4370.45 verified real uploads, CSV conversion
  warnings, ambiguous/manual mappings, XLSX Second-sheet selection, malformed CSV
  handling without replacing the previous dataset, NHANES import, sidebar
  navigation, confirmation, clearing, and template download.
- Desktop 1440 x 1200 and mobile 390 x 844 screenshots were inspected. The page
  and populated mapping controls have RTL/right alignment, the mobile sidebar
  starts collapsed, no horizontal page overflow occurred, and the browser
  reported no JavaScript page errors. Tables retain their own horizontal scroll.
- Re-executing the Phase 2 real-data build produced identical CSV hashes after
  sharing its averaging function; no preparation behavior changed.
- Dependency compatibility and Python compilation passed.

Browser automation ran in a separate temporary environment, not an application
dependency. Checks cover the installed versions; Python 3.11 and Linux/WSL were
not separately run. Streamlit's native uploader/table/browser controls can still
show English. Numerical warnings are initial consistency checks, not a full
clinical plausibility assessment. Units are reviewed manually; no automatic
conversion or questionnaire interpretation is applied to arbitrary custom codes.

### Phase 2 verification record

Executed on Windows on November 29, 2026, using the versions listed below:

- Four official CDC XPT downloads succeeded; all SEQN identifiers were unique.
- A second downloader run reused every file without rewriting it.
- The full merge and adult extract were successfully built from those files.
- `python -m unittest discover -s tests -v`: **25 tests passed, no skips**,
  including real CDC integration and independent synthetic XPT parsing.
- Tests cover selection, identifiers, merge integrity, measurement averages,
  derived pressures/counts, adult filtering, questionnaire skips/unknowns,
  blank SAS character missingness, download metadata, force/reuse behavior,
  malformed manifests, checksums, HTTP failures, invalid payloads, and manual
  registration. Synthetic fixtures never become research results.
- Dependency compatibility and Python compilation passed.
- Rebuilding produced identical SHA-256 hashes for both CSV outputs. CSV
  round-trip, adult filtering, independently calculated real-data averages and
  pressure formulas were checked. The unchanged Phase 1 app also passed an
  AppTest rendering check.

The generated quality report documents the actual source and output hashes,
all merge counts, and complete missingness/statistical summaries.

### Phase 1 verification record

Executed on Windows on November 29, 2026, with Python 3.13.13, Streamlit 1.67.0,
Pandas 3.1.1, and NumPy 2.5.5:

- Installed `requirements.txt` in the project's `.venv/` successfully.
- `python -m pip check`: no broken requirements.
- `python -m compileall -q app.py src`: successful.
- Imported the app, `src`, Streamlit, Pandas, and NumPy successfully.
- Executed a temporary Streamlit `AppTest` smoke check: home page rendering,
  Persian headings, research notice, home link, and rerun passed without app
  exceptions.
- Started the real server using `streamlit run app.py` with headless/local
  address options; `/` and `/_stcore/health` returned HTTP 200, with health `ok`.
- Executed a temporary Playwright check in Microsoft Edge 158.0.4370.45 at
  1440 x 1050 and 390 x 844: page title, Persian content, research notice, working
  home link, RTL direction, and right alignment passed. The mobile sidebar
  started collapsed, no horizontal overflow occurred, and no JavaScript page
  errors were reported. Desktop and mobile screenshots were also inspected.
- Checked Git whitespace and confirmed dataset and credential paths are ignored.

Browser automation was installed in a separate temporary environment; it is not
an application dependency. These checks cover the installed versions on Windows.
Python 3.11 and Linux/WSL execution have not been separately verified.

## References

- [Streamlit configuration](https://docs.streamlit.io/develop/api-reference/configuration/config.toml)
- [Streamlit application testing](https://docs.streamlit.io/develop/api-reference/app-testing)
