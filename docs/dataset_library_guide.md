# Dataset Library (Phase 4)

The Persian **کتابخانه دیتاست‌ها** page manages local research datasets. It
preserves the Phase 1 home page, Phase 2 NHANES pipeline, and Phase 3 import and
mapping workflow. No cleaning, imputation, scaling, statistical dashboards,
models, authentication, or multi-user permissions are introduced.

## Privacy and intended environment

Saved uploads reside on the **machine hosting Streamlit**, not necessarily the
machine running the browser. This version has no authentication, per-user access
control, or encryption at rest. Anyone with sufficient access to the application
or its storage may access the data and metadata. Names and descriptions can also
contain sensitive information. Do not use identifiable patient records in a
public deployment without additional security controls. This application does
not send medical data to external APIs and does not claim HIPAA compliance or
production medical-data security. Use a controlled local academic environment.

## Storage layout

```text
data/
|-- raw/                         # Existing Phase 2 sources, unchanged
|-- processed/
|   `-- nhanes_adults.csv         # Referenced by the built-in entry
|-- metadata/                    # Existing Phase 2 source manifest
|-- app.db                       # Local SQLite metadata and active ID
`-- storage/
    `-- datasets/
        `-- <UUID>/
            |-- original/        # Uploaded entries only
            |   |-- source.csv   # Or source.xlsx: original bytes when available
            |   `-- table.csv    # Parsed original table snapshot
            |-- canonical.csv
            `-- metadata.json
```

No uploaded datasets, database files, SQLite journals, or managed data directories
are tracked by Git. No original filename is used as a filesystem path: UUIDs
identify directories and fixed internal filenames identify files. Built-in
entries have only canonical data and metadata in their UUID directory; their
original file is referenced from the known prepared NHANES path.

By default, the storage root is the project's `data/`. To relocate the catalog
and managed files, set `BP_DATA_HOME` before starting Streamlit:

```powershell
$env:BP_DATA_HOME = 'E:\ResearchStorage\BloodPressure'
streamlit run app.py
```

```bash
BP_DATA_HOME=/path/to/local/research-storage streamlit run app.py
```

This changes the location of `app.db` and `storage/datasets/`; it does not relocate
or download the Phase 2 NHANES files. Treat this environment setting as trusted
administrator configuration. The default already excludes the storage from Git;
if choosing another location, keep that location outside version control too.

## SQLite schema

`DatasetRepository` initializes the following schema idempotently using standard
`sqlite3`. Connections are short-lived and closed after each operation. Writes
use explicit `BEGIN IMMEDIATE` transactions and parameterized values.

| Column | Type | Meaning |
| --- | --- | --- |
| id | TEXT primary key | Canonical UUID; checked again in the storage service |
| name | TEXT NOT NULL | User name, trimmed, 1–200 characters; duplicates allowed |
| description | TEXT NOT NULL | Optional description, at most 5,000 characters |
| source_type | TEXT | `uploaded` or `builtin_nhanes` |
| original_filename | TEXT | Download filename; never a storage path |
| original_format | TEXT | `csv` or `xlsx`; fallback snapshots use CSV |
| created_at, updated_at | TEXT | UTC ISO timestamps |
| row_count, column_count | INTEGER | Actual original-table dimensions; positive |
| file_size_bytes | INTEGER | Original/reference file size, positive |
| sha256 | TEXT | SHA-256 of original/reference bytes |
| canonical_columns_json | TEXT | Ordered canonical column names |
| column_mapping_json | TEXT | Confirmed Phase 3 mapping; arrays represent reading groups |
| metadata_json | TEXT | Source, import options, dtypes, original columns, per-file hashes, missing token, acquisition method |
| storage_path | TEXT UNIQUE | UUID-relative managed folder |
| is_builtin | INTEGER | 0 or 1; constrained to agree with source_type |
| schema_version | INTEGER | Currently 1 |
| status | TEXT | `ready` or `deleting` for interrupted deletion recovery |

Indexes cover creation time, SHA-256, and case-insensitive names. A partial unique
index allows only one NHANES built-in entry. SQLite triggers prevent ordinary
updates and deletion of built-in records, in addition to service/UI protection.
`app_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)` stores the last active
dataset UUID. Schema version 1 does not implement migrations for unknown future
schemas; restore compatible backups with the same application version.

## Saving an imported dataset

1. On **ورود و دریافت داده‌ها**, import CSV/XLSX and review the columns and units.
2. Confirm a valid mapping to produce the canonical preview. Only then does
   **ذخیره در کتابخانه دیتاست‌ها** appear.
3. Enter a dataset name and optional description, read the local-storage notice,
   and click the save button. A preview alone never saves an uploaded dataset.
4. If name or original content matches an existing entry, a warning is shown.
   Explicitly acknowledge a separate duplicate copy before resubmitting. Existing
   UUIDs and files are never overwritten merely because names match.

Saving revalidates the confirmed mapping and canonical values. Incomplete,
stale, or invalid mappings are rejected. A saved mapping receives its own UUID;
editing mappings afterward requires confirmation and saves a new entry. Saving
the same unchanged current import twice is prevented by the session UI marker.

Phase 3 now retains the uploaded original bytes in the current import object so
they survive reruns and page navigation. The full CSV/XLSX file is preserved,
including other workbook sheets. Import metadata records the chosen worksheet,
CSV encoding, and separator. The snapshot and canonical CSV describe the selected
table only. Neither the original bytes nor its imported DataFrame is modified.

If bytes are unavailable (for example, a programmatically supplied import), the
original table is exported as `imported_table.csv`. The UI and metadata explicitly
label `tabular_csv_fallback`; `input_filename` records the unavailable input name.
This cannot reconstruct original spreadsheet formatting, formulas, sheets, or
the original text encoding. Parsed object columns with mixed scalar types may
be textual on CSV reload. Keep the byte-exact original file for archival fidelity.

Internal CSV snapshots include a collision-checked missing-value token recorded
in metadata so literal `NA`, empty text, zero-padded IDs, and missing values are
not confused by a default CSV reader. Load internal CSVs through the service.
Ordinary canonical downloads use empty missing cells and UTF-8 with BOM.
Column dtypes and names are stored separately; serialization uses Pandas CSV,
never pickle or arbitrary Python-object deserialization.

## Built-in NHANES entry

When the library is opened, a valid local `data/processed/nhanes_adults.csv` is
registered once as **NHANES 2021–2023 Adult Blood Pressure Dataset**. Counts and
columns come from that file; the Phase 3 detector/validator supplies its canonical
view. The catalog references the existing processed source and never overwrites
or duplicates it. This known local built-in registration is separate from the
explicit action required to save uploaded datasets.

If the prepared CSV is missing, the library shows Phase 2 acquisition/build
commands and does not invent data or download anything. A registered source that
later changes or disappears fails integrity verification; it is not silently
re-registered. Keep the source matching its recorded checksum or restore the
matching backup. A deliberate new NHANES version requires a deliberate catalog
migration in a later change, not editing checksums to bypass validation.

The built-in entry has no rename, edit, or delete controls. Its service and SQL
guards reject those operations. The original includes survey weights/design
variables outside the canonical schema. Unweighted previews are descriptions of
the sample, not population-level estimates.

## Listing, details, activation, and export

The library overview counts ready registered entries, uploaded/built-in entries,
and the sum of their original row counts. This sum does **not** deduplicate people
across datasets or duplicate copies. Interrupted deletions remain visible in the
listing but are excluded from ready totals. Search is a literal substring search;
filter by source and sort by creation time, participant/row count, or name.

The listing reads metadata only. Its quick status checks existence and manifest
agreement without hashing every dataset's data. Selecting an entry verifies all
its hashes and displays metadata, original variable names, and canonical mappings.
The preview action loads only that entry and shows its first 20 canonical rows
and missing-value profile. The active dataset, if any, is also loaded individually;
the app never loads every dataset merely to list the catalog.

**انتخاب به‌عنوان دیتاست فعال** loads the canonical table into session state and
saves its UUID in SQLite. Future modules can use
`ActiveDatasetService(catalog).load_active(st.session_state)`; the frame is
available as `active_dataset`, with `active_dataset_id` separately. Reruns reuse
the active frame after integrity checks. A fresh session restores the saved ID
when possible. A deleted, missing, or corrupt selection is cleared gracefully.

The last-active SQLite setting is **shared by this local installation**, not a
per-user preference. Existing sessions retain their selected IDs; new sessions
restore the last globally selected ID. This matches the current unauthenticated
local model and must not be mistaken for user isolation.

Open **ویرایش نام و توضیحات** to rename/update an uploaded entry; UUID, file hashes,
and research rows remain unchanged. Open **دریافت فایل‌ها**, prepare the downloads,
and choose the original file or canonical CSV. A built-in original download is
the existing processed source; its canonical download is the selected schema.
Preparation and export verify integrity before exposing bytes to the browser.

## Safe deletion and integrity

Deletion is available only for uploads and requires an explicit confirmation
checkbox plus the delete action. The service also requires `confirmed=True`.
It checks a canonical UUID, UUID-relative catalog path, resolved storage boundary,
and links/junctions before recursive removal. It never follows a catalog path to
delete arbitrary directories or the NHANES source.

The catalog first commits a `deleting` marker and clears a matching saved active
ID. Only after managed files have been removed does it delete the metadata row.
If files are locked or removal stops partway, the record stays visible and cannot
be activated or exported. Close files/fix permissions and repeat the same confirmed
delete to finish it. Missing already-deleted files do not prevent finalization.

New saves write and fsync files in a separate UUID staging directory, then insert
metadata and rename the directory within a SQLite transaction. Normal write or
transaction failures roll back registration and clean owned staging files.
File publication and SQLite cannot form one hardware-atomic transaction: a hard
crash can leave an unregistered UUID directory or a manifest/DB mismatch during
an edit. **بررسی یکپارچگی ذخیره‌سازی** detects missing/modified files, incomplete
deletions, manifest disagreement, and unregistered directories without deleting
unknown content. Restore a matching backup rather than guessing which copy is
authoritative. SHA-256 checks detect accidental changes, not malicious tampering
by someone able to replace both data and metadata.

Use a local filesystem with same-volume atomic rename support. Do not manually
edit managed files or run simultaneous administrative backup/restore/migration
operations. Path checks cannot defend against a privileged local adversary who
changes the filesystem between checks and writes; filesystem access controls
remain essential.

## Backup and restore

1. Stop Streamlit and all other processes that write the catalog.
2. Copy **both** `app.db` and the complete `storage/datasets/` directory to a
   protected backup location. Keep them from the same stopped state. Include any
   SQLite sidecar files if present; do not copy only the DB while writes continue.
3. Also preserve the matching `data/processed/nhanes_adults.csv` for the built-in
   reference, plus the Phase 2 manifest/provenance if reproducibility is needed.
   A backup of only the library does not contain that reference file.
4. Record the application Git commit and protect backups with OS permissions
   and any institutionally required encryption outside this application.
5. To restore, stop Streamlit, preserve a copy of the current storage, then
   restore the DB and managed folder together at the configured root. Restore
   the matching NHANES reference if registered. Start the same application
   version and run the library integrity check before research use.

SQLite's standard `Connection.backup()` can create a consistent DB copy, but
does not snapshot the associated filesystem. A stopped application is the
simplest way to keep both parts consistent for this local project.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| Library appears empty after restart | Check the working checkout and BP_DATA_HOME; the previous root may differ |
| Save not offered | Confirm a valid Phase 3 mapping first |
| Duplicate warning | Review the existing entries; acknowledge only when a distinct copy is intended |
| Dataset unavailable | Run integrity checks; restore missing files and matching metadata from backup |
| NHANES reference changed | Restore the registered processed file and matching catalog backup; do not silently replace hashes |
| Deletion incomplete | Close file handles, fix permissions, and retry confirmed deletion |
| Unregistered UUID folder | Stop writes, preserve it, inspect against backups; no automatic import or deletion is attempted |
| Database locked | Finish other writes and retry; the connection timeout is 10 seconds |
| Active dataset vanished | Invalid selection is cleared; choose another intact entry |

## Verification

All new storage tests use temporary directories and clearly synthetic software
fixtures. They cover separate connections, original-byte/CSV persistence, hashes,
SQLite rollback, atomic-write failures, missing paths, protected built-ins,
activation/restoration, and retryable deletion. Browser restart verification uses
an isolated BP_DATA_HOME so test uploads do not enter the real project library.
Executed totals and screenshots are recorded in README. No research data are
committed with screenshots.

References: [Python sqlite3 transactions and backup](https://docs.python.org/3/library/sqlite3.html),
[Streamlit session lifecycle](https://docs.streamlit.io/develop/api-reference/caching-and-state/st.session_state).
