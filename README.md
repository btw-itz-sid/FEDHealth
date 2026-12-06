<div align="center">

# 🏥 FedHealth

### Federated Learning for Diabetes Research

A full-stack research application with four independent hospital clients and a persistent FedAvg coordinator, alongside a separately labelled CSV training simulator. Clients train on local CSVs and send parameter updates and sample counts. Use public or fictional records for the research demo.

[Open the public research demo](https://fedhealth-demo.onrender.com) · [Deployment verification](docs/PUBLIC_RELEASE_VERIFICATION.md). Free hosting can take a minute to wake after inactivity.

[![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![React](https://img.shields.io/badge/React-18.3-61DAFB?logo=react&logoColor=white)](https://react.dev/)
[![NestJS](https://img.shields.io/badge/NestJS-11-E0234E?logo=nestjs&logoColor=white)](https://nestjs.com/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Python_3.12-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/Neon_PostgreSQL-Serverless-4169E1?logo=postgresql&logoColor=white)](https://neon.tech/)

</div>

---

## Final Iraqi neural research and publication evidence

The versioned `iraqi-research-mlp-fedavg-v2` protocol uses 11 clinical fields, a frozen 61-coordinate encoder, a **61→64→32→1** neural network (6,081 parameters) and 13 communication rounds. Four independent Python clients train locally and the coordinator aggregates sample-weighted model updates. Existing PIMA and Kaggle profiles remain separate.

The actual HTTP network checkpoint achieved **94.47% accuracy, 95.83% recall and 96.70% positive-class F1** on its frozen 199-record grouped holdout. Its confusion matrix is `[[27,4],[7,161]]`. These results are distinct from the five-fold procedure and the exported simulation fold checkpoint. HbA1c may overlap with diagnostic label assignment; the experiment does not establish clinical validity or superiority over unrelated studies.

- [Complete publication package: methodology, metrics, uncertainty, DP/SHAP results and figures](docs/publication/final-20261206/README.md)
- [Reproducibility instructions](docs/publication/final-20261206/REPRODUCIBILITY_GUIDE.md) and [hospital operator guide](docs/HOSPITAL_OPERATOR_QUICKSTART.md)
- [Current release verification and approval boundary](docs/releases/final-20261206.md)

The publication package excludes raw clinical records, private SHAP backgrounds and binary checkpoints. DP noise experiments remain research evidence with stated limitations, not verified end-to-end privacy guarantees. After separate owner approval on 6 December 2026, the hash-verified Iraqi checkpoint was imported, released and activated in the public demo as `iraqi-network-61-fc6e1a60c1e1`. Its prediction and SHAP outputs were checked against the saved pipeline using fictional inputs, including CSV/ZIP inference and restart recovery. All 14 previous production models remain preserved; their historical metrics are separate.

## 📖 What is FedHealth?

FedHealth is a research platform built for a final-year engineering project. It demonstrates **Federated Learning (FL)** for diabetes research. In the independent-client workflow, raw CSV rows remain on each client machine. The coordinator can see individual updates, so the project does not provide a complete privacy guarantee.

### The Problem
Hospitals may have different datasets and data-sharing restrictions. The project explores how they can collaborate through model updates while retaining raw records locally.

### The Solution — Federated Learning
Each hospital trains from the same starting model and sends **parameter changes and training counts** to a central aggregator. The aggregator combines them using **sample-weighted FedAvg** and sends updated global parameters back. Each client evaluates its own held-out records and sends confusion counts. See the [client architecture](docs/network-hospital-clients.md) for the exact protocols.

```mermaid
flowchart LR
  A[Hospital A: local CSV and trainer] -->|deltas and training count| S[Authenticated FedAvg coordinator]
  B[Hospital B: local CSV and trainer] -->|deltas and training count| S
  C[Hospital C: local CSV and trainer] -->|deltas and training count| S
  D[Hospital D: local CSV and trainer] -->|deltas and training count| S
  S -->|next shared parameters| A
  S -->|next shared parameters| B
  S -->|next shared parameters| C
  S -->|next shared parameters| D
  S --> DB[(Neon: rounds and aggregate evaluation)]
  S --> R[Candidate model: administrator release review]
  R --> P[Versioned research assessments]
```

> **Implementation scope**: Hospital federation uses four independent Python clients, authenticated HTTP and shared fixed preprocessing constants. Training simulations run inside one ML service and store uploaded CSVs. The legacy single-CSV simulator fits preprocessing on pooled training records; separate-hospital mode uses fixed constants. Secure aggregation and clinical validation are not implemented. See the [actual local verification](docs/LOCAL_NETWORK_VERIFICATION.md) for tested scope.

### Mock files for a fresh clone

[examples/mock-hospitals](examples/mock-hospitals) contains four entirely fictional training CSVs (160, 200, 240 and 280 records), plus a separate deliberately invalid CSV for a missing-Outcome validation example. Follow [START_HERE.txt](examples/mock-hospitals/START_HERE.txt) for client connection and browser-simulation instructions. These files test application behavior and do not establish real-patient performance. Source checksums and local verification details are included in the folder.

The [PIMA model improvement review](docs/MODEL_IMPROVEMENT_REVIEW.md) records the three-split threshold experiment. Tuning did not improve mean accuracy or F1 and remains disabled by default for that profile. The separate [Kaggle clinical-demographic profile](docs/KAGGLE_CLINICAL_PROFILE.md) achieved 95.93% accuracy, 68.97% positive-class recall and 74.76% F1 in its reference held-out benchmark. It uses different features and current-status labels, so its scores cannot be presented as a PIMA or future-risk improvement. The source has a 91.25% negative-majority test baseline and no independently established clinical validity.

---

## 🏗️ System Architecture

```
┌──────────────────┐     ┌──────────────────┐     ┌──────────────────┐
│   React Web App  │────▶│   NestJS API     │────▶│   ML Service     │
│   (Vite + TS +   │     │   (REST + JWT)   │     │   (FastAPI +     │
│    Tailwind)     │     │                  │     │    scikit-learn) │
│   :5173          │     │   :3001          │     │   :8000          │
└──────────────────┘     └───────┬──────────┘     └───────┬──────────┘
                                 │                        │
                          ┌──────▼──────────┐     ┌───────▼──────────┐
                          │ Neon PostgreSQL  │     │ FL Simulator     │
                          │ (users, exps,   │     │ (FedAvg, noise,  │
                          │  predictions)   │     │  partitioning)   │
                          └─────────────────┘     └──────────────────┘
```

| Component | Tech Stack | Purpose |
|-----------|-----------|---------|
| **Frontend** | React 18, TypeScript, Tailwind CSS 4, Recharts, Vite | Interactive dashboard with architecture diagram, experiment management, risk assessment |
| **API** | NestJS, TypeORM, JWT, bcrypt, Helmet | REST API with auth, role-based access, audit logging |
| **ML Service** | Python 3.12, FastAPI, scikit-learn, NumPy | Federated training simulation, model serving, predictions |
| **Database** | Neon PostgreSQL (serverless) | Users, experiments, predictions, datasets, audit logs |

---

## 📂 Project Structure

```
FedHealth/
├── frontend/                    # React web app
│   └── src/
│       ├── app/                 # App.tsx — routing
│       ├── components/          # Shared UI components
│       │   ├── ArchitectureDiagram.tsx   # Interactive FL architecture visual
│       │   ├── QuickStartGuide.tsx       # Step-by-step demo walkthrough
│       │   └── layout/                  # Dashboard sidebar + header
│       ├── features/            # Page-level features
│       │   ├── overview/        # Dashboard with architecture + stats
│       │   ├── datasets/        # Upload & validate CSV datasets
│       │   ├── experiments/     # Create, run, view FL experiments
│       │   ├── compare/         # Side-by-side method comparison
│       │   ├── assess/          # Patient risk assessment form
│       │   ├── models/          # Model registry
│       │   ├── history/         # Patient prediction history
│       │   ├── auth/            # Login / Register
│       │   ├── admin/           # User management (admin only)
│       │   └── profile/         # User profile
│       ├── contexts/            # Auth context provider
│       ├── lib/                 # API client, formatters, PIMA config
│       └── styles/              # Design system (index.css)
│
├── backend/
│   ├── api/                     # NestJS backend API
│   │   └── src/
│   │       ├── modules/         # Auth, Users, Datasets, Experiments, Models, Predictions, Audit
│   │       └── database/        # TypeORM entities & migrations
│   │
│   ├── ml-service/              # Python ML service (FastAPI)
│   │   └── app/
│   │       ├── services/
│   │       │   ├── federated_service.py   # FedAvg + DP simulation
│   │       │   ├── training_service.py    # Centralized baseline
│   │       │   ├── prediction_service.py  # Model inference
│   │       │   └── dataset_service.py     # CSV validation
│   │       ├── routers/         # API endpoints
│   │       └── schemas/         # Pydantic models
│   │
│   └── federated-learning/      # Standalone experiment scripts
│       ├── simulation.py        # FL simulation (IID / Non-IID)
│       ├── differential_privacy.py  # DP mechanisms
│       └── run_experiment.py    # CLI experiment runner
│
├── packages/shared-types/       # Shared TypeScript type definitions
├── data/                        # Dataset instructions (CSVs gitignored)
├── docs/                        # Additional documentation
└── scripts/                     # Start scripts + demo setup
```

---

## 🚀 Quick Start

### Prerequisites
- **Node.js** 22.12+ / npm 9+
- **Python** 3.12+
- **Neon PostgreSQL** database (free tier: [neon.tech](https://neon.tech))

### 1. Clone and Configure

```bash
git clone https://github.com/btw-itz-sid/FEDHealth.git
cd FedHealth
```

Copy the environment file and fill in your credentials:
```bash
# Root level
cp .env.example .env

# API backend
cp backend/api/.env.example backend/api/.env
# Edit backend/api/.env → set DATABASE_URL and JWT_SECRET
```

### 2. Download Dataset

```bash
curl -o data/diabetes.csv https://raw.githubusercontent.com/plotly/datasets/master/diabetes.csv
```

Or download manually from [Kaggle](https://www.kaggle.com/datasets/uciml/pima-indians-diabetes-database) and place at `data/diabetes.csv`.

### 3. Install Dependencies (one time)

```bash
# ML Service — Python virtual environment
cd backend/ml-service
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# API — Node.js
cd ../api
npm install
# Create the admin after migrations using ADMIN_EMAIL / ADMIN_PASSWORD; see below.

# Frontend — React app
cd ../../frontend
npm install
```

### 4. Start the Platform (two terminals)

```powershell
# Terminal 1 — Backend (API on :3001 + ML on :8000)
powershell -ExecutionPolicy Bypass -File scripts\start-backend.ps1

# Terminal 2 — Frontend (Web app on :5173)
powershell -ExecutionPolicy Bypass -File scripts\start-frontend.ps1
```

Or double-click: `scripts\start-backend.cmd` and `scripts\start-frontend.cmd`.

### 5. Open the App

| URL | Description |
|-----|-------------|
| http://localhost:5173 | Web application |
| http://localhost:3001/api/docs | Swagger API documentation |

### Account setup

Public registration creates a personal account. For a new database, run the initial migration and create one administrator using server-side `ADMIN_EMAIL` / `ADMIN_PASSWORD` variables and `npm run seed`. The seed creates no default-password demo accounts. The administrator grants research access through Administration. Existing local accounts remain unchanged. See [deployment and staging steps](docs/DEPLOYMENT.md).

### November 20 architecture upgrade

The live application focuses on assessments, datasets, training and results. Presentation routes and contextual viva drawers are removed from normal navigation. Offline explanation material remains in `docs/VIVA_GUIDE.md` and `docs/architecture.md`. Recorded FedAvg payloads remain available inside completed experiment evidence.

The research entry point is **Hospital federation → Model registry review → Assessment**. Four independently run Python clients keep their CSVs local; see [client setup](docs/network-hospital-clients.md) and the [actual local verification](docs/LOCAL_NETWORK_VERIFICATION.md). Central CSV training remains separately labeled **Training simulations**; dataset/registry controls and detailed charts are under advanced disclosures. The [prediction improvement](docs/MODEL_IMPROVEMENT.md) adds development-only CV model selection and a separately labeled centralized Random Forest baseline (75.97% on the existing seed-42 holdout; 78.35% mean over three overlapping holdouts). These are historical baseline measurements; the model registry identifies the currently approved assessment model. The original FedAvg simulation remains separate from independent network-client sessions. These exploratory measurements do not establish clinical validity.

New experiments use protocol v2: **491 training / 123 validation / 154 final test** records at the default PIMA settings. Rounds use validation; final cards use test. Legacy results are preserved and comparison mismatches are flagged.

See [architecture](docs/architecture.md), [measured 54-run benchmark](docs/RESEARCH_NOTES.md), [application demo / Hinglish viva guide](docs/VIVA_GUIDE.md), [UI changes and checks](docs/UI_UX_REVAMP.md), and [incoming dataset audit](docs/DATASET_AUDIT.md). Run `backend\ml-service\.venv\Scripts\python scripts\run_research_benchmark.py` for a reproducible three-seed comparison without changing the active model.

### 6. Load Demo Experiments (optional)

Set `FEDHEALTH_RESEARCHER_EMAIL` and `FEDHEALTH_RESEARCHER_PASSWORD` to an approved account. With all services running, this uploads the dataset and runs the full 9-experiment benchmark suite:

```bash
backend\ml-service\.venv\Scripts\python scripts\demo_setup.py
```

---

## Application flow

- Personal accounts: Home, New assessment, My history and Account settings.
- Approved research accounts: choose a validated labeled CSV, select the training method, review its input summary, then start training. Results show the test metrics and saved evidence.
- Advanced tools: shared datasets and model registry. Administrators also manage account roles.
- Training cannot start without choosing its dataset. Queued jobs persist in PostgreSQL; only queued jobs can be cancelled. The active registered model supplies assessments.

The app uses HttpOnly cookie sessions, and a private service key is required between API and ML in production. Deploy with `compose.production.yml`, persistent volumes and a separate production Neon database. [Deployment instructions and remaining staging gates](docs/DEPLOYMENT.md).

## 🔬 Research Features

| Feature | Description |
|---------|-------------|
| **Centralized Baseline** | Standard logistic regression on pooled training data (comparison baseline) |
| **FedAvg (IID)** | Federated averaging with uniform data distribution across clients |
| **FedAvg (Non-IID)** | Federated averaging with Dirichlet label skew (α=0.5) — realistic |
| **Local-Only** | Each client trains independently, no collaboration (comparison baseline) |
| **Differential Privacy** | Per-client update clipping + Gaussian noise (ε = 0.5, 1, 5, 10) |
| **Compare View** | Side-by-side metrics, convergence curves, privacy–utility chart, auto findings |
| **Model Registry** | One active model serves all patient risk assessments |
| **Per-Round Metrics** | Accuracy, F1, ROC-AUC, log-loss tracked every FL communication round |
| **Confusion Matrices** | Visual TP/TN/FP/FN comparison across all training methods |
| **Communication Cost** | Tracks bytes exchanged between nodes and server per round |
| **CSV/JSON Export** | Export all experiment data for use in your research report |

---

## 🔒 Security & Privacy

| Feature | Implementation |
|---------|---------------|
| **Authentication** | JWT tokens with bcrypt password hashing |
| **Role-Based Access** | Patient, Researcher, Admin — scoped API endpoints |
| **Input Validation** | class-validator on all DTOs, Zod on frontend |
| **Rate Limiting** | @nestjs/throttler prevents abuse |
| **HTTP Security** | Helmet headers (XSS, HSTS, etc.) |
| **CORS Whitelist** | Only allowed origins |
| **Audit Logging** | All security-relevant events logged |
| **Ownership Scoping** | Patients only see their own predictions |
| **Noise experiment** | Optional seeded clipping and Gaussian noise; not certified DP |
| **Aggregation contract** | Hospital federation receives updates/counts over authenticated HTTP; CSV simulation remains a separate mode |

---

## 📊 Dataset

**PIMA Indians Diabetes Dataset** — 768 samples, 8 features, binary outcome (diabetes yes/no).

| Feature | Description | Unit |
|---------|-------------|------|
| Pregnancies | Number of times pregnant | count |
| Glucose | Plasma glucose concentration (2h OGTT) | mg/dL |
| BloodPressure | Diastolic blood pressure | mm Hg |
| SkinThickness | Triceps skin fold thickness | mm |
| Insulin | 2-hour serum insulin | μU/mL |
| BMI | Body mass index | kg/m² |
| DiabetesPedigreeFunction | Family history score | 0–2.42 |
| Age | Age in years | years |

Source: [UCI ML Repository](https://archive.ics.uci.edu/ml/datasets/pima+indians+diabetes) / [Kaggle](https://www.kaggle.com/datasets/uciml/pima-indians-diabetes-database)

---

## 🛠️ Tech Stack Summary

| Layer | Technologies |
|-------|-------------|
| **Frontend** | React 18, TypeScript, Tailwind CSS 4, Vite, Recharts, React Router, React Hook Form, Zod |
| **Backend API** | NestJS 11, TypeORM, JWT (Passport), bcrypt, Helmet, class-validator, Swagger |
| **ML Service** | Python 3.12, FastAPI, scikit-learn, NumPy, pandas, joblib |
| **Database** | Neon PostgreSQL (serverless), TypeORM migrations |
| **DevOps** | PowerShell start scripts, npm workspaces |

---

## 📚 Key Research References

- McMahan et al. (2017) — *Communication-Efficient Learning of Deep Networks from Decentralized Data* (FedAvg)
- Hsu et al. (2019) — *Measuring the Effects of Non-Identical Data Distribution for Federated Visual Classification* (Dirichlet Non-IID)
- Abadi et al. (2016) — *Deep Learning with Differential Privacy* (DP-SGD)
- Rieke et al. (2020) — *The Future of Digital Health with Federated Learning* (FL in healthcare)

---

## ⚠️ Disclaimer

This is an **educational and research** platform built as a final-year engineering project. All predictions are **research estimates** and must **not** be used for clinical diagnosis. The model is trained on the PIMA Indians Diabetes dataset (adult women of Pima heritage) and may not generalize to other populations. Always consult a qualified healthcare professional for medical advice.

---

## 📝 License

This project is for educational purposes as part of a final-year engineering project.
