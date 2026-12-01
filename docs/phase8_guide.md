# Phase 8 — baseline, linear and Ridge regression

This phase trains only DummyRegressor(strategy="mean"), LinearRegression and
Ridge. It consumes **existing Phase 7 assignments**; there is no split function
in this workflow. Select the original NHANES source and scaled Phase 7 A/B
runs. Their reference inputs are verified through the existing Phase 6/7
services, including the source checksum and target/row alignment.

## Fitting and evaluation

Each estimator receives a new Pipeline from the approved Phase 7 factory,
followed by its regressor. Inputs are the raw predictors, **not** Phase 7's
holdout-fitted transformed matrices. Median imputation, standardization and
one-hot encoding fit on training rows only. The Phase 7 response vocabulary and
BPQ150 skip/missing distinctions are preserved. The target is never imputed.
Original input features remain A's four and B's eight; transformed widths are
6 and 24. IDs, survey metadata and target-derived variables never enter X.

For Ridge, ordinary sklearn GridSearchCV evaluates alpha 0.1, 1, 10, 100 with
GroupKFold over **training groups only**, normally five folds (or the number of
training groups if fewer than five; at least two are required). NHANES group
IDs are checked against the SDMVSTRA/SDMVPSU pair. No shuffle, seed search or
new holdout occurs. Each CV fit clones the entire unfitted pipeline. The chosen
alpha minimizes the arithmetic mean of validation-fold RMSE; exact ties keep
the first alpha in the listed order. The best pipeline is refitted on the
whole training partition. Ridge uses the deterministic SVD solver, suitable
for the redundant one-hot columns retained by the approved preprocessor.

LinearRegression and the mean baseline fit once on the training partition.
Every fitted model is then scored on train and test with MAE, RMSE (both mmHg)
and R² (unitless). A constant/singleton target gives null R² rather than a
misleading finite replacement. The baseline predicts the **training** target
mean for every record. Residual is actual minus predicted: positive means
underprediction. Training scores describe fit, not independent generalization.

A/B comparisons require identical participant order, survey metadata, group IDs
and partition assignments. Mismatched Phase 7 runs block the comparison. The
page may train a subset of models/feature sets for inspection; the reference
verification runs all six combinations in one comparable bundle. It reports
pairwise differences in holdout RMSE without choosing an automatic winner.
Ridge's alpha remains fixed by training CV even if its test score is worse
than ordinary linear regression. No clinical threshold or accuracy claim is
defined. Metrics are unweighted descriptions of this holdout sample, not
national population estimates or causal effects.

## UI

Open **آموزش مدل و ارزیابی اولیه**. Select a library source, A, B or both, the
scaled Phase 7 references and models. Generate once to save a new run. Review
the train/test comparison table, RMSE chart, Ridge CV table and leakage checks.
Choose a model and partition to view actual/predicted scatter, residual
histogram and prediction preview. The default chart partition is test.
Repeatedly inspecting the same test set should not guide subsequent tuning.
Model/feature selection in later phases should remain within training CV.

## Persistence

The existing local filesystem pattern is reused without a database migration:

```text
data/storage/datasets/<source UUID>/modeling/runs/<run UUID>/
    models.pkl          # dict: A__baseline, A__linear, A__ridge, B__...
    predictions.csv     # source position, SEQN, partition, feature set, model,
                        # actual, predicted, residual
    metrics.csv
    assignments.csv     # exact Phase 7 assignments + ridge_cv_fold (-1 for test)
    report.json
    metadata.json
```

The fitted artifact contains the **entire pipelines**, ready to predict on raw
approved X. Reports record model classes/parameters, chosen alpha, every CV
score/fold group assignment, feature names, source checksum, source and split
references, seed and metrics. Metadata records output hashes and sklearn,
NumPy and Pandas versions. Each run is staged and published into a new UUID
folder; earlier runs and sources are never overwritten. Export and reload
verify all output hashes and the registered source. Reload requires the saved
sklearn version and consumes only artifacts produced in trusted local storage;
there is no pickle uploader. Pickle is executable serialization: these local
hashes detect corruption but do not establish trust in externally supplied
artifacts. Keep the original environment for reliable reuse.

```python
from src.storage import get_catalog
from src.storage.modeling import ModelRunService

service = ModelRunService(get_catalog())
pipelines = service.load(source_dataset_uuid, model_run_uuid)
# X_test_raw comes from service.inputs(...), restricted by saved assignments.
predictions = pipelines["B__ridge"].predict(X_test_raw)
```

No participant-level research output or generated artifact belongs in Git. The
existing data/ and reports/ ignore rules apply. Source deletion through the
library also deletes its subordinate model bundles.

## Verification

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe scripts/verify_phase8.py
.venv\Scripts\python.exe scripts/verify_phase8_browser.py
```

The reference verifier requires existing scaled Phase 7 A/B runs with seed 42.
It trains all six models, verifies reload/export and original/prior-file hashes,
and writes local evidence and standalone plots to reports/phase8/. Plot generation
uses Matplotlib available in the local typography QA environment; this is an
optional verification dependency, not a new application dependency. The browser
script needs Playwright and installed Chrome, uses isolated storage copied from
approved inputs and captures aggregate views only. See the
[Persian verification report](phase8_report_fa.md) for actual results.

Primary sklearn references:
[GroupKFold](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.GroupKFold.html),
[GridSearchCV](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.GridSearchCV.html),
[Ridge](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.Ridge.html).
