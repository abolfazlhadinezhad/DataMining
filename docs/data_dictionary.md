# Research data dictionary

The adult analytical CSV contains **38 columns: 27 selected original variables,
7 numerical features, and 4 questionnaire indicators**. The full merged CSV
retains all 64 original columns, including fields outside the selected analysis
scope. All requested variables were verified against the official codebooks
linked below on November 29, 2026. Original names/codes remain unchanged.

## Participant identifier

| Variable | Meaning | Unit / representation |
| --- | --- | --- |
| SEQN | Participant key shared by the four components | Unique positive integer identifier; Pandas loads it as float64; not a measurement |

## BPXO_L: measured blood pressure and pulse

Official [BPXO_L codebook](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BPXO_L.htm).
The suffix identifies the first, second, or third observation at the examination.

| Variables | Meaning | Unit |
| --- | --- | --- |
| BPXOSY1, BPXOSY2, BPXOSY3 | Systolic pressure, observations 1, 2, 3 | mmHg |
| BPXODI1, BPXODI2, BPXODI3 | Diastolic pressure, observations 1, 2, 3 | mmHg |
| BPXOPLS1, BPXOPLS2, BPXOPLS3 | Pulse, observations 1, 2, 3 | beats/minute |

These numeric fields use SAS missing values, not questionnaire codes 7/9 or
77/99. A pulse or pressure of 77 or 99 is a reading, not a missing sentinel.

## DEMO_L: demographics and complex survey design

Official [DEMO_L codebook](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/DEMO_L.htm).

| Variable | Meaning | Unit / original coding |
| --- | --- | --- |
| RIDAGEYR | Age at screening | Years; 80 means 80 or older |
| RIAGENDR | Gender as released by CDC | 1=male, 2=female |
| RIDRETH3 | Reported race/Hispanic-origin grouping | 1=Mexican American; 2=other Hispanic; 3=non-Hispanic White; 4=non-Hispanic Black; 6=non-Hispanic Asian; 7=other/multiple races; code 5 is not used |
| INDFMPIR | Family income relative to poverty threshold | Dimensionless ratio; 5 means >=5 |
| WTMEC2YR | Examination sampling weight | Population expansion weight; 0 denotes not examined in the original DEMO file |
| SDMVSTRA | Masked sampling stratum | Design identifier |
| SDMVPSU | Masked primary sampling unit | Design identifier within stratum |

SAS missing values remain missing. **The code 7 in RIDRETH3 is a valid category,
not a refusal**; the BPQ recode rules do not apply to demographics. Age and income
top-codes are not exact values above those limits.

## BMX_L: body measurements

Official [BMX_L codebook](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BMX_L.htm).

| Variable | Meaning | Unit |
| --- | --- | --- |
| BMXBMI | Body mass index released by CDC | kg/m² |
| BMXWT | Body weight | kg |
| BMXHT | Standing height | cm |
| BMXWAIST | Waist circumference | cm |
| BMXARMC | Mid-upper arm circumference | cm |

These are continuous measurements with SAS missing values. They are not
recalculated, imputed, or assigned new weight-status categories. Associated CDC
comment variables are retained only in the full merge.

## BPQ_L: original questionnaire responses

Official [BPQ_L codebook](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BPQ_L.htm).

| Variable | Meaning | Unit |
| --- | --- | --- |
| BPQ020 | Reported having been told by a health professional about high blood pressure | Categorical response |
| BPQ030 | Reported being told on at least two different visits | Categorical response |
| BPQ150 | Reported current prescribed medication use for high blood pressure | Categorical response |
| BPQ080 | Reported having been told about high cholesterol | Categorical response |
| BPQ101D | Reported current prescribed medication use to lower cholesterol | Categorical response |

For all five fields, retain **1=Yes, 2=No, 7=refused, 9=don't know, NaN=missing**
in the original columns. Refused and unknown are not No. Missing follow-up
answers include questionnaire skips, particularly BPQ030 and BPQ150. BPQ101D is
preserved but no additional cholesterol medication indicator is created in this
phase. There is no attempt to infer answers from BP readings or other answers.

## Derived numerical features

A valid reading is numeric, finite, nonmissing, and strictly positive. This is
a minimal numerical validity rule, not a clinical normal range. Nonpositive
or nonfinite inputs are ignored **only for derivation**, flagged in the quality
report, and left intact in original columns. No statistical upper/lower outlier
cutoffs are applied. All readings in the acquired CDC files satisfy the
finite/positive rule when nonmissing. CDC's systolic >300 and systolic <= diastolic
consistency checks are reported separately as flags, without automatic deletion.

| Feature | Calculation | Unit |
| --- | --- | --- |
| avg_systolic | Arithmetic mean of valid BPXOSY1–3 when at least 2 exist; otherwise NaN | mmHg |
| avg_diastolic | Arithmetic mean of valid BPXODI1–3 when at least 2 exist; otherwise NaN | mmHg |
| avg_pulse | Arithmetic mean of valid BPXOPLS1–3 when at least 2 exist; otherwise NaN | beats/minute |
| pulse_pressure | avg_systolic − avg_diastolic | mmHg |
| mean_arterial_pressure | (avg_systolic + 2 × avg_diastolic) / 3 | mmHg; algebraic approximation |
| bp_readings_count | Number of occasions with both a valid systolic and diastolic reading at the same suffix | Integer 0–3 |
| pulse_readings_count | Number of valid BPXOPLS1–3 observations | Integer 0–3 |

Each average has its own two-reading requirement. BP pair count describes
complete pairs; it does not gate the separately computed systolic/diastolic
means. For example, systolic values at occasions 1/2 and diastolic values at 2/3
permit both means but only one complete pair. The quality report also tabulates
independent systolic and diastolic valid-reading counts. Both derived pressures
remain NaN if either required average is missing. Averages are not rounded in
the CSV. MAP is not a directly measured arterial pressure, and none of these
features creates a diagnosis.

## Derived questionnaire research indicators

| Indicator | Original variable | Interpretation of 1 |
| --- | --- | --- |
| hypertension_self_reported | BPQ020 | Participant reports previously being told about high blood pressure |
| hypertension_told_twice | BPQ030 | Participant reports being told on >=2 different visits |
| taking_bp_medication | BPQ150 | Participant reports current prescribed blood pressure medication |
| high_cholesterol_self_reported | BPQ080 | Participant reports being told about high cholesterol |

Derived indicators retain **1.0=Yes, 2.0=No, NaN=refused/unknown/missing**. Only an
explicit original code 2 represents No. Codes 7, 9, skipped answers, absent matches,
and SAS missing responses become NaN. Original codes are retained so these
missingness reasons can still be investigated. Unexpected nonmissing codes stop
the build rather than being silently interpreted.

These indicators are potential future classification targets for *self-reported
history or treatment*. In particular, `hypertension_self_reported` is not a
diagnosis inferred from measured pressure. Later modeling must assess target
leakage: the original source question, its recoding, and related follow-up or
medication responses must not automatically be treated as independent predictors.
No model, clinical outcome definition, or risk category is implemented here.

## Missing values, cohorts, and interpretation

The adult extract retains everyone in the BPXO-based merge whose screening age
is >=20, even if all readings or questionnaire responses are missing. Younger
participants remain in the full merge for a separately designed pediatric study;
the cutoff avoids mixing developmental interpretation into this primary cohort.
Missing age does not satisfy the adult filter. No values are imputed.

SAS blank character values are normalized to missing when loading full sources;
other source values are retained. CSV empty fields represent missing values.
The full output's additional columns retain CDC's original meanings and special
codes. **No global 7/9-to-NaN recode is applied to those columns.** Their inventories
are in the source manifest and quality report; consult each linked codebook
before selecting them for a future analysis.

Weights and design variables are retained without normalization. Sample means,
counts, missing percentages, and quantiles in the quality report describe this
extract only. Nationally representative estimates require appropriate weighted,
design-aware analyses; these are outside Phase 2. See
[dataset provenance](dataset_provenance.md) for reproducibility and limitations.
