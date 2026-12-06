# Verified FedHealth research evidence - 6 December 2026

This is evidence for a research prototype, not the paper itself or a claim of clinical validity. The selected network remains 61 ->64 ->32 ->1 (6,081 parameters), four independent Python hospital clients and13 sample-weighted communication rounds. No accuracy search or new dataset was used in this phase.

## Primary matched comparison

| Method | Accuracy | Precision | Recall | Positive F1 | N/P F1 | Balanced acc. | ROC-AUC |
| --- | --- | --- | --- | --- | --- | --- | --- |
| selected_http | 94.47% | 97.58% | 95.83% | 96.70% | 83.08% | 91.47% | 98.37% |
| iid_fedavg | 94.47% | 97.58% | 95.83% | 96.70% | 83.08% | 91.47% | 98.37% |
| centralized | 93.47% | 98.14% | 94.05% | 96.05% | 81.16% | 92.19% | 98.35% |
| local_only | 92.96% | 98.12% | 93.45% | 95.73% | 80.00% | 91.89% | 97.16% |
| non_iid_fedavg | 94.97% | 95.93% | 98.21% | 97.06% | 82.76% | 87.82% | 98.00% |

All rows above use the same frozen public outer fold0 (199 records). IID seed20261205 and selected_http refer to the SAME checkpoint, not two independent successes. Centralized and local-only use the fixed same neural update kernel and26 epochs; they are not optimized state-of-the-art centralized baselines. Non-IID improves positive recall but reduces specificity (77.42% versus87.10% IID). No universal superiority conclusion is supported.

## Distinct evidence scopes

- Historical five-fold grouped selected procedure: 94.40% accuracy; 96.65% positive F1. This is not a single checkpoint.
- Exported fold0 checkpoint: 93.97% accuracy; 96.41% positive F1;801 development/199 test. Not a full-development refit.
- Actual HTTP network: 94.47% accuracy;96.70% F1;confusion matrix [[27, 4], [7, 161]]. A separately trained network checkpoint.
- This final phase added three DP noise-utility experiments. All predicted every held-out record positive at the frozen0.5 cutoff. They are negative utility results and are not assessment replacements.

Machine-readable tables include all13 matched method/seed rows, three DP rows, six historical ablation rows and the exported checkpoint. Metrics are fractions, not percentages. Blank CSV cells/null JSON values mean unavailable, not zero. PR-AUC uses average precision; separately named trapezoidal area is included where calculated. Do not pool different scopes into a single ranked leaderboard.

Start with MODEL_METHODOLOGY.md, DATASET_AND_PREPROCESSING.md, COMPLETE_RESULTS.csv, DIFFERENTIAL_PRIVACY_RESULTS.md and LIMITATIONS.md. Figures1-14 are the previously checked publication figures, unchanged. Additional pages show DP, architecture and actual local application screenshots. Historical PIMA/Kaggle artifacts remain local and are indexed separately rather than mixed into Iraqi comparisons.
