# Final local demo verification - 29 November 2026

## Latest independent-client flow
The latest local network rehearsal is recorded in [LOCAL_NETWORK_VERIFICATION.md](LOCAL_NETWORK_VERIFICATION.md). It uses four separate Python client processes and an HTTP coordinator. The older CSV simulation and offline evidence below are historical checks, not evidence of remote hospital deployments. Read the serving version from the current model registry.

## Historical four-file hospital demo (supersedes the 28 November active model)

The user confirmed that no real hospital files are available and authorized four public-data demo CSVs. This is a local hospital simulation, not four independently collected real hospital sources.

- Browser rehearsal: uploaded and validated `hospital_a_demo.csv` through `hospital_d_demo.csv`, selected each file explicitly in the four-hospital form, started training, inspected actual round evidence, activated the resulting model, and generated a synthetic assessment.
- Experiment: `4527c749-f4e5-4583-94f8-d035f4a23df0`, “Four hospital CSVs — guide rehearsal 29 Nov”.
- Each file has 192 distinct public PIMA records. Each hospital keeps its own 122 training / 31 validation / 39 test records; combined counts are 488 / 124 / 156. Overlapping measurements across files are rejected before training. Source fingerprints and split manifests are recorded.
- FedAvg: four clients, 20 rounds, five local epochs, learning rate 0.1, batch size 32, seed 42, per-hospital class balancing, no noise or tuning. Same starting weights each round; aggregation receives only deltas and training counts. Patient arrays are not accepted by the aggregation function.
- Preprocessing uses fixed educational constants, never pooled fitted statistics in this mode. Centers/fill values in feature order: `[0,100,70,20,100,25,0.5,40]`; scales: `[5,50,30,20,100,15,0.5,20]`. They are engineering demo choices, not clinical reference standards. Missing/invalid-zero measurements use those fixed fill values.
- Model: `fedavg_20261129_140657_9c14ba`, version `v1.0_20261129_140657`, now active for new assessments. Test accuracy 70.5128%, recall 75%, ROC-AUC 0.827321, F1 0.646154. This test set differs from the older single-CSV experiment: scores are not a controlled performance comparison.
- Browser evidence: Round 1 Glucose global weight `0.239297`; Round 2 starts there and produces `0.403130`. All nine parameters verify numerically. The complete aggregation payload contains client ID, count and nine deltas, never CSV rows.
- Built-in lower-risk synthetic example returned 8.8%, with the new model version shown on the result.
- Fresh checks: 49 API unit/schema/persistence, 7 isolated HTTP, 91 ML tests = **147 passed**. Frontend and API production builds passed. Windows sandbox temporary-file restrictions required running the full suites outside the sandbox; the completed runs passed.
- Generator: `backend/ml-service/.venv/Scripts/python scripts/prepare_hospital_demo.py`. Files and provenance: `tmp/four-hospital-demo/`. All four CSVs are already registered and validated in this local database.
- Recorded browser export: `artifacts/four-hospital-sources-2026-11-29.json` (gitignored). Verified backup: `tmp/four-hospital-backup-2026-11-29.zip`; open the extracted `OPEN-SAVED-EVIDENCE.html` for saved evidence without a server. The exporter checks the four source fingerprints, combined fingerprint, every round and ZIP checksums. This is not a complete database restore.

### Guide walkthrough (about 5 minutes)

1. Start `scripts/start-demo.cmd`; wait for READY. The live application needs internet for Neon.
2. Open Train model: four separate hospital CSVs are the default. Assign each matching A–D file. Explain that these are public-data demo partitions, not real hospitals.
3. For a live run, enter a new experiment name and Start training. Alternatively open the completed run above from Previous training runs.
4. The source table proves which file belongs to which hospital and how many records are held out. No repartitioning happens after assignment.
5. Open Round evidence. Show identical initial weights, four different local updates, `sum(n_k / N * delta_k)`, then Round 2’s shared starting model. Models learn from labeled records; models do not create patient data, and FedAvg averages model changes rather than patient measurements.
6. In Model registry, identify the active model and its Training details. New assessment → a synthetic sample → Generate research estimate → View saved assessment. Point out the matching model version.

Limits: all client training and evaluation run in the same Python process and uploaded CSVs are stored by the application. Fixed preprocessing removes pooled fitting but does not provide network isolation, secure aggregation, certified differential privacy or clinical validity. Public deployment is still pending. Do not describe this as real four-hospital deployment.

## Historical 28 November verification

Scope: final guide demonstration on Monday, 30 November. These checks establish local application behavior; public hosting is still unverified. Earlier November checks are historical and do not describe the current active model.

## Fresh automated checks

- 46 API unit/schema/persistence checks passed, including fresh PostgreSQL migrations, recovery-key consumption and file restoration.
- 7 isolated HTTP checks passed: cookie login, role rejection, foreign-origin/request verification, password-session invalidation, recovery replay rejection and frontend/API routing.
- 87 ML tests passed, including numerical FedAvg, dataset validation, split isolation, training and prediction. One existing Starlette/httpx deprecation warning remains.
- Total: **140 automated checks passed**. Both frontend and API production builds passed.
- The free-staging Linux Docker image built successfully in [GitHub Actions](https://github.com/btw-itz-sid/FEDHealth/actions/runs/46157046776). Isolated API checks, packaged Node/Python imports and frontend/launcher file checks passed there. Tested application source: `6c47d1ca8222e3f3d350b8806b7f4fd7daaee4a2`; this is not a Render deployment.

## Actual application rehearsal

The following was exercised through the local application's browser-facing `/api/v1` proxy, using the existing researcher test account and public PIMA data. This was an API rehearsal, not a new browser recording.

- Frontend, API, Neon and ML readiness succeeded.
- Cookie login/profile and validated 768-record dataset retrieval succeeded.
- Experiment: `0c76be8e-b3cd-4116-9a4e-f616d77c185f` (`Final guide rehearsal - four hospitals - 28 Nov 2026`).
- Method: FedAvg logistic regression, four IID simulated hospitals, 20 rounds, 5 local epochs, learning rate 0.1, batch size 32, seed 42, balanced classes, no added noise or automatic tuning.
- Split: 491 train / 123 validation / 154 final test records. Hospital training counts: 123 / 123 / 123 / 122.
- Reconstructed every parameter in every recorded round from client deltas and sample counts. Maximum floating-point error: `2.220446049250313e-16`.
- Registered and activated model `fedavg_20261128_075012_7b3c24`, version `v1.0_20261128_075012`.
- Final test accuracy: 73.3766%; recall: 70.3704%; ROC-AUC: 0.813519. This is one reproducible demonstration run, not independent evidence of clinical validity or generalization.
- Submitted the two built-in synthetic examples. Returned probabilities were 0.045023 and 0.942440. Both predictions used this exact FedAvg model ID, version and method.
- Signed out and signed in again; retrieved each assessment and verified its stored model and probability matched.
- After a later local service restart, the active FedAvg model and both earlier saved assessments were retrieved unchanged. A fresh synthetic assessment returned the same probability (0.045023) from the same model, confirming local pipeline availability and history persistence.
- Full local evidence is saved at `artifacts/final-rehearsal-2026-11-28.json` (gitignored; no live-user credentials included).

## Startup fixes verified

- ML startup now waits for an HTTP health response for up to 120 seconds instead of assuming a listening port within 30 seconds is sufficient.
- An unrelated application occupied port 3001. It was left running. The demo launcher selected port 3002 and configured Vite's proxy to match.
- `scripts/start-demo.cmd` is the normal local entry point. It reuses an existing FedHealth API, otherwise selects a free port in 3001-3010, and checks API/database/ML readiness before reporting success.
- Only this checkout's verified Vite process may be restarted when its proxy is stale. Vite uses a strict frontend port instead of silently moving away from 5173.
- Re-running the launcher succeeded with unchanged listener process IDs; no duplicate services or changes to the unrelated server occurred.
- The local application still needs internet for Neon. Starting the app ahead of the presentation is recommended; a cold start can take time on this machine.

## Guide walkthrough

1. Double-click `scripts/start-demo.cmd`; wait for `READY`, then open `http://127.0.0.1:5173/` and sign in to the research account.
2. Show the labeled dataset and its validation. Open the verified experiment above through Previous training runs, or use `/experiments/0c76be8e-b3cd-4116-9a4e-f616d77c185f`.
3. Show Hospital distribution, then Round evidence. Inspect round 1's shared starting parameter, four local deltas, sample-weighted change and updated global parameter. Round 2 begins with the previous global result.
4. Explain that models learn from supplied records; models do not collect the data. The averaging function receives parameter changes and counts, not patient rows.
5. Show the model version, make an assessment with a synthetic sample and retrieve it from history. Keep the FedAvg model active for this walkthrough; the separate Random Forest baseline is centralized.
6. If running a new experiment live, choose Federated hospital model, select the CSV, set Hospitals to 4 under Advanced settings, then start training. Saved evidence is explicitly labeled as saved when used as a fallback.

## Offline file backup

A local backup is generated at `tmp/demo-backup-2026-11-28.zip` and an extracted folder with the same name. Open `OPEN-SAVED-EVIDENCE.html` for all 20 recorded rounds without a server or external assets. Its heading explicitly says saved evidence, not live training.

The archive includes recorded aggregate evidence, the matching public CSV, model pipeline/metadata, a README and SHA-256 checksums. The CSV's training fingerprint was matched against the pipeline metadata; archive integrity and every checksum were verified. It excludes `.env`, credentials, account records and a database dump. This is a file/evidence backup; a complete database restore has not been rehearsed.

To export another verified run with the ML virtual environment:

```powershell
.\backend\ml-service\.venv\Scripts\python.exe .\scripts\export_demo_backup.py --evidence artifacts/final-rehearsal-2026-11-28.json --output tmp/a-new-backup-name
```

Existing backup paths are never overwritten. Keep a copy of the ZIP outside this machine before presenting.

## Remaining boundaries

- Clients are logical partitions of one public dataset in one Python process; preprocessing uses pooled training records. This is not four independently connected hospitals, secure aggregation or certified differential privacy.
- Predictions are research estimates with no established clinical validity.
- Queued jobs survive API restarts; interrupted running jobs fail explicitly. Only queued creator-owned jobs can be cancelled; changing status does not terminate running Python computation.
- The local profile uses filesystem artifacts. The free staging profile uses database-backed files and has isolated restoration tests, but real Render restart behavior remains a deployment acceptance check.
- Render account/sign-in is still unavailable. Public URL, HTTPS deployment, a full fresh-Neon hosted startup, hosted resource limits and a complete database restore remain unverified. The Linux image build and packaged runtime checks have passed in CI. Follow `FREE_STAGING.md` after account setup.
