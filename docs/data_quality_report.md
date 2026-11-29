# NHANES data quality report

Generated at 2026-11-29T15:46:20+00:00 from the four actual CDC August 2021–August 2023 XPT files.

**All summaries below are unweighted sample descriptions, not nationally representative estimates. Population analyses require examination weights and design-aware methods using WTMEC2YR, SDMVSTRA, and SDMVPSU. No diagnosis or risk classification is produced.**

## Source integrity and record counts

SEQN validation rejects missing, invalid, or duplicate identifiers before any joins. Duplicate rows below count all rows belonging to a duplicated ID. Original source columns and values are preserved in the full merge.

| Source | Records | Columns | Unique IDs | Duplicate rows | Duplicated IDs | Missing IDs |
| --- | --- | --- | --- | --- | --- | --- |
| BPXO_L | 7801 | 12 | 7801 | 0 | 0 | 0 |
| DEMO_L | 11933 | 27 | 11933 | 0 | 0 | 0 |
| BMX_L | 8860 | 22 | 8860 | 0 | 0 | 0 |
| BPQ_L | 8501 | 6 | 8501 | 0 | 0 | 0 |

## Merge audit

BPXO_L is the left/primary dataset. Every join uses `how='left', validate='one_to_one'`. Right-side participants outside BPXO are counted but not appended.

| Right source | Left before | Right records | After | Matched | Left unmatched | Right outside BPXO |
| --- | --- | --- | --- | --- | --- | --- |
| DEMO_L | 7801 | 11933 | 7801 | 7801 | 0 | 4132 |
| BMX_L | 7801 | 8860 | 7801 | 7801 | 0 | 1059 |
| BPQ_L | 7801 | 8501 | 7801 | 6615 | 1186 | 1886 |

## Cohort accounting

| Measure | Count |
| --- | --- |
| Complete BPXO-based merged participants | 7801 |
| Adults (RIDAGEYR >= 20) | 6064 |
| Excluded: known screening age <20 | 1737 |
| Excluded: missing screening age | 0 |
| Merged duplicate participant IDs | 0 |
| Adult duplicate participant IDs | 0 |

Adults with missing measurements or questionnaire answers remain in the analytical dataset. The age cutoff defines this project's adult cohort; it is not a diagnostic rule. Pediatric interpretation requires different age/development considerations and a separate study design.

## Valid measurement counts

Finite, positive readings are used independently for each mean; at least two are required. BP count means complete same-occasion systolic/diastolic pairs. No statistical outlier trimming is applied. See the data dictionary for edge cases.

### All BPXO participants

| Measurement | 0 valid | 1 valid | 2 valid | 3 valid |
| --- | --- | --- | --- | --- |
| Systolic | 283 | 12 | 28 | 7478 |
| Diastolic | 283 | 12 | 28 | 7478 |
| Complete BP pairs | 283 | 12 | 28 | 7478 |
| Pulse | 283 | 12 | 28 | 7478 |

### Adults

| Measurement | 0 valid | 1 valid | 2 valid | 3 valid |
| --- | --- | --- | --- | --- |
| Systolic | 201 | 6 | 15 | 5842 |
| Diastolic | 201 | 6 | 15 | 5842 |
| Complete BP pairs | 201 | 6 | 15 | 5842 |
| Pulse | 201 | 6 | 15 | 5842 |

### Measurement integrity flags (all BPXO participants)

| Check | Affected readings/pairs |
| --- | --- |
| Nonmissing non-finite readings (excluded only from derivation) | 0 |
| Nonpositive readings (excluded only from derivation) | 0 |
| Systolic >300 mmHg (flag only) | 0 |
| Systolic <= diastolic on same occasion (flag only) | 0 |

## Adult questionnaire encoding audit

Blank/skipped answers, refusals (7), and don't-know answers (9) are missing in derived indicators. Original codes remain available. Follow-up nonresponse is not inferred to mean No.

| Indicator | Source | Raw Yes (1) | Raw No (2) | Refused (7) | Unknown (9) | Raw missing | Derived missing |
| --- | --- | --- | --- | --- | --- | --- | --- |
| hypertension_self_reported | BPQ020 | 2313 | 3747 | 0 | 4 | 0 | 4 |
| hypertension_told_twice | BPQ030 | 1957 | 336 | 1 | 18 | 3752 | 3771 |
| taking_bp_medication | BPQ150 | 1923 | 387 | 0 | 3 | 3751 | 3754 |
| high_cholesterol_self_reported | BPQ080 | 2505 | 3524 | 0 | 35 | 0 | 35 |

## Variable profiles

Missingness includes structural skips, ineligibility, nonresponse, and absent source matches. Numeric summaries of category/identifier codes are mechanical checks only, not substantive averages. SD is the sample standard deviation; NaN is shown as —. CSV stores missing values as empty fields.

### Full merged source dataset

| Variable | dtype | Nonmissing | Missing | Missing % | Min | Max | Mean | SD | 25% | Median | 75% |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SEQN | float64 | 7801 | 0 | 0 | 130378 | 142310 | 136349.4871 | 3449.4908 | 133335 | 136382 | 139325 |
| BPAOARM | str | 7654 | 147 | 1.8844 | — | — | — | — | — | — | — |
| BPAOCSZ | float64 | 7611 | 190 | 2.4356 | 2 | 5 | 3.5232 | 0.6712 | 3 | 4 | 4 |
| BPXOSY1 | float64 | 7517 | 284 | 3.6406 | 61 | 232 | 119.2885 | 18.5611 | 106 | 117 | 130 |
| BPXODI1 | float64 | 7517 | 284 | 3.6406 | 33 | 142 | 72.748 | 11.8956 | 64 | 72 | 80 |
| BPXOSY2 | float64 | 7505 | 296 | 3.7944 | 59 | 233 | 119.0797 | 18.5713 | 106 | 116 | 129 |
| BPXODI2 | float64 | 7505 | 296 | 3.7944 | 32 | 139 | 72.0898 | 11.8484 | 64 | 71 | 79 |
| BPXOSY3 | float64 | 7480 | 321 | 4.1149 | 50 | 232 | 118.9176 | 18.4952 | 106 | 116 | 129 |
| BPXODI3 | float64 | 7480 | 321 | 4.1149 | 24 | 136 | 71.8059 | 11.7674 | 64 | 71 | 79 |
| BPXOPLS1 | float64 | 7517 | 284 | 3.6406 | 35 | 158 | 72.3382 | 12.7152 | 63 | 71 | 80 |
| BPXOPLS2 | float64 | 7505 | 296 | 3.7944 | 32 | 141 | 73.087 | 12.776 | 64 | 72 | 81 |
| BPXOPLS3 | float64 | 7480 | 321 | 4.1149 | 31 | 154 | 73.685 | 12.8939 | 65 | 73 | 82 |
| SDDSRVYR | float64 | 7801 | 0 | 0 | 12 | 12 | 12 | 0 | 12 | 12 | 12 |
| RIDSTATR | float64 | 7801 | 0 | 0 | 2 | 2 | 2 | 0 | 2 | 2 | 2 |
| RIAGENDR | float64 | 7801 | 0 | 0 | 1 | 2 | 1.5392 | 0.4985 | 1 | 2 | 2 |
| RIDAGEYR | float64 | 7801 | 0 | 0 | 8 | 80 | 44.8287 | 22.7227 | 23 | 47 | 65 |
| RIDAGEMN | float64 | 0 | 7801 | 100 | — | — | — | — | — | — | — |
| RIDRETH1 | float64 | 7801 | 0 | 0 | 1 | 5 | 3.0999 | 1.0425 | 3 | 3 | 4 |
| RIDRETH3 | float64 | 7801 | 0 | 0 | 1 | 7 | 3.2971 | 1.4609 | 3 | 3 | 4 |
| RIDEXMON | float64 | 7801 | 0 | 0 | 1 | 2 | 1.5251 | 0.4994 | 1 | 2 | 2 |
| RIDEXAGM | float64 | 1728 | 6073 | 77.849 | 96 | 239 | 165.9583 | 41.1934 | 130 | 165 | 201 |
| DMQMILIZ | float64 | 6467 | 1334 | 17.1004 | 1 | 2 | 1.915 | 0.279 | 2 | 2 | 2 |
| DMDBORN4 | float64 | 7801 | 0 | 0 | 1 | 2 | 1.1824 | 0.3862 | 1 | 1 | 1 |
| DMDYRUSR | float64 | 1423 | 6378 | 81.7587 | 1 | 99 | 7.0506 | 14.6364 | 3 | 6 | 6 |
| DMDEDUC2 | float64 | 6064 | 1737 | 22.2664 | 1 | 9 | 3.8394 | 1.1443 | 3 | 4 | 5 |
| DMDMARTZ | float64 | 6063 | 1738 | 22.2792 | 1 | 99 | 1.7254 | 2.501 | 1 | 1 | 2 |
| RIDEXPRG | float64 | 1134 | 6667 | 85.4634 | 1 | 3 | 1.9885 | 0.2465 | 2 | 2 | 2 |
| DMDHHSIZ | float64 | 7801 | 0 | 0 | 1 | 7 | 2.9983 | 1.6544 | 2 | 3 | 4 |
| DMDHRGND | float64 | 1734 | 6067 | 77.7721 | 1 | 2 | 1.579 | 0.4939 | 1 | 2 | 2 |
| DMDHRAGZ | float64 | 1737 | 6064 | 77.7336 | 1 | 4 | 2.6851 | 0.6497 | 2 | 3 | 3 |
| DMDHREDZ | float64 | 1637 | 6164 | 79.0155 | 1 | 3 | 2.1643 | 0.6554 | 2 | 2 | 3 |
| DMDHRMAZ | float64 | 1669 | 6132 | 78.6053 | 1 | 3 | 1.4116 | 0.6839 | 1 | 1 | 2 |
| DMDHSEDZ | float64 | 924 | 6877 | 88.1554 | 1 | 3 | 2.2403 | 0.7018 | 2 | 2 | 3 |
| WTINT2YR | float64 | 7801 | 0 | 0 | 4584.4632 | 170968.3432 | 28810.365 | 20118.9164 | 15126.5955 | 22942.2833 | 35817.1273 |
| WTMEC2YR | float64 | 7801 | 0 | 0 | 4581.5951 | 227108.297 | 38087.7687 | 27465.2449 | 19365.7909 | 30122.075 | 47147.6193 |
| SDMVSTRA | float64 | 7801 | 0 | 0 | 173 | 187 | 179.7608 | 4.2666 | 176 | 180 | 184 |
| SDMVPSU | float64 | 7801 | 0 | 0 | 1 | 2 | 1.4866 | 0.4999 | 1 | 1 | 2 |
| INDFMPIR | float64 | 6801 | 1000 | 12.8189 | 0 | 5 | 2.7924 | 1.6624 | 1.3 | 2.61 | 4.68 |
| BMDSTATS | float64 | 7801 | 0 | 0 | 1 | 4 | 1.1268 | 0.4945 | 1 | 1 | 1 |
| BMXWT | float64 | 7706 | 95 | 1.2178 | 20 | 248.2 | 77.6899 | 24.8103 | 61.3 | 75.5 | 91.6 |
| BMIWT | float64 | 303 | 7498 | 96.1159 | 1 | 4 | 2.8548 | 0.6551 | 3 | 3 | 3 |
| BMXRECUM | float64 | 0 | 7801 | 100 | — | — | — | — | — | — | — |
| BMIRECUM | float64 | 0 | 7801 | 100 | — | — | — | — | — | — | — |
| BMXHEAD | float64 | 0 | 7801 | 100 | — | — | — | — | — | — | — |
| BMIHEAD | float64 | 0 | 7801 | 100 | — | — | — | — | — | — | — |
| BMXHT | float64 | 7719 | 82 | 1.0511 | 117.9 | 200.7 | 164.6445 | 12.166 | 157.3 | 165 | 173 |
| BMIHT | float64 | 110 | 7691 | 98.5899 | 1 | 3 | 2.5636 | 0.8298 | 3 | 3 | 3 |
| BMXBMI | float64 | 7691 | 110 | 1.4101 | 11.1 | 74.8 | 28.3075 | 7.749 | 23 | 27.2 | 32.4 |
| BMDBMIC | float64 | 1712 | 6089 | 78.0541 | 1 | 4 | 2.6162 | 0.9048 | 2 | 2 | 3 |
| BMXLEG | float64 | 7335 | 466 | 5.9736 | 24.9 | 51.6 | 38.1303 | 3.8577 | 35.5 | 38.1 | 40.8 |
| BMILEG | float64 | 396 | 7405 | 94.9237 | 1 | 1 | 1 | 0 | 1 | 1 | 1 |
| BMXARML | float64 | 7591 | 210 | 2.692 | 23.5 | 49.2 | 36.9132 | 3.5055 | 34.9 | 37 | 39.2 |
| BMIARML | float64 | 148 | 7653 | 98.1028 | 1 | 1 | 1 | 0 | 1 | 1 | 1 |
| BMXARMC | float64 | 7588 | 213 | 2.7304 | 15.8 | 63.3 | 32.2205 | 6.0139 | 28.2 | 32.1 | 36 |
| BMIARMC | float64 | 151 | 7650 | 98.0644 | 1 | 1 | 1 | 0 | 1 | 1 | 1 |
| BMXWAIST | float64 | 7436 | 365 | 4.6789 | 46.9 | 187 | 95.9177 | 19.317 | 82.3 | 95.3 | 108.5 |
| BMIWAIST | float64 | 300 | 7501 | 96.1543 | 1 | 1 | 1 | 0 | 1 | 1 | 1 |
| BMXHIP | float64 | 6776 | 1025 | 13.1393 | 69.9 | 187.1 | 106.2585 | 14.6603 | 96.4 | 103.7 | 113.5 |
| BMIHIP | float64 | 361 | 7440 | 95.3724 | 1 | 1 | 1 | 0 | 1 | 1 | 1 |
| BPQ020 | float64 | 6615 | 1186 | 15.2032 | 1 | 9 | 1.6515 | 0.5108 | 1 | 2 | 2 |
| BPQ030 | float64 | 2332 | 5469 | 70.1064 | 1 | 9 | 1.2153 | 0.799 | 1 | 1 | 1 |
| BPQ150 | float64 | 2333 | 5468 | 70.0936 | 1 | 9 | 1.183 | 0.4708 | 1 | 1 | 1 |
| BPQ080 | float64 | 6615 | 1186 | 15.2032 | 1 | 9 | 1.6544 | 0.7287 | 1 | 2 | 2 |
| BPQ101D | float64 | 6615 | 1186 | 15.2032 | 1 | 9 | 1.7658 | 0.6321 | 1 | 2 | 2 |

### Adult analytical dataset

| Variable | dtype | Nonmissing | Missing | Missing % | Min | Max | Mean | SD | 25% | Median | 75% |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SEQN | float64 | 6064 | 0 | 0 | 130378 | 142310 | 136346.3001 | 3437.8646 | 133335.5 | 136391 | 139304.25 |
| BPXOSY1 | float64 | 5863 | 201 | 3.3146 | 75 | 232 | 123.0735 | 18.5386 | 110 | 121 | 133 |
| BPXOSY2 | float64 | 5856 | 208 | 3.4301 | 65 | 233 | 122.9356 | 18.4813 | 110 | 120 | 133 |
| BPXOSY3 | float64 | 5843 | 221 | 3.6445 | 62 | 232 | 122.7277 | 18.3782 | 110 | 120 | 132 |
| BPXODI1 | float64 | 5863 | 201 | 3.3146 | 37 | 142 | 75.3074 | 11.3754 | 68 | 75 | 82 |
| BPXODI2 | float64 | 5856 | 208 | 3.4301 | 32 | 139 | 74.6325 | 11.3026 | 67 | 74 | 81 |
| BPXODI3 | float64 | 5843 | 221 | 3.6445 | 26 | 136 | 74.2653 | 11.2079 | 67 | 74 | 81 |
| BPXOPLS1 | float64 | 5863 | 201 | 3.3146 | 35 | 129 | 70.9935 | 12.3147 | 62 | 70 | 78 |
| BPXOPLS2 | float64 | 5856 | 208 | 3.4301 | 32 | 131 | 71.5599 | 12.3329 | 63 | 71 | 79 |
| BPXOPLS3 | float64 | 5843 | 221 | 3.6445 | 31 | 128 | 71.9577 | 12.3389 | 63 | 71 | 80 |
| RIDAGEYR | float64 | 6064 | 0 | 0 | 20 | 80 | 53.8501 | 17.1833 | 39 | 57 | 68 |
| RIAGENDR | float64 | 6064 | 0 | 0 | 1 | 2 | 1.5515 | 0.4974 | 1 | 2 | 2 |
| RIDRETH3 | float64 | 6064 | 0 | 0 | 1 | 7 | 3.311 | 1.3846 | 3 | 3 | 3 |
| INDFMPIR | float64 | 5272 | 792 | 13.0607 | 0 | 5 | 2.92 | 1.6551 | 1.41 | 2.82 | 5 |
| WTMEC2YR | float64 | 6064 | 0 | 0 | 4581.5951 | 227108.297 | 40412.4619 | 29311.8023 | 20169.5785 | 31816.8941 | 50177.1118 |
| SDMVSTRA | float64 | 6064 | 0 | 0 | 173 | 187 | 179.701 | 4.2599 | 176 | 180 | 183 |
| SDMVPSU | float64 | 6064 | 0 | 0 | 1 | 2 | 1.4908 | 0.5 | 1 | 1 | 2 |
| BMXBMI | float64 | 5970 | 94 | 1.5501 | 11.1 | 74.8 | 29.827 | 7.3586 | 24.7 | 28.5 | 33.6 |
| BMXWT | float64 | 5983 | 81 | 1.3358 | 27.9 | 248.2 | 83.292 | 22.3743 | 67.55 | 79.9 | 95.4 |
| BMXHT | float64 | 5997 | 67 | 1.1049 | 133 | 200.7 | 166.898 | 10.0627 | 159.6 | 166.5 | 174.2 |
| BMXWAIST | float64 | 5762 | 302 | 4.9802 | 60 | 187 | 101.0878 | 16.8985 | 88.9 | 99.5 | 111.4 |
| BMXARMC | float64 | 5890 | 174 | 2.8694 | 16 | 63.3 | 33.6039 | 5.2887 | 29.9 | 33.2 | 36.7 |
| BPQ020 | float64 | 6064 | 0 | 0 | 1 | 9 | 1.6232 | 0.5214 | 1 | 2 | 2 |
| BPQ030 | float64 | 2312 | 3752 | 61.8734 | 1 | 9 | 1.2102 | 0.7844 | 1 | 1 | 1 |
| BPQ150 | float64 | 2313 | 3751 | 61.8569 | 1 | 9 | 1.1777 | 0.4678 | 1 | 1 | 1 |
| BPQ080 | float64 | 6064 | 0 | 0 | 1 | 9 | 1.6273 | 0.7464 | 1 | 2 | 2 |
| BPQ101D | float64 | 6064 | 0 | 0 | 1 | 9 | 1.7447 | 0.656 | 1 | 2 | 2 |
| avg_systolic | float64 | 5857 | 207 | 3.4136 | 70 | 232.3333 | 122.9122 | 18.0481 | 110.6667 | 120.3333 | 132.6667 |
| avg_diastolic | float64 | 5857 | 207 | 3.4136 | 34 | 139 | 74.7361 | 10.9953 | 67.3333 | 74 | 81.3333 |
| avg_pulse | float64 | 5857 | 207 | 3.4136 | 34 | 129.3333 | 71.5016 | 12.1515 | 63 | 70.3333 | 79 |
| pulse_pressure | float64 | 5857 | 207 | 3.4136 | 16.6667 | 136.6667 | 48.1761 | 14.3226 | 38.3333 | 45.6667 | 55 |
| mean_arterial_pressure | float64 | 5857 | 207 | 3.4136 | 51.3333 | 155.8889 | 90.7948 | 11.9829 | 82.7778 | 89.6667 | 97.4444 |
| bp_readings_count | int64 | 6064 | 0 | 0 | 0 | 3 | 2.8961 | 0.5422 | 3 | 3 | 3 |
| pulse_readings_count | int64 | 6064 | 0 | 0 | 0 | 3 | 2.8961 | 0.5422 | 3 | 3 | 3 |
| hypertension_self_reported | float64 | 6060 | 4 | 0.066 | 0 | 1 | 0.3817 | 0.4858 | 0 | 0 | 1 |
| hypertension_told_twice | float64 | 2293 | 3771 | 62.1867 | 0 | 1 | 0.8535 | 0.3537 | 1 | 1 | 1 |
| taking_bp_medication | float64 | 2310 | 3754 | 61.9063 | 0 | 1 | 0.8325 | 0.3735 | 1 | 1 | 1 |
| high_cholesterol_self_reported | float64 | 6029 | 35 | 0.5772 | 0 | 1 | 0.4155 | 0.4928 | 0 | 0 | 1 |

### Missingness and summaries within each original source

#### BPXO_L

| Variable | dtype | Nonmissing | Missing | Missing % | Min | Max | Mean | SD | 25% | Median | 75% |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SEQN | float64 | 7801 | 0 | 0 | 130378 | 142310 | 136349.4871 | 3449.4908 | 133335 | 136382 | 139325 |
| BPAOARM | str | 7654 | 147 | 1.8844 | — | — | — | — | — | — | — |
| BPAOCSZ | float64 | 7611 | 190 | 2.4356 | 2 | 5 | 3.5232 | 0.6712 | 3 | 4 | 4 |
| BPXOSY1 | float64 | 7517 | 284 | 3.6406 | 61 | 232 | 119.2885 | 18.5611 | 106 | 117 | 130 |
| BPXODI1 | float64 | 7517 | 284 | 3.6406 | 33 | 142 | 72.748 | 11.8956 | 64 | 72 | 80 |
| BPXOSY2 | float64 | 7505 | 296 | 3.7944 | 59 | 233 | 119.0797 | 18.5713 | 106 | 116 | 129 |
| BPXODI2 | float64 | 7505 | 296 | 3.7944 | 32 | 139 | 72.0898 | 11.8484 | 64 | 71 | 79 |
| BPXOSY3 | float64 | 7480 | 321 | 4.1149 | 50 | 232 | 118.9176 | 18.4952 | 106 | 116 | 129 |
| BPXODI3 | float64 | 7480 | 321 | 4.1149 | 24 | 136 | 71.8059 | 11.7674 | 64 | 71 | 79 |
| BPXOPLS1 | float64 | 7517 | 284 | 3.6406 | 35 | 158 | 72.3382 | 12.7152 | 63 | 71 | 80 |
| BPXOPLS2 | float64 | 7505 | 296 | 3.7944 | 32 | 141 | 73.087 | 12.776 | 64 | 72 | 81 |
| BPXOPLS3 | float64 | 7480 | 321 | 4.1149 | 31 | 154 | 73.685 | 12.8939 | 65 | 73 | 82 |

#### DEMO_L

| Variable | dtype | Nonmissing | Missing | Missing % | Min | Max | Mean | SD | 25% | Median | 75% |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SEQN | float64 | 11933 | 0 | 0 | 130378 | 142310 | 136344 | 3444.9047 | 133361 | 136344 | 139327 |
| SDDSRVYR | float64 | 11933 | 0 | 0 | 12 | 12 | 12 | 0 | 12 | 12 | 12 |
| RIDSTATR | float64 | 11933 | 0 | 0 | 1 | 2 | 1.7425 | 0.4373 | 1 | 2 | 2 |
| RIAGENDR | float64 | 11933 | 0 | 0 | 1 | 2 | 1.5328 | 0.4989 | 1 | 2 | 2 |
| RIDAGEYR | float64 | 11933 | 0 | 0 | 0 | 80 | 38.3179 | 25.602 | 13 | 37 | 62 |
| RIDAGEMN | float64 | 377 | 11556 | 96.8407 | 0 | 24 | 11.6286 | 6.8054 | 6 | 11 | 17 |
| RIDRETH1 | float64 | 11933 | 0 | 0 | 1 | 5 | 3.1046 | 1.0763 | 3 | 3 | 4 |
| RIDRETH3 | float64 | 11933 | 0 | 0 | 1 | 7 | 3.3205 | 1.5184 | 3 | 3 | 4 |
| RIDEXMON | float64 | 8860 | 3073 | 25.7521 | 1 | 2 | 1.5202 | 0.4996 | 1 | 2 | 2 |
| RIDEXAGM | float64 | 2787 | 9146 | 76.6446 | 0 | 239 | 121.9085 | 67.1587 | 66 | 122 | 179.5 |
| DMQMILIZ | float64 | 8301 | 3632 | 30.4366 | 1 | 7 | 1.917 | 0.2824 | 2 | 2 | 2 |
| DMDBORN4 | float64 | 11914 | 19 | 0.1592 | 1 | 2 | 1.1574 | 0.3642 | 1 | 1 | 1 |
| DMDYRUSR | float64 | 1875 | 10058 | 84.2873 | 1 | 99 | 7.3349 | 15.8292 | 3 | 6 | 6 |
| DMDEDUC2 | float64 | 7794 | 4139 | 34.6853 | 1 | 9 | 3.805 | 1.1538 | 3 | 4 | 5 |
| DMDMARTZ | float64 | 7792 | 4141 | 34.7021 | 1 | 99 | 1.7785 | 3.1011 | 1 | 1 | 2 |
| RIDEXPRG | float64 | 1503 | 10430 | 87.4047 | 1 | 3 | 2.2369 | 0.4853 | 2 | 2 | 3 |
| DMDHHSIZ | float64 | 11933 | 0 | 0 | 1 | 7 | 3.2428 | 1.6995 | 2 | 3 | 4 |
| DMDHRGND | float64 | 4115 | 7818 | 65.5158 | 1 | 2 | 1.5643 | 0.4959 | 1 | 2 | 2 |
| DMDHRAGZ | float64 | 4124 | 7809 | 65.4404 | 1 | 4 | 2.5395 | 0.6411 | 2 | 2 | 3 |
| DMDHREDZ | float64 | 3746 | 8187 | 68.6081 | 1 | 3 | 2.1714 | 0.6601 | 2 | 2 | 3 |
| DMDHRMAZ | float64 | 4020 | 7913 | 66.3119 | 1 | 3 | 1.3811 | 0.6814 | 1 | 1 | 2 |
| DMDHSEDZ | float64 | 2127 | 9806 | 82.1755 | 1 | 3 | 2.275 | 0.694 | 2 | 2 | 3 |
| WTINT2YR | float64 | 11933 | 0 | 0 | 4584.4632 | 170968.3432 | 27404.1357 | 19449.1552 | 14331.7536 | 21670.186 | 33831.3316 |
| WTMEC2YR | float64 | 11933 | 0 | 0 | 0 | 227108.297 | 27404.1357 | 27962.9625 | 0 | 21717.8492 | 38341.15 |
| SDMVSTRA | float64 | 11933 | 0 | 0 | 173 | 187 | 179.9183 | 4.3096 | 176 | 180 | 184 |
| SDMVPSU | float64 | 11933 | 0 | 0 | 1 | 2 | 1.4917 | 0.5 | 1 | 1 | 2 |
| INDFMPIR | float64 | 9892 | 2041 | 17.1038 | 0 | 5 | 2.7082 | 1.6701 | 1.18 | 2.5 | 4.5 |

#### BMX_L

| Variable | dtype | Nonmissing | Missing | Missing % | Min | Max | Mean | SD | 25% | Median | 75% |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SEQN | float64 | 8860 | 0 | 0 | 130378 | 142310 | 136345.8282 | 3453.7763 | 133319.75 | 136377.5 | 139336.25 |
| BMDSTATS | float64 | 8860 | 0 | 0 | 1 | 4 | 1.1323 | 0.5038 | 1 | 1 | 1 |
| BMXWT | float64 | 8754 | 106 | 1.1964 | 2.7 | 248.2 | 70.549 | 30.389 | 54.2 | 71.7 | 89.1 |
| BMIWT | float64 | 345 | 8515 | 96.1061 | 1 | 4 | 2.8812 | 0.6244 | 3 | 3 | 3 |
| BMXRECUM | float64 | 454 | 8406 | 94.8758 | 48.5 | 118.8 | 84.33 | 14.0582 | 73.475 | 84.7 | 96.1 |
| BMIRECUM | float64 | 18 | 8842 | 99.7968 | 1 | 1 | 1 | 0 | 1 | 1 | 1 |
| BMXHEAD | float64 | 70 | 8790 | 99.2099 | 34.4 | 46.5 | 41.9329 | 2.7985 | 40.2 | 42.4 | 44 |
| BMIHEAD | float64 | 0 | 8860 | 100 | — | — | — | — | — | — | — |
| BMXHT | float64 | 8499 | 361 | 4.0745 | 79.1 | 200.7 | 159.6645 | 19.8649 | 154.4 | 163.6 | 172.1 |
| BMIHT | float64 | 134 | 8726 | 98.4876 | 1 | 3 | 2.3134 | 0.9532 | 1 | 3 | 3 |
| BMXBMI | float64 | 8471 | 389 | 4.3905 | 11.1 | 74.8 | 27.2467 | 8.1378 | 21.6 | 26.4 | 31.7 |
| BMDBMIC | float64 | 2492 | 6368 | 71.8736 | 1 | 4 | 2.561 | 0.877 | 2 | 2 | 3 |
| BMXLEG | float64 | 7335 | 1525 | 17.2122 | 24.9 | 51.6 | 38.1303 | 3.8577 | 35.5 | 38.1 | 40.8 |
| BMILEG | float64 | 396 | 8464 | 95.5305 | 1 | 1 | 1 | 0 | 1 | 1 | 1 |
| BMXARML | float64 | 8568 | 292 | 3.2957 | 10 | 49.2 | 35.1119 | 6.1848 | 33.6 | 36.5 | 39 |
| BMIARML | float64 | 200 | 8660 | 97.7427 | 1 | 1 | 1 | 0 | 1 | 1 | 1 |
| BMXARMC | float64 | 8562 | 298 | 3.3634 | 12 | 63.3 | 30.5605 | 7.3697 | 26.4 | 31.2 | 35.4 |
| BMIARMC | float64 | 205 | 8655 | 97.6862 | 1 | 1 | 1 | 0 | 1 | 1 | 1 |
| BMXWAIST | float64 | 8190 | 670 | 7.5621 | 39.8 | 187 | 92.1208 | 22.0505 | 77.5 | 92.7 | 107 |
| BMIWAIST | float64 | 347 | 8513 | 96.0835 | 1 | 1 | 1 | 0 | 1 | 1 | 1 |
| BMXHIP | float64 | 6776 | 2084 | 23.5214 | 69.9 | 187.1 | 106.2585 | 14.6603 | 96.4 | 103.7 | 113.5 |
| BMIHIP | float64 | 361 | 8499 | 95.9255 | 1 | 1 | 1 | 0 | 1 | 1 | 1 |

#### BPQ_L

| Variable | dtype | Nonmissing | Missing | Missing % | Min | Max | Mean | SD | 25% | Median | 75% |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SEQN | float64 | 8501 | 0 | 0 | 130378 | 142310 | 136369.1366 | 3443.2833 | 133378 | 136402 | 139342 |
| BPQ020 | float64 | 8498 | 3 | 0.0353 | 1 | 9 | 1.6594 | 0.5423 | 1 | 2 | 2 |
| BPQ030 | float64 | 2968 | 5533 | 65.0865 | 1 | 9 | 1.2291 | 0.8116 | 1 | 1 | 1 |
| BPQ150 | float64 | 2969 | 5532 | 65.0747 | 1 | 9 | 1.1869 | 0.477 | 1 | 1 | 1 |
| BPQ080 | float64 | 8498 | 3 | 0.0353 | 1 | 9 | 1.6799 | 0.7553 | 1 | 2 | 2 |
| BPQ101D | float64 | 8498 | 3 | 0.0353 | 1 | 9 | 1.777 | 0.6251 | 1 | 2 | 2 |

## Reproducibility

Run `python scripts/download_nhanes.py` then `python scripts/build_nhanes_dataset.py`. Source hashes below must match `data/metadata/source_manifest.json`; the builder refuses mismatches. Checksums identify local bytes and are not publisher-signed authenticity certificates. No participant-level data are included in this report.

| Source | Bytes | SHA-256 |
| --- | --- | --- |
| BPXO_L | 696720 | 189aa9bed689d2c69cf8d780b01de85073276fea5694dd52cdf696229f9054a6 |
| DEMO_L | 2582160 | ca4374a158b493b8b0163e1388da21d57a18d1b9cecff2aa4e2fa2bec494fe23 |
| BMX_L | 1563200 | 44440c416d9ad709e8b1708a5975378ab4d5b18edc39eb5015c2ae7186500170 |
| BPQ_L | 409680 | 0acde3af0526c375942fe0735e3bf69a0422bcbc606f98a478209d2f47baa4b5 |

| Generated file | Rows | Columns | SHA-256 |
| --- | --- | --- | --- |
| nhanes_merged.csv | 7801 | 64 | e30ea09ee0bbc3ed0055dfdd3c696432ced3ae8b3ad69974e777013061aa5d0d |
| nhanes_adults.csv | 6064 | 38 | 5b6fe74b453cbcf0e14ce100b1224c775c6aae0a701826aaeded6ad6e07c9cb9 |

## Limitations

These are public-use cross-sectional survey data, subject to nonresponse and component eligibility. Age is top-coded at 80; income-to-poverty ratio is top-coded at 5. Questionnaire responses describe reported history and treatment, not diagnosis. Potential targets must not be used with direct recodings or related follow-up questions as predictors without assessing leakage. MAP is an algebraic approximation from averages, not a directly observed arterial measurement. Pregnant participants are not excluded. Additional source-only variables retain their CDC meanings; consult their official codebooks before use. No imputation, survey-weighted inference, or modeling is implemented.

Sources and interpretation: [provenance](dataset_provenance.md), [data dictionary](data_dictionary.md).
