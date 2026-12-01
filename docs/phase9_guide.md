# Phase 9 — Decision Tree and Random Forest

Phase 9 extends the existing modeling service and page; it introduces no new
framework, database, dependency or model-page structure. The three Phase 8
models and old saved runs remain supported. Their default model selection is
preserved. Add Decision Tree and Random Forest in the existing model selector
for the complete five-model comparison.

## Prespecified fitting

Only DecisionTreeRegressor and RandomForestRegressor are added. Both use seed
42. The small grids below were fixed before inspecting test performance:

| Model | Grid | Candidates |
| --- | --- | --- |
| Decision Tree | max_depth=[3,6], min_samples_leaf=[10,30] | 4 |
| Random Forest | n_estimators=[100], max_depth=[6,None], min_samples_leaf=[5,15] | 4 |

The number of forest trees is fixed to keep computation bounded; it is recorded
in every candidate. Forest uses bootstrap=True, max_features=1.0 and n_jobs=1;
remaining estimator defaults are recorded in the saved hyperparameters. The
search is GridSearchCV with GroupKFold, normally five folds, negative RMSE,
one job, and a refit on the whole training partition. The lowest arithmetic
mean validation-fold RMSE wins; exact ties retain the first grid candidate.
There is no seed search or adjustment using holdout results. Each model has
20 fold fits and one refit. No additional tuning framework is introduced.

Both sets reuse the **exact saved Phase 7 assignments** already used in Phase 8:
seed 42, 4,653 training and 1,204 test participants, 24 and 6 whole survey groups.
NHANES groups are the SDMVSTRA/SDMVPSU pair. The service checks group/participant
overlap and A/B alignment, and rejects a Phase 9 NHANES reference with other
seed, fraction, counts or group counts. It never calls a splitting function.
Compatible custom fixtures still exercise the existing generic service.

The approved Phase 7 pipeline factory receives raw X; median imputation and
one-hot encoding fit separately inside every training fold. StandardScaler is
disabled for tree models using the factory's existing option. The Phase 8
linear models retain standardization and their original Ridge search. Codes,
structural skips and missing statuses retain their approved meanings. Targets,
identifiers, row positions and survey metadata never enter X. No target is
imputed. The saved scaled Phase 7 reference supplies assignments and raw-source
provenance; its previously transformed matrix is not used for tree fitting.

## Evaluation and importance

All models use the same metrics and export conventions: MAE/RMSE in mmHg and
unitless R², with separate train/test rows. Residual (prediction error) is
**actual minus predicted**. The dashboard compares the five models using the
existing table, RMSE chart, scatter and residual histogram, plus one forest
importance chart when a forest is selected. Old Phase 8 bundles without tree
metadata still display normally. There is no automatic winner from test scores.

Forest importance is the fitted training forest's impurity-decrease (MDI)
importance. Encoded columns are stored, and one-hot importances are summed by
original predictor for the main chart. These are descriptive training-model
quantities, not holdout-based selection, causal effects or clinical evidence.
They can favor high-cardinality/continuous predictors and divide importance
between correlated variables. No SHAP, permutation tuning or additional
algorithm is implemented. If all trees are constant, importances are zero.

## Persistence and reproduction

The existing immutable bundle path and files are retained:
`data/storage/datasets/<source UUID>/modeling/runs/<run UUID>/` with models.pkl,
predictions.csv, metrics.csv, assignments.csv, report.json and metadata.json.
Models.pkl contains complete fitted preprocessing/regressor pipelines.
Reports record every CV candidate/fold score, best parameters, seeds, source and
Phase 7 references, feature names, importance and leakage checks. The assignments
CSV retains the original positions/IDs/metadata and adds `group_cv_fold` for
tuned tree models (-1 on test); `ridge_cv_fold` remains compatible with Phase 8.
Source and all output hashes are checked before export or reload. Existing
runs and original datasets are not overwritten. No participant data, database,
font binary or trained artifact is committed.

Restart the application, select the saved run, then click **بررسی بارگذاری مجدد
مدل‌ها**. This loads the saved trusted local pipelines without training. Programmatic
reload uses ModelRunService.load; it requires the recorded sklearn version.
Pickle must only be read from trusted local application storage; no model upload
path is provided. Hashes detect corruption, not malicious replacement of both
artifact and manifest. Use the recorded library versions for reproducibility.

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe scripts/verify_phase9.py
.venv\Scripts\python.exe scripts/verify_phase9_browser.py
```

The reference verifier uses the approved Phase 8 bundle's Phase 7 references,
trains all ten pipelines, confirms the three prior algorithms reproduce their
metrics, checks original/prior-file hashes, and launches a separate Python
process to verify all reloaded predictions and trace alignment. Evidence and
standalone plots remain in reports/phase9/ outside Git. Plot rendering uses the
optional local Matplotlib QA environment. Browser QA requires Playwright and
installed Chrome; it uses an isolated copy of approved inputs/results, restarts
Streamlit, and verifies reload/download on mobile. The page training action is
covered by the Streamlit AppTest. See the [Persian report](phase9_report_fa.md).

Official references: [DecisionTreeRegressor](https://scikit-learn.org/stable/modules/generated/sklearn.tree.DecisionTreeRegressor.html),
[RandomForestRegressor](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.RandomForestRegressor.html),
[forest impurity importance limitations](https://scikit-learn.org/stable/auto_examples/ensemble/plot_forest_importances.html).
