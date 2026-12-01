# Phase 7 — split and preprocessing

No model is trained. The primary workflow reads an existing, verified Phase 6
A/B bundle (original waist representation), checks it against the original
NHANES table, and retrieves survey metadata by the stored source row positions.
It never uses an active Phase 5 cleaning run. Phase 6 remains unchanged.

## Split

Defaults: test fraction 0.2 and seed 42. `GroupShuffleSplit` groups NHANES by the
**pair** SDMVSTRA/SDMVPSU, not PSU alone. Its fraction is a fraction of groups;
achieved participant percentages are reported. A and B use the same input row
order and metadata, so identical split settings give identical assignments.
No seed search, target stratification, or distribution-based split optimization
is performed. Participant and group overlap are checked before any fitting.

Custom original library tables must have the same A/B predictor names, numeric
avg_systolic, a registered participant ID, and documented NHANES response codes.
The user confirms the coding and that the source was not globally imputed or
statistically filtered. Without survey columns, unique participants use
`train_test_split`; repeated IDs use `GroupShuffleSplit` by participant. Partial
or missing survey design does not silently fall back to a different split.
Repeated IDs assigned to conflicting survey groups block generation. Missing
targets are excluded, never imputed; invalid nonmissing targets block fitting.

## Pipeline

`src.data.preprocessing.make_preprocessor(feature_set, standardize=True)`
returns a **new unfitted sklearn Pipeline**. A stateless FunctionTransformer
interprets original response codes; ColumnTransformer then applies:

- Continuous: SimpleImputer(strategy="median"), then StandardScaler. Both fit
  on training rows only. An entirely missing training feature blocks generation.
- Categorical: OneHotEncoder with readable names, no dropped category, dense
  output and handle_unknown="ignore". Vocabulary is specified from the
  codebook, not inferred from test data. Absent training categories retain
  their dedicated columns; novel external values produce an all-zero block.

Gender: male/female/missing. BPQ020 and BPQ080: yes/no/refused/unknown/missing.
BPQ150 retains yes/no/refused/unknown and distinguishes missing statuses:
`structural_skip` when BPQ020 is 2/7/9, `missing_eligible` when BPQ020 is 1,
and `missing_unknown_eligibility` when BPQ020 is missing. Nonmissing responses
are retained regardless of routing; no missing answer is inferred as No.
BPQ030 is not used. See the [CDC BPQ_L codebook](https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/BPQ_L.htm).

The factory's `standardize=False` configuration keeps median imputation and
one-hot encoding while leaving continuous features in original units for later
tree models. With fixed vocabularies A has 6 output columns (3 continuous + 3
gender), and B has 24 (4 continuous + 20 category indicators). Zero columns for
unobserved codebook categories are deliberate. Constant numerical features have
zero output standard deviation; StandardScaler uses scale 1 for them.

Future cross-validation must receive the **raw training X** and a fresh pipeline
from this factory (or an sklearn clone) inside each fold. Do not use the exported
training matrix or the holdout-fitted transformer for cross-validation: those
medians/scales have seen the whole training partition. The frozen test set
must stay outside model/feature/hyperparameter selection. Later NHANES CV should
also respect survey groups. No cross-validation or estimator is run here.

```python
from src.data.preprocessing import make_preprocessor

unfitted_linear_preprocessing = make_preprocessor("B", standardize=True)
unfitted_tree_preprocessing = make_preprocessor("B", standardize=False)
```

## Storage and reuse

Immutable UUID folders reuse the local catalog filesystem pattern:
`data/storage/datasets/<dataset UUID>/preparation/runs/<run UUID>/`.
Each contains X_train.csv, X_test.csv, y_train.csv, y_test.csv, assignments.csv,
configuration.json, report.json and metadata.json. No pickle loading or database
migration is needed. Source UUID/SHA-256, Phase 6 run/configuration, seed, split
method, preprocessing settings, categories, output names and library versions
are recorded. Reported medians and train means/stds document the fitted state.
Assignments retain source positions, IDs, survey metadata, group IDs and
partition; these columns never enter X. Within each partition, CSV row order
matches the filtered assignments table. Targets are exported separately.

To reproduce, use PreparationService.inputs with the saved source and Phase 6
run ID, then call prepare_data with the saved configuration. Keep the recorded
sklearn/Pandas versions for exact reproducibility and compare assignments.csv
and output hashes. For custom inputs, repeat the explicit schema confirmation.
Original source and all generated file hashes are verified before export.
Each new generation creates a fresh folder; previous runs are never overwritten.
Research data, assignments and local databases stay outside Git.

## UI and checks

Open **تقسیم داده و پیش‌پردازش**, select A/B and its Phase 6 run, keep or change
the test fraction and seed, choose scaled (linear) or unscaled (tree) numerical
processing, then generate. The report shows actual counts and percentages,
missingness, training scaling statistics, categories, leakage checks and
previews. Settings changes affect the next generation; history shows the saved
configuration of the selected run.

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe scripts/verify_phase7.py
.venv\Scripts\python.exe scripts/verify_phase7_browser.py
```

The reference verifier requires already approved Phase 6 A and B bundles; it
does not regenerate or modify them. Evidence remains local in reports/phase7/.
The browser verifier uses an isolated catalog and Playwright/installed Chrome
for QA only. See [verification report](phase7_report_fa.md) for actual results.
Official sklearn references: [GroupShuffleSplit](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.GroupShuffleSplit.html),
[OneHotEncoder](https://scikit-learn.org/stable/modules/generated/sklearn.preprocessing.OneHotEncoder.html),
[SimpleImputer](https://scikit-learn.org/stable/modules/generated/sklearn.impute.SimpleImputer.html).
