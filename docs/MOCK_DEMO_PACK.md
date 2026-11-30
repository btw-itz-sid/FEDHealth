# Six synthetic demonstration scenarios

Generate locally from the repository root:

```powershell
backend/ml-service/.venv/Scripts/python.exe scripts/generate_mock_demo_pack.py
```

The script creates `output/FedHealth_6_Mock_Demo_Sets.zip` and the unpacked `output/mock-demo-pack/` directory. It makes no network requests, reads no patient/Kaggle rows or saved models, and never uploads its outputs. The 78 CSV files and 12 CSV-only ZIP archives are deterministic synthetic fixtures, with seeds, hashes and per-hospital split counts in `MANIFEST.json`. There are 7,600 distinct generated records per profile; combined and features-only files intentionally represent the same underlying records as their four hospital files.

For a simple Training simulations demonstration, it also writes two clearly named selected copies under `output/training-simulation/`: `01_PIMA_Training_Balanced_MOCK.csv` (640 rows) and `02_PIMA_Training_Noisy_MOCK.csv` (1,280 rows). Upload either in Datasets, then choose **Federated hospital model > Split one dataset into simulated hospitals**. The default four-file mode requires four CSVs, so select the split option explicitly. These starters reuse their corresponding pack records and are not additional independent datasets.

## Six scenarios

| Scenario | Records per profile | Demonstration |
| --- | ---: | --- |
| Balanced quick | 640 | Equal hospitals and balanced labels |
| Negative majority | 2,000 | 10% positive labels; accuracy vs majority baseline |
| Positive majority | 960 | 65% positive labels |
| Unequal hospital sizes | 1,440 | 160 / 240 / 400 / 640 records and different FedAvg sample weights |
| Hospital label skew | 1,280 | Different class shares in four equal-sized hospitals |
| Noisy overlap | 1,280 | Strong feature overlap; inspect errors rather than guarantee a score |

These class/measurement relationships are arbitrary simulation assumptions, not medical rules. Do not report synthetic fixture scores as clinical model accuracy or independent external validation. The generator does not optimize the examples against an existing model.

## Existing saved-model tests

Open **Test saved model** (`/batch-test`) as an administrator or hospital-assigned researcher. The active model and input profile are displayed before file selection. Clinical models use `clinical_saved_model` files; PIMA models use `pima_training` files.

- **One CSV:** select a labeled `*_combined_MOCK.csv`. All uploaded records are evaluated; no train/test split or fitting occurs.
- **Grouped CSVs in a ZIP:** select the matching `*_four_hospitals_UPLOAD.zip`. Each member becomes a group. The page shows per-file predictions/metrics and a combined confusion-count result, rather than averaging percentages.
- **Predictions only:** select `*_features_only_MOCK.csv`. Without known labels the app does not invent accuracy, recall or F1.
- Download the per-row prediction CSV or complete JSON report. Model ID/version is attached to the response. The saved model and its decision cutoff remain fixed.

The endpoint uses only the currently approved active model; a stale requested model is rejected. CSV/ZIP rows are centrally processed temporarily and are not retained in dataset storage or assessment history. A summary-only audit record records model/version, row count and group count. This upload workflow is separate from independent hospital clients, where raw CSVs remain local.

Limits: one 5 MB upload; ZIP 1-12 flat CSV members; 5 MB per member, 10 MB expanded total, at most 10,000 records. ZIPs reject paths, links, encryption, nonstandard compression, duplicate filenames and excessive compression. CSVs require exactly the selected model's feature schema and optionally its binary target. Duplicate feature records and mixed label availability are rejected. Undefined metric denominators return null, displayed as a dash.

## Fresh training: split and group

**PIMA split simulation:** upload `pima_training/*_combined_MOCK.csv` in Datasets. After validation, open Training simulations and choose **Split one dataset into simulated hospitals**.

**PIMA four-file simulation:** extract the PIMA upload ZIP or browse its `four_hospitals/` folder. Datasets accepts individual CSV files; upload A-D individually, then choose **Four separate hospital CSVs** and assign each matching file. Central storage here is a simulation and does not demonstrate a hospital privacy boundary.

**Clinical network training:** the four clinical CSVs also support the independent-client clinical protocol. Choose a clinical-profile session and connect one matching local CSV/key per hospital client. No coordinator CSV upload is involved.

The master delivery ZIP contains folders, text files and other ZIPs; extract it rather than uploading it. Only the per-scenario `*_UPLOAD.zip` files are direct batch-upload archives. Never combine the combined CSV and its four member CSVs as five groups, because they overlap.

`validation_only_EXPECT_ERRORS` contains six intentional invalid examples. A PIMA file without `Outcome` is invalid for training but intentionally valid for prediction-only batch testing. All data are mock; use no real patient identifiers.

The new batch page/API require this code release locally or after a separate deployment. Existing public URLs do not receive local edits automatically.
