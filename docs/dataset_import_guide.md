# Dataset import and preview (Phase 3)

Phase 4 adds an optional explicit save action after mapping confirmation. Unsaved
imports retain the session behavior described here; saved originals and canonical
data persist in the [Dataset Library](dataset_library_guide.md). The importer now
retains original upload bytes with the parsed table for that explicit save.

Open **ورود و دریافت داده‌ها** from the Streamlit sidebar. This page imports a
single active dataset, shows its original structure, suggests a column mapping,
and creates a separate canonical preview after explicit confirmation. It does
not diagnose participants, impute values, scale features, run statistical
analyses, or train models.

## Prepared NHANES data

Click **بارگذاری دادهٔ NHANES** to read `data/processed/nhanes_adults.csv`.
The page uses `load_prepared_adults` in the existing NHANES loader module and
checks required Phase 2 variables, derived columns, adult ages, and unique SEQN.
It reads the local file only when requested; it never downloads or rebuilds it
automatically. The source is the CDC NHANES August 2021–August 2023 release.
See [provenance](dataset_provenance.md) and the [data dictionary](data_dictionary.md).

The prepared file is intentionally excluded from Git. If it is missing, the
page displays these commands to run from the project root with the virtual
environment active:

```bash
python scripts/download_nhanes.py
python scripts/build_nhanes_dataset.py
```

There is no substitute dataset. NHANES quality counts are unweighted sample
descriptions. Population-level estimates require WTMEC2YR, SDMVSTRA, SDMVPSU,
and appropriate survey design methods. These fields remain in the original
table even though they are outside the 12-field canonical preview.

## Supported uploads and limits

- CSV, with a header in the first line. Select UTF-8 (default, optional BOM),
  UTF-16, or Windows-1256 explicitly. There is no silent encoding fallback.
- Choose comma, semicolon, or tab delimiters explicitly. Quoted delimiters and
  multiline fields are supported. Nonblank data rows must have the same number
  of cells as the header; malformed rows are rejected, not skipped.
- XLSX workbooks, read in memory with openpyxl. Select the worksheet, then click
  **خواندن فایل انتخاب‌شده**. The first worksheet row must contain the headers.
- Maximum upload: 20 MiB; maximum table: 100,000 rows, 200 columns, and
  2,000,000 cells. XLSX archives are also limited to 100 MiB declared expanded
  content and 2,000 ZIP members. These bounds limit memory use; this is intended
  for small research tables rather than large workbooks.
- XLS, XLSM, password-protected workbooks, pickle, executable formats, and
  arbitrary Python objects are unsupported. Formula cells are preserved as
  literal formulas and never executed; export calculated values before importing
  a measurement column containing formulas. Macros are not supported.
- Empty files, header-only tables, all-missing tables, blank headers, and
  duplicate headers are rejected. Header uniqueness ignores case and outer
  whitespace, so `SBP` and ` sbp ` must be renamed before importing.

Headers and original cell values remain accessible in the original preview.
CSV numeric inference is limited to columns whose nonmissing cells all parse as
numbers, except integer strings with leading zeros or 16+ digits: identifiers
such as `001` and long numeric IDs remain text. Empty CSV cells are missing,
while literal `NA`, `null`, and `N/A`
remain text to avoid silently changing source categories. Truly empty CSV lines
are ignored; rows containing missing cells remain rows. XLSX blank cells become
missing. Dates/text/formulas retain their parsed types or values.

## Canonical schema and expected units

| Canonical field | Required | Meaning / expected units |
| --- | --- | --- |
| participant_id | No | Participant identifier; strings are allowed |
| age | No | Age in years |
| gender | No | Original gender/sex category or code |
| systolic_bp | Yes | Systolic blood pressure, mmHg |
| diastolic_bp | Yes | Diastolic blood pressure, mmHg |
| pulse | No | Pulse, beats/minute |
| bmi | No | Body mass index, kg/m² |
| weight | No | Body weight, kg |
| height | No | Standing height, cm |
| waist_circumference | No | Waist circumference, cm |
| hypertension_self_reported | No | Reported hypertension history; not measured-pressure diagnosis |
| taking_bp_medication | No | Reported blood pressure medication status |

The page offers a CSV template containing exactly the canonical headers, with
no fabricated participants. Its UTF-8 BOM helps spreadsheet applications display
text correctly. Example header (one line, no data rows):

```csv
participant_id,age,gender,systolic_bp,diastolic_bp,pulse,bmi,weight,height,waist_circumference,hypertension_self_reported,taking_bp_medication
```

## Automatic and manual mapping

Suggestions match an explicit alias list after Unicode normalization,
case-folding, and removing common separators such as spaces, underscores, and
hyphens. There is no fuzzy matching. A name match is a suggestion, not evidence
that a column has the right meaning or units. The source and canonical names
are displayed together, and every suggestion can be changed using a select box.

| Field | Recognized aliases |
| --- | --- |
| systolic_bp | systolic_bp, systolic, sbp, avg_systolic, BPXSY, BPXOSY1/2/3 |
| diastolic_bp | diastolic_bp, diastolic, dbp, avg_diastolic, BPXDI, BPXODI1/2/3 |
| age | age, age_years, RIDAGEYR |
| gender | gender, sex, RIAGENDR |
| pulse | pulse, heart_rate, bpm, avg_pulse, BPXOPLS1/2/3 |
| bmi | bmi, BMXBMI |
| weight | weight, weight_kg, BMXWT |
| height | height, height_cm, BMXHT |
| waist_circumference | waist_circumference, waist, waist_cm, BMXWAIST |
| participant_id | participant_id, id, subject_id, patient_id, SEQN |
| hypertension_self_reported | hypertension_self_reported, BPQ020 |
| taking_bp_medication | taking_bp_medication, BPQ150 |

When several direct aliases compete (for example `sbp` and `systolic`), the
field stays unselected and requires manual review. An already prepared average
takes precedence over its raw NHANES reading group. A prepared questionnaire
indicator takes precedence over its original BPQ question. Multiple competing
average/measurement aliases remain ambiguous. Normalized collisions between
reading names do not arbitrarily choose a source column.

If two or three uniquely named NHANES readings exist and no direct average is
available, the suggestion is an explicit derived-reading group. It calls the
**shared Phase 2 `average_readings` function**: only finite positive readings
contribute, and at least two valid readings per row are necessary. A missing
average stays missing; a supplied but missing average is not silently filled
from other columns. A single reading column may be mapped directly as a
measurement; it is never presented as a multi-reading average. All raw reading
columns remain in the original table.

Select the intended source for each required field and any optional fields.
Choose **انتخاب نشده** to omit an optional field. A source column cannot serve
two canonical fields, including overlap with a derived reading group. Click
**تأیید نگاشت و ساخت پیش‌نمایش استاندارد** only after reviewing meaning and units.
Changing a mapping invalidates the prior canonical preview and requires a new
confirmation.

## Validation and preview behavior

The original preview displays the first 20 rows and an interactive profile of
every column: names, dtypes, missing counts/percentages, numeric versus
non-numeric/category column counts, and duplicate complete-row counts.
Duplicate-row counts are occurrences after the first; duplicate-ID warnings
count all nonmissing rows belonging to repeated IDs. No rows are deleted.

Validation blocks confirmation for empty datasets, absent required mappings,
unknown/missing source columns, overlapping mappings, malformed reading groups,
or required pressure fields with no finite positive numeric value. Boolean
measurement columns and date/time values used as pressures are invalid.
Required fields are validated independently;
if there is no row with both positive pressures, an additional warning explains
that analytical usefulness needs review. Minimum schema validity does not mean
that every row is complete or suitable for a particular future analysis.

Numeric conversion happens only in the separate canonical view. Numeric strings
become numbers; invalid text/nonfinite values are counted, explicitly reported,
and represented as missing there. Their original values remain unchanged in the
original table. Missing values, duplicate IDs/rows, nonpositive measurements,
negative ages, systolic values above the CDC recording limit of 300, and
systolic <= diastolic pairs produce warnings rather than automatic deletions.
These are numerical consistency checks, not medical diagnostic categories or
comprehensive clinical plausibility screening. Units are reviewed by the user;
no automatic unit conversion is performed.

Custom questionnaire codes and text are preserved, including missing values;
the page cannot infer their encoding from arbitrary datasets. When the explicitly
recognized raw NHANES BPQ020 or BPQ150 field is mapped, the existing Phase 2
recoder keeps 1=Yes and 2=No and converts 7/9/blank to NaN. Unexpected NHANES codes
block confirmation. No missing response becomes No, and no pressure-based
diagnosis is created.

After confirmation, the canonical table contains only available mapped fields,
in schema order, with all original row indices and missing values retained.
The original table remains accessible independently. Survey design fields and
other source-only columns are not discarded from the original dataset.

## Session persistence and privacy

Only one active dataset is retained in `st.session_state`, with its original
table, mappings, confirmed canonical copy, name, and source. It persists across
reruns and sidebar page navigation. Uploaded bytes are held by Streamlit in
memory until an explicit Phase 4 save; merely previewing does not write them to
disk. There is no shared `st.cache_data`. Switching XLSX worksheets requires pressing the read
button again, and worksheet choice is remembered during the session.

Parsing happens on explicit read actions. The filename/content hash, worksheet,
encoding, and delimiter identify an import; repeated reads of the same active
configuration reuse the parsed frame. Failed imports leave the previous active
dataset intact. Clicking **پاک‌کردن دادهٔ نشست** clears application dataset state,
mapping widgets, workbook metadata, and the uploader selection. Closing/reloading
the browser connection, server restart, or session expiration can lose the data;
session memory is not durable storage. Streamlit may retain disconnected-session
memory temporarily under its own lifecycle. The application does not overwrite
the local NHANES CSV. Permanent storage is performed only through the separate
explicit library-save action, with its visible privacy notice.

The parsed dataset and mapping survive sidebar navigation; Streamlit may reset
the native file-picker widget when it leaves the active page. Re-select the
workbook to switch worksheets in that case; the last worksheet choice is still
remembered for the same file content during the session.

Built-in table controls can export the displayed preview to the user's browser;
that export action alone does not create a server-side copy. Uploaded datasets
can be saved separately through the explicit Phase 4 library action. No screenshots
of participant records or uploaded datasets are committed. The documented Phase 3
screenshots show the empty import page and column-mapping controls.

## Verification

Run `python -m unittest discover -s tests -v` from the project root. Tests use
temporary files and synthetic software fixtures only, plus explicit local-file
integration checks for the real NHANES sources/extract. Streamlit AppTest checks
the preserved home page, import page, absent-file instructions, NHANES load reuse,
mapping conflicts, confirmation invalidation, page-navigation persistence, and
clear behavior. Browser verification and final test totals are recorded in README.
