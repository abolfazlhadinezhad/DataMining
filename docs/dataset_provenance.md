# Dataset provenance and preparation protocol

## Origin and research scope

This project uses the CDC National Center for Health Statistics (NCHS) National
Health and Nutrition Examination Survey (NHANES), **August 2021–August 2023**
public-use release. Data collection dates are distinct from the September 2024
publication date. Only official CDC HTTPS downloads are accepted by the
automated acquisition process. There are no Kaggle copies, synthetic research
records, uploaded files, diagnoses, or classification/risk categories.

**Research use only. The prepared data must not be used for individual clinical
decisions. All descriptive summaries are unweighted sample statistics, not
nationally representative estimates.**

## Official files and codebooks

The four official codebooks were read and the requested variables checked
against them on November 29, 2026. Exact downloaded bytes, UTC retrieval times,
HTTP metadata, variable inventories, record counts, and SHA-256 hashes are
recorded in [`source_manifest.json`](../data/metadata/source_manifest.json).

| Component | Official codebook | Official transport file | Eligibility relevant to this project |
| --- | --- | --- | --- |
| BPXO_L | [Oscillometric measurements](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BPXO_L.htm) | [BPXO_L.xpt](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BPXO_L.xpt) | Examination participants aged 8+; measurement exclusions apply |
| DEMO_L | [Demographics and weights](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/DEMO_L.htm) | [DEMO_L.xpt](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/DEMO_L.xpt) | All participants; individual fields have their own eligibility |
| BMX_L | [Body measures](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BMX_L.htm) | [BMX_L.xpt](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BMX_L.xpt) | Examined participants; measures have different age eligibility |
| BPQ_L | [Blood pressure/cholesterol questionnaire](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BPQ_L.htm) | [BPQ_L.xpt](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BPQ_L.xpt) | Questionnaire participants aged 16+; follow-up skip patterns apply |

BPXO measures were collected at mobile examination centers, using an Omron
HEM-907XL after a seated rest. The repeated observations describe one examination,
not repeated clinical visits. The BPQ variables concern reported history and
medication use. In this cycle, BPQ150 replaces the earlier BPQ050A and BPQ101D
replaces BPQ100D; older-cycle encodings must not be assumed interchangeable.

## Reproduce acquisition

From the project root, after installing `requirements.txt` in your virtual
environment, run these commands in PowerShell or Linux/WSL:

```bash
python scripts/download_nhanes.py
python scripts/build_nhanes_dataset.py
python -m unittest discover -s tests -v
```

On PowerShell without activation, replace `python` with
`.\.venv\Scripts\python.exe`. On Linux without activation, use
`.venv/bin/python`. Pandas has a built-in SAS XPORT reader; no extra XPT library
or test framework dependency is necessary.

Downloads are staged in `data/raw/` on the same filesystem. Before publishing,
the downloader checks HTTP 200, the official CDC destination, Content-Length
when supplied, 80-byte record alignment, the XPT header, successful parsing of
the full file, required numeric variables, nonempty content, and valid unique
SEQN values. CDC may serve XPT files as `text/plain`; content is checked instead
of rejecting that MIME type. SHA-256 identifies the acquired bytes; CDC does not
provide a publisher-signed checksum in these codebooks.

Valid registered downloads are checked and reused without a network request or
changing their timestamps. Corrupt, modified, or unregistered local files cause
an explicit error rather than being silently replaced. To deliberately fetch
and replace all four files:

```bash
python scripts/download_nhanes.py --force --timeout 60
```

The default timeout is 60 seconds per blocking HTTP operation; no retries are
hidden. Failures are reported with source name, URL, and the underlying network,
HTTP, or integrity error; the command exits nonzero if any component fails.
Successful earlier components remain available for a later retry. A failed
forced download leaves the previous source and manifest entry intact. Replacing
any source requires rebuilding the extracts and quality report.

The manifest is updated atomically after each successful source. Source
publication uses a same-volume hard link (standard Windows NTFS and Linux
filesystems) to refuse an unexpected existing file; forced replacement is
explicit. Do not run download/build commands concurrently. A crash between
publishing a file and updating the manifest can require explicit registration
or a new forced download. A fresh successful download updates its manifest entry;
Git history retains earlier committed manifest versions.

## Manual acquisition if CDC access fails

No synthetic fallback exists. Record the actual command's error and use this
procedure if the host cannot reach CDC:

1. Open each official codebook linked above and download its corresponding
   `.xpt` file from the official CDC URL, using a network with CDC access.
2. Save the original bytes under `data/raw/` with exactly these names:
   `BPXO_L.xpt`, `DEMO_L.xpt`, `BMX_L.xpt`, and `BPQ_L.xpt`. Do not save an HTML
   error/login page or rename a CSV to XPT. Transfer files unchanged if needed.
3. Run `python scripts/download_nhanes.py --register-existing`. Existing valid
   unregistered files are checked and recorded as manual acquisition. Their
   registration time is recorded; download time is `null` because the script
   cannot verify when a browser downloaded them. Missing files are still fetched
   from CDC. Already registered files must match their recorded checksums.
4. Run the build and tests above. If an existing manifest checksum disagrees,
   restore the exact recorded source or use `--force` from a network with CDC
   access; do not edit hashes to bypass validation.

Actual acquisition in this phase succeeded for all four CDC files; no manual
substitution was used.

## Integration and output definitions

`SEQN` is checked for existence, numeric type, positive finite integer values,
and uniqueness in every source. Duplicate IDs stop processing, including when
only one side would otherwise create a one-to-many join. The pipeline refuses
unexpected overlapping variable names other than SEQN, avoiding silent suffixes.

BPXO_L is the primary table. DEMO_L, BMX_L, and BPQ_L are joined in that order
using left joins with Pandas `validate='one_to_one'`. The number and order of
BPXO participants remain intact. At each step, the quality report records both
input sizes, output size, matched/left-unmatched participants, and right-side
participants outside BPXO. Unmatched source fields remain missing. No right-only
participants are added to the blood pressure research cohort.

| Output | Definition |
| --- | --- |
| `data/raw/*.xpt` | Unchanged original CDC transport files; excluded from Git |
| `data/processed/nhanes_merged.csv` | All BPXO rows and all 64 original variables across the four components, including pediatric records and source comment fields; no derived variables; excluded from Git |
| `data/processed/nhanes_adults.csv` | Screening age >=20; the 27 requested original variables and 11 derived/research variables (38 columns); excluded from Git |
| `docs/data_quality_report.md` | Generated aggregate audit, profiles of every source/full/adult variable, missingness, measurement counts, and output hashes |

SAS numeric missing values become NaN in Pandas. SAS blank character missing
values are also normalized to missing. Nonblank source values and every original
numeric reading are retained. CSV exports use empty fields for missing values
and no Pandas index. Numeric SEQN values may be serialized with `.0`; they still
represent unique integer participant identifiers, not a continuous predictor.

For derived-feature formulas, questionnaire encoding, measurement validity, and
units, see the [data dictionary](data_dictionary.md). Adults with insufficient
readings remain present with missing averages. No imputation or statistical
outlier deletion is performed. The original XPT files remain authoritative.

The adult cutoff is the specified study definition. Younger participants are
retained in the full merge but excluded from this primary extract to avoid
mixing adult research with pediatric developmental interpretation. It does not
assert that everyone under 20 is legally a child. Age is measured at screening,
not necessarily on the exact examination day.

## Survey design and limitations

NHANES uses a complex probability sample. For the combined examination and
questionnaire data, preserve **WTMEC2YR** (examination sample weight),
**SDMVSTRA** (masked stratum), and **SDMVPSU** (masked PSU). Population estimates,
uncertainty, and subgroup/domain analyses require appropriate design-aware
methods, as specified in the [CDC component analytic notes](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BPQ_L.htm#Analytic_Notes).
This phase performs no population estimation. Simply using an arithmetic mean,
ignoring strata/clusters, or treating these rows as a simple random sample does
not implement that design. BPXO participation and measurement nonresponse may
also affect inference.

This is cross-sectional public-use data: it does not establish causality or
provide longitudinal visits. Follow-up questionnaire missingness is often
structural and must not be recoded as absence of disease or medication use.
Age is top-coded at 80, and income-to-poverty ratio at 5. Pregnant participants
are retained; pregnancy is not in the selected adult variables, though its
restricted public-use field is preserved in the complete merge. Source body
measurement comment fields should be considered before later substantive
analysis. Any source-only variable not selected here requires its own codebook
review before future use.

Reproduction was executed with Python 3.13.13, Pandas 3.1.1, and NumPy 2.5.5 on
Windows. Dependency ranges remain in `requirements.txt`; future package or CDC
revisions can change serialization or source bytes. The manifest and generated
output hashes distinguish this run. Python 3.11 and Linux/WSL were not separately
executed. Unit tests are offline; one integration test is explicitly skipped
until all four real files have been downloaded on a new checkout.
