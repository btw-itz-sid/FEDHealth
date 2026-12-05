# Algorithm benchmark — FedAvg, FedProx and federated neural network

Generated 30 November 2026. Protocol: `algorithm_benchmark_v1`. These are public-data research estimates, not clinical results.

Historical five-client study. The separate fixed four-client, five-seed study and
paper evidence package are documented in [PAPER_EVIDENCE.md](PAPER_EVIDENCE.md).
Do not pool these protocols. The JSON's PIMA section is present, but its overall
`complete=false` flag is retained because the clinical algorithm extension is absent.

Machine-readable sources:

- [algorithm-benchmark-v1.json](benchmarks/algorithm-benchmark-v1.json)
- [algorithm-benchmark-v1-pima.csv](benchmarks/algorithm-benchmark-v1-pima.csv)
- [assessment-comparison-v1.json](benchmarks/assessment-comparison-v1.json)

## What was compared

| Method | Description |
|---|---|
| Centralized logistic regression | Pooled training baseline |
| Centralized network | Same one-hidden-layer network trained on pooled data |
| Local only | Each simulated hospital trains alone; metrics averaged |
| FedAvg logistic regression | Sample-weighted FedAvg |
| FedProx logistic regression | FedAvg aggregation + proximal term μ in local SGD |
| Federated network (FedAvg) | One-hidden-layer tanh network; flat weight vector averaged |
| Federated network (FedProx) | Same network with proximal term |

PIMA setup: seeds 7, 21, 42; 5 clients; 491 / 123 / 154 train / validation / test per seed; distributions IID and Dirichlet α ∈ {1.0, 0.5, 0.1}. Hyperparameters and decision cutoffs were chosen on **validation only**. The tables report the selected configurations. Audit correction: training services computed candidate test metrics internally even though configuration ranking used validation metrics only; do not claim a literal single test computation. Local-only retained a fixed cutoff and a smaller search grid, so its comparison with tuned alternatives is qualified.

## PIMA results (mean ± sample SD over three seeds)

Best federated mean F1 and recall on every distribution come from the **federated neural network**. FedProx is competitive with FedAvg on logistic regression under label skew (α = 0.5).

### IID

| Method | Accuracy | Recall | F1 | ROC-AUC |
|---|---:|---:|---:|---:|
| Centralized LR | 0.7273 ± 0.0112 | 0.5926 | 0.6016 | — |
| Centralized NN | 0.7381 ± 0.0198 | 0.6420 | 0.6240 | — |
| Local only | 0.7294 ± 0.0160 | 0.5728 | 0.5943 | — |
| FedAvg LR | 0.7381 ± 0.0198 | 0.6235 | 0.6245 | — |
| **FedProx LR** | **0.7403 ± 0.0195** | **0.6481** | **0.6354** | — |
| **Federated NN (FedAvg)** | **0.7424 ± 0.0075** | **0.6975** | **0.6532** | — |
| Federated NN (FedProx) | 0.7424 ± 0.0075 | 0.6975 | 0.6532 | — |

### Non-IID Dirichlet α = 0.5 (primary heterogeneity setting)

| Method | Accuracy | Recall | F1 |
|---|---:|---:|---:|
| Local only | 0.6169 ± 0.0425 | 0.6185 | 0.4466 |
| FedAvg LR | 0.7208 ± 0.0065 | 0.6296 | 0.6084 |
| FedProx LR | 0.7273 ± 0.0172 | 0.6543 | 0.6266 |
| **Federated NN (FedAvg)** | **0.7381 ± 0.0099** | **0.7099** | **0.6528** |
| Federated NN (FedProx) | 0.7338 ± 0.0065 | 0.6975 | 0.6458 |

### Stronger skew α = 0.1

| Method | Accuracy | Recall | F1 |
|---|---:|---:|---:|
| Local only | 0.5853 ± 0.0622 | 0.5049 | 0.3594 |
| FedAvg LR | 0.7294 ± 0.0209 | 0.6543 | 0.6285 |
| FedProx LR | 0.7294 ± 0.0209 | 0.6543 | 0.6285 |
| **Federated NN (FedAvg)** | **0.7403 ± 0.0112** | **0.6728** | **0.6440** |

### Descriptive single-run extremes (not the primary comparison)

| Metric | Winner | Distribution | Seed | Value |
|---|---|---|---:|---:|
| Accuracy | Centralized NN | IID | 7 | 0.7597 |
| Recall | Federated NN (FedAvg) | Dirichlet 0.5 | 42 | **0.8148** |
| F1 | Federated NN (FedAvg) | Dirichlet 0.5 | 42 | **0.6929** |

Selected federated NN (seed 42, α = 0.5): 30 rounds, learning rate 0.05, balanced classes, 16 hidden units, validation-chosen cutoff 0.375. Confusion matrix on 154 test records: `[[71, 29], [10, 44]]` (TN, FP / FN, TP).

## Findings supported by these measurements

1. Collaboration helps under heterogeneity: FedAvg / FedProx / federated NN clearly beat local-only F1 when α ≤ 0.5.
2. The federated network gives the best mean recall and F1 among federated methods on PIMA in this protocol.
3. FedProx matches or slightly improves logistic FedAvg under moderate skew; the proximal term does not harm IID performance here.
4. Accuracy alone is not enough: local-only can keep moderate accuracy while F1 collapses under strong skew.

## New assessment comparison (same fictional patients)

App demo samples through the three inactive candidate models saved from this benchmark (`docs/benchmarks/assessment-comparison-v1.json`):

| Sample | FedAvg LR | FedProx LR | Federated NN |
|---|---:|---:|---:|
| Higher-risk (Glucose 168, BMI 38, Age 50) | 85.5% High | 83.6% High | 91.1% High |
| Lower-risk (Glucose 89, BMI 24.2, Age 21) | 7.8% Low | 11.0% Low | 3.4% Low |

All three models agree on the binary decision for both samples. Probability differs; that is expected and is not evidence that any model is clinically correct.

Held-out scores of those saved artifacts (seed 42, Dirichlet α = 0.5):

| Model ID | Method | Accuracy | Recall | F1 | ROC-AUC |
|---|---|---:|---:|---:|---:|
| `fedavg_20261130_084325_bb34ac` | FedAvg LR | 0.7143 | 0.7037 | 0.6333 | 0.8024 |
| `fedprox_20261130_084326_427f16` | FedProx LR | 0.7208 | 0.6852 | 0.6325 | 0.7996 |
| `fedavg_nn_20261130_084329_c37692` | Federated NN | **0.7468** | **0.8148** | **0.6929** | **0.8102** |

## Reproduce

```powershell
# Full PIMA + Kaggle (long). Does not change the active serving model unless --save-models.
backend\ml-service\.venv\Scripts\python.exe scripts\run_algorithm_benchmark.py --save-models

# Offline assessment table only
backend\ml-service\.venv\Scripts\python.exe tmp\run_assessment_app_samples.py
```

## Limitations to state in the paper

1. Hospital clients are partitions inside one process (or four CSVs from one public source), not independent hospitals with secure aggregation.
2. PIMA is small and population-specific; three overlapping seeds are descriptive variability, not a confidence interval.
3. The Kaggle clinical profile is current-status classification with contemporaneous HbA1c and glucose; do not claim future-risk prediction.
4. Predictions are research estimates with no established clinical validity.

## Historical section status

- PIMA algorithm tables: **ready**
- Assessment side-by-side: **ready**
- Kaggle clinical algorithm extension: absent from this report; no completed results are available here. The separate deployed clinical reference is documented in `KAGGLE_CLINICAL_PROFILE.md`.
- App model picker / release controls: released on main and publicly verified; current serving/released model details are in `PUBLIC_RELEASE_VERIFICATION.md` and `USER_MODEL_COMPARISON.md`.
