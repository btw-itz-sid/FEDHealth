# FedHealth architecture

## Web application and services

React provides personal assessments, batch predictions, hospital federation, research results and model administration. Requests go through the NestJS `/api/v1` API. FastAPI handles compatible model artifacts, prediction and explanation. PostgreSQL persists users, hospital membership, datasets, sessions, communication rounds, registry entries and assessments.

The local Vite server proxies `/api` to NestJS on port 3001. Hospital clients can use the direct coordinator origin `http://127.0.0.1:3001`; the public deployment serves the frontend and API from one HTTPS origin. The ML service is private in deployment.

## Independent hospital federation

1. An authorized operator creates a session with four distinct hospitals and one versioned input/model profile.
2. Each hospital client authenticates with its session credential and validates its own local CSV.
3. All clients obtain identical preprocessing, parameter ordering and initial global weights.
4. Each process performs local forward propagation and backpropagation on its training partition.
5. Clients send parameter deltas and training sample counts. The coordinator persists round evidence and computes `next_global = current_global + sum(n_k * delta_k) / sum(n_k)`.
6. Updated global weights are distributed for the next round. Local held-out evaluation is distinct from training.
7. The completed global model is registered as an inactive candidate. An administrator reviews and releases it before activation.

The selected `iraqi-research-mlp-fedavg-v2` protocol encodes 11 clinical fields into 61 coordinates and uses a 61→64→32→1 network with 6,081 parameters. It runs 13 rounds with two local epochs, Adam learning rate 0.003, batch size 32 and threshold 0.5. The compact Iraqi v1, PIMA and Kaggle profiles remain distinct and cannot share evaluation claims or incompatible parameters.

The frozen encoder was fitted on public development records. This does not establish private preprocessing across real hospitals. Raw CSV rows remain local during this workflow, but individual model updates are visible to the coordinator. No secure aggregation or end-to-end privacy guarantee is claimed.

## Assessments and research evidence

The registry ties each artifact to its schema, protocol, threshold and evaluation provenance. Personal assessments accept schema-specific inputs and save the model version with the result. CSV/ZIP batch predictions use the same inference path. SHAP explains the selected neural checkpoint's output using training reference samples; contributions are not causal medical conclusions.

The selected HTTP checkpoint's frozen holdout contains 199 records in 151 groups. Its 94.47% accuracy and 96.70% positive F1 are separate from the five-fold procedure and exported simulation checkpoint. See the unchanged [model methodology](publication/final-20261206/MODEL_METHODOLOGY.md), [complete results](publication/final-20261206/COMPLETE_RESULTS.json) and [limitations](publication/final-20261206/LIMITATIONS.md).

## Separate CSV simulation

Browser-uploaded datasets are stored centrally and used by the simulation/training service. This workflow is useful for controlled experiments but is distinct from independent hospital clients. The interface labels these training simulations separately.

## Persistence and access

Hospital membership and record ownership are checked server-side. Personal users access their own assessments; researchers are scoped to their hospital; administrators manage releases and access. Authentication uses JWT sessions and bcrypt password hashes, with secrets supplied through environment variables.

The single-instance Render deployment restores stored dataset/model artifacts from PostgreSQL on startup. Deployment, migration and backup procedures are documented in the [staging guide](FREE_STAGING.md) and [release record](releases/final-20261206.md). This research deployment is not evidence of sustained production capacity or clinical validation.

For client installation, credentials and supported schemas, follow the [hospital operator guide](HOSPITAL_OPERATOR_QUICKSTART.md).
