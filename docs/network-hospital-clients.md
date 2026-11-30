# Independent hospital clients — research pilot

This branch adds a real HTTP client/coordinator path alongside the existing single-process CSV simulator. It is not a claim of deployment at real hospitals. Four clients on one laptop demonstrate process separation; four independent organizations require separate machines, operators and governance. Use public or synthetic data for this staging demo.

## Data flow

```mermaid
flowchart LR
  A[Hospital A · local CSV and SGD] -->|profile deltas + train count| S[Authenticated NestJS coordinator]
  B[Hospital B · local CSV and SGD] -->|profile deltas + train count| S
  C[Hospital C · local CSV and SGD] -->|profile deltas + train count| S
  D[Hospital D · local CSV and SGD] -->|profile deltas + train count| S
  S -->|next global parameters| A
  S -->|next global parameters| B
  S -->|next global parameters| C
  S -->|next global parameters| D
  S --> DB[(PostgreSQL · session and round evidence)]
  S -->|completed parameters, no CSV| M[FastAPI · candidate pipeline]
  M --> R[Registry · administrator review before activation]
```

All four start from the same untrained parameters. The PIMA profile has nine zeros (eight coefficients and a bias); the clinical profile has 19 (18 fixed encoded features and a bias). Models do not collect data from random models: the operator supplies an already labeled local CSV. PIMA uses `Outcome`; the separate clinical profile uses `diabetes`. Local SGD uses training rows to calculate a change to the starting parameters. The coordinator applies:

`next_global = current_global + Σ (local_train_count / total_train_count) × local_delta`

It waits for all four participants. Missing clients do not get invented updates or silently disappear from the denominator. The schedule is fixed before training and the held-out test split is not used to select rounds or parameters.

## Start a session

1. Apply the production-foundations and network-federation migrations after a verified backup/restore point. The network migration adds `federation_sessions`; it does not modify old experiments or activate a model.
2. Sign in as an administrator. In **Administration**, create four hospitals. Give researchers the appropriate hospital membership if they need to inspect their session.
3. Open **Hospital federation**. Choose four distinct hospitals, a session name, a shared input profile and 1–50 rounds. PIMA defaults to 20 rounds; the frozen clinical schedule uses 40. Create the session.
4. Save each hospital's one-time session credential privately. It expires six hours after creation. It cannot be retrieved later; cancel and recreate a session if a key is lost or disclosed. Do not put keys into Git, chat, screenshots or command history.
5. On each client machine, use Python 3.12+, install `backend/hospital-client/requirements.txt`, and run its agent with that machine's local CSV. The PIMA CSV needs exactly eight PIMA columns plus binary `Outcome`; the clinical schema is documented in [KAGGLE_CLINICAL_PROFILE.md](KAGGLE_CLINICAL_PROFILE.md). Both labels need at least 20 records. These clients support the two fixed research protocols, not arbitrary datasets or architectures. Windows operators can open `scripts/start-hospital-client.cmd`, browse one local CSV and enter that hospital's key without a terminal.

From the repository root, in each separate PowerShell terminal:

```powershell
python -m venv .client-venv
.client-venv\Scripts\python -m pip install -r backend/hospital-client/requirements.txt
$clientSecret = Read-Host 'Hospital session key' -AsSecureString
$env:FEDHEALTH_CLIENT_KEY = [Net.NetworkCredential]::new('', $clientSecret).Password
.client-venv\Scripts\python backend/hospital-client/agent.py --server https://fedhealth-demo.onrender.com --session SESSION_UUID --csv "C:\path\hospital_a_demo.csv"
Remove-Item Env:FEDHEALTH_CLIENT_KEY
```

Run the other three terminals with their own keys and CSVs. The public research release now supports these endpoints; see [PUBLIC_RELEASE_VERIFICATION.md](PUBLIC_RELEASE_VERIFICATION.md). Local development uses `--server http://127.0.0.1:3001`. HTTPS is mandatory elsewhere; TLS verification stays enabled and redirects are not followed. The key is sent in the Authorization header, never the URL. `Ctrl+C` stops that client; cancel the coordinator session to stop accepting updates from everyone.

The existing `scripts/prepare_hospital_demo.py` creates four disjoint CSVs under `tmp/four-hospital-demo` from the local public PIMA source. They are demo partitions of one public dataset, not independently collected hospital datasets. Run that preparation once, distribute only the corresponding CSV to each demo client, and retain its local provenance manifest. Cross-hospital overlap cannot be detected centrally without an additional privacy-preserving protocol; the operator must establish disjointness.

## What the page shows

- The current round, received update count, participating hospitals, reported training counts and final evaluation progress.
- Administrator round evidence: starting global parameters, each update, reported sample weights, weighted delta and resulting global parameters. The browser independently reconstructs the arithmetic.
- Researchers see only sessions containing their hospital, aggregate progress and their own reported counts/evaluation; other hospitals' parameter deltas are not returned to them.
- Final accuracy, recall and F1 from the sum of four locally evaluated confusion matrices. No patient labels/probabilities or patient rows reach the coordinator. No pooled ROC-AUC is calculated.
- **Register global model candidate** builds the matching sklearn inference pipeline with the selected protocol's fixed preprocessing and cutoff. PIMA uses fixed imputation/scaling; the clinical profile uses its fixed categorical/polynomial encoder. The global candidate starts inactive. Follow its registry evidence link and record an administrator release review before activation. Existing assessments preserve their original model versions.

## Protocol and failure behavior

Protocol `pima-logreg-fixed-v1` uses public centers/scales, zero-invalid handling, local class balancing from training labels only, seed 42, 5 local epochs, batch size 32, learning rate 0.1 and L2 update clipping at 5. The local stratified splits are 64% training, 16% reserved validation, 20% final test (rounding varies by source size). PIMA validation is reserved without tuning. The separate `clinical-poly-logreg-v1` uses a fixed shared categorical/polynomial encoder, batch size 256, learning rate 0.05, no balancing and cutoff 0.35; its configuration was selected using validation only. See its audited benchmark report. Neither protocol fits pooled preprocessing statistics in the coordinator.

The server hashes client credentials in PostgreSQL. Each key is scoped to one hospital in one expiring session, with no browser/admin privileges. Strict request DTOs reject unknown fields and enforce the session's exact nine- or 19-parameter length plus finite values and bounded counts/norms. Each update includes the round and starting-model hash. PostgreSQL row locks serialize submissions; status/task polling reads without writes or row locks. Identical retries are acknowledged; conflicting duplicates, stale rounds, mismatched starting models and changing training counts are rejected. State is committed after each accepted request. A client can restart with the same CSV/key during the access window; it retrieves the current task rather than replaying completed work.

The agent retries transient network errors with bounded backoff. A lost client leaves a session waiting; the administrator can cancel it. Cancellation takes effect on the next request, not by terminating remote Python computation. Expiry is enforced on every client request; displayed active-session expiry does not depend on a background scheduler. A server restart retains accepted rounds in PostgreSQL. An expired/cancelled session must be replaced, not silently resumed. Test evaluations are final, idempotent aggregate counts.

## Verification and remaining production work

`backend/api/test/federation.e2e-spec.ts` starts real HTTP controllers and four Python subprocesses, each with a different local CSV and credential. It tests weighted aggregation, concurrency, retry semantics, stale updates, expiry, cancellation, strict bodies and hospital permissions. Locally its transaction store is isolated in memory. CI sets `FEDERATION_TEST_DATABASE_URL` to a disposable loopback PostgreSQL `fedhealth_test` database to run the same tests with actual migrations and row locks. It must never point at a development or staging database. ML tests independently check held-out isolation and exact prediction parity between the client and the registered pipeline.

Before staging rollout, require branch CI success, verified backup/restore, administrator browser walkthrough, four public-data client rehearsal, candidate review/activation and restart/restore verification. This branch alone is not public deployment acceptance.

This pilot still trusts hospital operators: counts, labels, splits and datasets are client-controlled; no attestation or cross-client duplicate detection exists. Clipping is not differential privacy and does not prevent all model poisoning. The coordinator can read individual updates; secure aggregation and a privacy threat model remain required for real sensitive deployments. Operational monitoring, durable worker isolation/capacity, delivery-based identity recovery/MFA, external validation and an appropriate data-governance process remain separate production work. Free staging capacity is not an always-on service commitment.
