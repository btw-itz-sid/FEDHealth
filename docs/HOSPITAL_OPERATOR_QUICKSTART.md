# FedHealth hospital operator quickstart

This client trains on your machine and sends compatible model updates and sample counts to the coordinator. The CSV stays on your machine. The research pilot supports four hospital clients; it has not been clinically validated or deployed at independent hospitals.

## 1. Prepare this machine

Use Python 3.12 or later. On Windows, enable Python's PATH option during installation. Extract the entire `FedHealth-Hospital-Client.zip` into a folder you can write to. Do not run files from inside the ZIP.

Double-click `SETUP_CLIENT.cmd` once. It creates `.client-venv` inside the extracted folder and downloads the declared Python dependencies from the configured package index. No administrator privileges, Node.js, PostgreSQL, frontend build or full repository are needed. Internet access is needed for dependency installation and later for the coordinator.

If PowerShell execution is restricted by your organization, use its approved script execution policy or use the Python commands below. The launcher does not bypass an organizational policy.

On macOS/Linux, from the extracted directory:

```sh
python3 -m venv .client-venv
.client-venv/bin/python -m pip install -r backend/hospital-client/requirements.txt
```

## 2. Receive your invitation

The coordinator administrator creates four distinct hospitals, then opens **Hospital federation**, selects those hospitals and a shared input profile, and creates a session. Obtain these details through your approved private channel:

- Coordinator HTTPS origin, for example `https://fedhealth-demo.onrender.com`.
- Session UUID.
- The key assigned to **your hospital**. Each key starts with `fhc_`; do not share it with another participant.
- The selected input profile and fixed number of rounds.

Keys expire six hours after session creation and are revealed only once. A lost/expired key requires a new session. Never put a key into chat, screenshots, Git, a CSV, a command argument or a saved batch file.

Use four separate machines/operators for the independent-client workflow. Four processes on one laptop demonstrate the HTTP protocol but do not establish deployment across four independent organizations.

## 3. Choose the correct local CSV

Every client in a session must use the same schema. Do not mix these three profiles:

| Profile | Exact CSV columns |
|---|---|
| PIMA | `Pregnancies,Glucose,BloodPressure,SkinThickness,Insulin,BMI,DiabetesPedigreeFunction,Age,Outcome` |
| Clinical | `gender,age,hypertension,heart_disease,smoking_history,bmi,HbA1c_level,blood_glucose_level,diabetes` |
| Iraqi neural | `Gender,AGE,Urea,Cr,HbA1c,Chol,TG,HDL,LDL,VLDL,BMI,ID,No_Pation,CLASS` |

The label is binary `0`/`1`; both classes need at least 20 records. Maximum 100,000 records per file. Duplicate/conflicting feature records are rejected by this client instead of silently removed. Resolve provenance/label problems with the data owner; never delete difficult cases to manufacture better metrics. Use disjoint public or fictional records for this pilot. Do not upload patient files into the web training simulation when demonstrating local hospital federation.

Clinical categories are `Female`, `Male`, `Other`; smoking values are `No Info`, `never`, `former`, `current`, `not current`, `ever`. Clinical numeric fields must be present and valid. HbA1c/glucose describe current measurements; this model does not forecast future diabetes.

The Iraqi profile normalizes whitespace/case in `Gender` and `CLASS`; `Gender` must be F/M and `CLASS` must be Y/N/P. Y is positive; N/P are grouped as “not currently classified diabetic,” not asserted healthy. `ID` and `No_Pation` are used only for local grouping and never enter the neural network. Related patient/profile rows stay together in the local train/validation/test split. The fixed shared encoder feeds an 11→32→16→1 ReLU network trained with local Adam/backprop; each round sends a clipped parameter delta and sample count. HbA1c may participate in source label assignment, so this is current-status research, not future-risk prediction.

There are two independent-client Iraqi protocols. `iraqi-mlp-fedavg-v1` retains the compact 929-parameter model. `iraqi-research-mlp-fedavg-v2` uses the exact saved public fold-0 development encoder: 11 raw fields plus 50 hinge features, then 61→64→32→1 layers (6,081 parameters). It freezes Adam at learning rate 0.003, batch size 32, two local epochs, L2 weight decay 0.0001, negative class weight 1.5, 13 rounds and cutoff 0.5. All clients verify the complete versioned protocol and use identical row-major layer/bias ordering and shared initialization.

The v2 encoder is a public reference artifact fitted on the original fold-0 development records. Only the original outer fold-0 test groups are independent of that fit. Its network evaluation is separate from the five-fold research procedure and exported simulation checkpoint. This is not a method for privately estimating hospital-wide quantiles; new hospital populations need independent validation. Do not substitute the offline procedure's scores for a network session's measured results.

Run an optional **offline pre-check** in PowerShell from the extracted folder:

```powershell
.client-venv\Scripts\python.exe backend/hospital-client/agent.py --check-csv --profile clinical --csv "C:\hospital\clinical.csv"
```

Use `--profile pima` for PIMA files. This shows only train/validation/test counts and class balance. It makes no network requests, requires no key, does not train and does not change the CSV. `status: ready` means schema and split checks passed; it is not an accuracy guarantee.

For an Iraqi file, use `--profile iraqi`; the local check confirms group-aware splits and both labels in each split. Keep the four hospital CSVs separate.

## 4. Connect and train

On Windows double-click `START_CLIENT.cmd`. Enter the HTTPS origin and session ID, browse this hospital's CSV and paste its own key into the masked field. Choose **Connect & train**. The key stays in process memory and the launcher clears the input field after starting.

The coordinator shows progress when all four clients connect. Every round each client downloads the same global parameters, trains on its own training split and sends the parameter change plus its training count. The server computes:

`next_global = current_global + sum(n_k / sum(n_k) * delta_k)`

It waits for all four updates. Hospitals may have different record counts; the weights use those original training counts. Models share the same architecture and feature coordinates. The server does not average CSV rows or unrelated model architectures.

For a command-line connection in PowerShell:

```powershell
$hospitalKey = Read-Host 'Hospital session key' -AsSecureString
$env:FEDHEALTH_CLIENT_KEY = [Net.NetworkCredential]::new('', $hospitalKey).Password
try {
  .client-venv\Scripts\python.exe backend/hospital-client/agent.py --server https://fedhealth-demo.onrender.com --session SESSION_UUID --csv "C:\hospital\clinical.csv"
} finally {
  Remove-Item Env:FEDHEALTH_CLIENT_KEY -ErrorAction SilentlyContinue
}
```

On macOS/Linux use `.client-venv/bin/python` and provide `FEDHEALTH_CLIENT_KEY` through an approved masked environment-variable prompt. Do not put its value in shell history. HTTP is permitted only on loopback for local development; external connections require HTTPS.

## 5. Finish and check the shared result

The fixed local split is approximately 64% training, 16% reserved validation and 20% final test. Only training rows update the model. After the final round, each client evaluates the same final global model on its held-out test rows and sends four counts: TN, FP, FN, TP.

When all four evaluations arrive, the page shows combined accuracy, positive-class precision, recall, specificity, balanced accuracy, positive/negative F1 and confusion counts. These are client-reported counts. Pooled ROC-AUC cannot be reconstructed from four confusion matrices. Read recall/F1 alongside accuracy when classes are imbalanced.

The administrator selects **Register global model candidate**, opens its model-registry evidence, and records a review before releasing/activating it for assessments. Registration alone does not replace the current assessment model. The Iraqi candidate is a separate versioned MLP; PIMA and Kaggle retain their existing logistic protocols.

## 6. Handle interruptions

| Situation | Action |
|---|---|
| Waiting for updates | Check all four clients; one missing client keeps the round waiting. |
| Wrong CSV/profile | Run the offline pre-check with the session's profile; keep the original file unchanged. |
| Network/server interruption | The client retries transient failures with bounded backoff. If it exits, restart with the same CSV, session and key before expiry. |
| Lost/expired key | Ask the coordinator to cancel/recreate the session. Do not reuse a different hospital's key. |
| Stop a client | The coordinator retains accepted updates and waits. Cancel the session in the app if abandoning it. |
| App serving an older model | Inspect the registry's release/activation status; completed training is not automatic model publication. |

Keep the same file and row order for every restart. The coordinator checks a fixed training count but cannot attest that a client kept its data or labels unchanged. Do not change a file mid-session. Individual updates remain visible to the coordinator; this pilot provides neither secure aggregation nor certified differential privacy. Use public or fictional data until an appropriate privacy/governance process is implemented.

## Local verification commands (full repository only)

From `backend/api`, after building the API and frontend, run:

```powershell
node -r ts-node/register/transpile-only test/run-iraqi-stack.ts
```

It starts a NEW loopback PostgreSQL cluster, runs real migrations, starts NestJS and FastAPI, creates a session through the browser, and launches four Python processes with local CSVs and frozen local split manifests. It verifies every scalar aggregation, persistence, restart recovery, inactive candidate registration, and browser CSV/ZIP inference. No production connection URL is used. Outputs remain in the newly created `tmp/iraqi-real-stack-*` directory; services stop afterward. PostgreSQL binaries default to `tmp/tools/pgsql/bin` and may be supplied through `FEDHEALTH_TEST_PG_BIN`. Browser tests use the installed Edge browser and the bundled Playwright runtime (`FEDHEALTH_PLAYWRIGHT_DIR` can override its module directory).

For ordinary clients, use the API origin (local default `http://127.0.0.1:3001`) or the served app's origin. Vite's `5173` server proxies every `/api` route, including `/api/v1/federation-clients/*`, to `FEDHEALTH_API_PROXY_TARGET` (default `http://127.0.0.1:3001`). The isolated test uses separate ports and verifies this proxy directly. A frontend-only static server without that proxy cannot coordinate clients.

The optional `--split-manifest` argument is for a locally frozen evaluation: it includes row indices and a SHA-256 of its local CSV, stays on that client, and is checked for group-disjoint partitions. The frozen 13-round integration trains on 801 development rows and evaluates 199 outer fold-0 test rows. It performs no threshold selection or hyperparameter search. Standard hospital CSVs use the default local grouped splits instead and must be evaluated independently.

## Kit contents and verification

`MANIFEST.json` lists every bundled file and SHA-256 checksum. The bundle contains source, launchers and dependency declarations only: no CSVs, trained models, credentials, account database or research-results ZIP. An included manifest detects accidental file changes; it is not a digital signature or a proof of publisher identity. Obtain the kit through a trusted project channel.
