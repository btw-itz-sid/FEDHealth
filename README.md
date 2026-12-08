# FedHealth

Federated learning for diabetes research. Four independent hospital clients train on local CSV files, send model updates to an authenticated coordinator, and receive a shared model through sample-weighted FedAvg.

[Live research demo](https://fedhealth-demo.onrender.com) · [Research results](docs/publication/final-20261206/README.md) · [Architecture](docs/architecture.md) · [Hospital client guide](docs/HOSPITAL_OPERATOR_QUICKSTART.md)

The free demo may take time to wake after inactivity. Predictions are research estimates, not clinically validated diagnoses.

## Application

- **Assessments:** choose a released model, enter its required measurements, compare compatible models, and export results.
- **CSV and ZIP predictions:** evaluate batches using the selected model's input schema.
- **Hospital federation:** four authenticated Python clients, local training, persistent communication rounds, and an aggregation inspector.
- **Model registry:** versioned candidates, evaluation provenance, administrator release review and activation.
- **Explainability:** SHAP contributions for the selected Iraqi neural model, mapped to clinical feature names.
- **Training simulations:** a separate workflow for centrally uploaded demonstration CSVs.

Personal accounts can make assessments and manage their history. Approved researchers work within their hospital's access boundaries; administrators manage hospitals, access and model releases.

## Selected neural model

| Property | Value |
|---|---|
| Dataset | Iraqi Dataset of Diabetes, 1,000 records |
| Protocol | `iraqi-research-mlp-fedavg-v2` |
| Input | 11 clinical fields, encoded into 61 coordinates |
| Network | 61 → 64 → 32 → 1; 6,081 parameters |
| Training | Four clients; 13 communication rounds; sample-weighted FedAvg |
| Evaluation | Frozen grouped holdout: 199 records in 151 groups |

The verified HTTP network checkpoint has the following held-out results:

| Accuracy | Precision | Recall | Positive F1 | Specificity | ROC-AUC |
|---:|---:|---:|---:|---:|---:|
| 94.47% | 97.58% | 95.83% | 96.70% | 87.10% | 98.37% |

Confusion matrix (rows = actual, columns = predicted; negative then positive): `[[27, 4], [7, 161]]`.

These are checkpoint results. Five-fold procedure results and the exported simulation checkpoint have separate evaluation scopes. PIMA and Kaggle profiles are also preserved separately. HbA1c may overlap with diagnostic label assignment; these measurements do not establish performance in new hospitals or superiority over unrelated studies.

The [research evidence index](docs/publication/final-20261206/README.md) contains matched comparisons, class-wise metrics, uncertainty, methodology, SHAP, DP experiment limitations and reproducibility instructions. Large figures, PDFs and optional mock uploads are kept outside the current source tree; the index links their preserved archive. Research metrics remain unchanged.

## Architecture

```mermaid
flowchart LR
  H[Four hospital clients: local CSV and neural training] -->|parameter updates and sample counts| A[NestJS coordinator]
  A -->|shared global parameters| H
  A --> D[(PostgreSQL: sessions, rounds and registry)]
  A --> M[FastAPI: model persistence and inference]
  W[React web application] --> A
  M --> R[Versioned assessments and explanations]
```

Raw rows stay on each client during independent federation. The coordinator sees individual updates; secure aggregation and end-to-end differential privacy are not established. Browser training simulations upload CSVs centrally and are labeled separately.

| Directory | Purpose |
|---|---|
| `frontend/` | React, TypeScript and Vite web application |
| `backend/api/` | NestJS API, authentication, migrations and coordinator |
| `backend/ml-service/` | FastAPI, model serving, training and research implementations |
| `backend/hospital-client/` | Independent Python hospital client |
| `packages/shared-types/` | Shared TypeScript contracts |
| `data/` | Dataset source and schema instructions |
| `docs/publication/` | Verified publication evidence |
| `scripts/` | Local launch, client packaging and reproducibility tools |

## Run locally

Requires Node.js 22.12+, Python 3.12+ and a separate development PostgreSQL database. Keep secrets in local environment files.

```powershell
git clone https://github.com/btw-itz-sid/FEDHealth.git
cd FEDHealth
Copy-Item .env.example .env
Copy-Item backend/api/.env.example backend/api/.env
```

Configure the development database, JWT secret, ML service connection and allowed frontend origin in the environment files. Use the actual local browser origin, such as `http://127.0.0.1:5173`.

```powershell
python -m venv backend/ml-service/.venv
backend/ml-service/.venv/Scripts/python.exe -m pip install -r backend/ml-service/requirements.lock.txt
npm ci --prefix backend/api
npm ci --prefix frontend
```

For a new development database, apply migrations and seed an administrator using private `ADMIN_EMAIL` and `ADMIN_PASSWORD` environment variables:

```powershell
npm --prefix backend/api run migration:run
npm --prefix backend/api run seed
```

Start these in separate terminals:

```powershell
./scripts/start-backend.ps1
./scripts/start-frontend.ps1
```

Open `http://127.0.0.1:5173`. A fresh database has no trained models: follow the [hospital client guide](docs/HOSPITAL_OPERATOR_QUICKSTART.md), train a candidate, and review it before release. Dataset downloads and binary checkpoints are not bundled with the repository. See [dataset instructions](data/README.md) for the distinct schemas.

## Verification and deployment

```powershell
npm --prefix backend/api test -- --runInBand
backend/ml-service/.venv/Scripts/python.exe -m pytest backend/ml-service/tests -q
npm --prefix backend/api run build
npm --prefix frontend run build
```

Database integration tests require an isolated test database. The [Linux CI workflow](.github/workflows/staging-image.yml) provisions PostgreSQL and checks API isolation, ML tests and the Docker image. Regression tests are maintained with the application; temporary test outputs and local run logs are excluded.

Use the [Render staging guide](docs/FREE_STAGING.md) or [deployment guide](docs/DEPLOYMENT.md). Verify a database backup before migrations, and review deployment and model activation separately. The [release record](docs/releases/final-20261206.md) identifies the verified runtime and rollback scope.
