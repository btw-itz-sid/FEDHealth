# Released models, comparisons and personal reports

Every authenticated account, including a normal personal account, can choose administrator-released research models on **New assessment**. The active model remains the default; releasing alternatives does not replace it. Candidates that have not been reviewed/released are not usable through a guessed model ID.

The selector groups clinical-demographic and PIMA input forms separately. Changing profiles clears measurements and results. Comparison accepts 2-4 distinct released models on the same profile and validates exactly the eight required measurements on the server before any inference. It sends identical inputs to each model and saves successful results only to the requesting account, with a shared comparison ID, model/version, model type and the actual recorded cutoff. Failed models remain visible as unavailable. One successful response cannot establish agreement between models.

## Four compatible PIMA choices

The prepared research demonstration uses four distinct pipelines:

1. FedAvg logistic regression from the frozen algorithm benchmark.
2. FedProx logistic regression from that benchmark.
3. Federated neural network (FedAvg) from that benchmark.
4. A fixed centralized logistic regression baseline, explicitly labelled centralized.

The first three selected configurations were chosen using validation records. The additional baseline uses seed 42, balanced classes and no optimization; its final-test result is not tuned. All four use the public PIMA source and the same 491/123/154 train/validation/test membership. These are different from the separately prepared clinical-demographic model and its 95.93% test result. Do not combine those populations or present PIMA scores as an improvement on the clinical cohort. Different models may produce the same classification or probability; disagreement is never manufactured.

Prepare the fourth baseline and verify the four local artifacts after running the documented algorithm benchmark with `--save-models`:

```powershell
backend/ml-service/.venv/Scripts/python.exe scripts/prepare_assessment_choices.py
```

This writes an operator manifest under `tmp/assessment-choice-artifacts.json`; it does not register, release, activate or deploy models. It checks four distinct artifact hashes and the common held-out test split. The operator registers the exact trained pipelines and reviews/releases each through the existing model service. Model bytes, raw CSVs and credentials are never committed. The current default need not change.

## Reports and saved comparisons

Single estimates and comparison tables export CSV, JSON and a standalone printable HTML report. Open the latter and use **Print / Save as PDF**. Exports include the exact measurements, input profile, source model/version, probability, classification, display band, recorded cutoff and saved IDs/timestamps when available. They deliberately omit account identifiers, credentials, weights and source training records. CSV text is protected against spreadsheet formula injection and printable HTML escapes dynamic content. Reports are generated locally in the browser.

History lets the account select 2-4 records on the current page. Comparison/export is enabled only when the measurements match. Individual historical records can also be exported from Details. Older results may have no stored model family/cutoff; the report marks those values as unrecorded instead of inventing them.

The hospital federation page additionally exports a session summary with progress and aggregate evaluation, without one-time credentials, raw patient records or individual parameter vectors. Its progress bar distinguishes completed training rounds from final local evaluations. The numerical inspector correctly describes shared seeded neural initialization rather than claiming all neural weights start at zero.

## API and persistence

- `GET /api/v1/predictions/model-info`: safe released-model summaries for signed-in users.
- `POST /api/v1/predictions/compare`: `inputProfile`, 2-4 `modelIds`, and exact `features`.
- Existing single-estimate and batch endpoints resolve only released/default models and verify model identity/version before saving results.
- `ReleasedModels1796083200000` adds release status and marks only an existing default as initially released.
- `AssessmentReports1796083201000` adds nullable result provenance and comparison grouping fields. Existing history remains valid.

Use the normal migration ledger on fresh/staging databases. A legacy development database with existing tables but no initial ledger requires an explicit schema review/additive upgrade; do not fake historical migrations or bypass the initial migration's empty-database safety guard.

These functions support a research demonstration. They do not establish clinical validation, secure aggregation or differential privacy. Normal users do not gain administrator controls or access to another account's history/hospital training records.

## Personal CSV assessments and comparison chart

All authenticated users can open **CSV assessments** from Workspace or **Upload CSV** on New assessment. The bounded CSV/ZIP prediction endpoint uses only released models; it does not grant training, registry, hospital or administrator access. Existing size, schema, row-count, duplicate and archive validation remains enforced. Known labels are optional; unlabeled files cannot produce accuracy/recall/F1. Uploaded records are processed temporarily and are not saved to individual history.

The assessment comparison includes a common 0-100% horizontal chart of actual estimates. Missing responses are marked unavailable; bars are not accuracy scores. Exact versions and held-out scores remain in the table. Batch prediction CSVs quote filenames and neutralize spreadsheet formula prefixes.
