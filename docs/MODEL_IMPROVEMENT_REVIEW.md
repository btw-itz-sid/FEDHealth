# Model improvement review — 29 November 2026

This review concerns the original PIMA profile, where the greater-than-90% accuracy target was not achieved. Its four-process network FedAvg run reported 69.87% accuracy, 75.00% recall and 64.12% F1 on hospital-local held-out counts. This experiment did not retrain, replace or activate that model. A later [separate Kaggle clinical-demographic profile](KAGGLE_CLINICAL_PROFILE.md) uses different features and labels and has its own benchmark; its results are not a comparable PIMA improvement.

## Bounded threshold experiment

The separate centralized prediction baseline already compares logistic regression, SVC, Random Forest and histogram gradient boosting using development-only three-fold CV. This experiment kept those model candidates and the previously recorded random seeds 7, 21 and 42. After selecting a predictor by development CV F1, it obtained development out-of-fold probabilities by refitting the entire preprocessing/classifier pipeline inside each fold. A fixed grid of 25 cutoffs from 0.2 to 0.8 was searched for F1. The test labels were excluded from estimator selection and cutoff selection.

| Split seed | Fixed accuracy | Tuned accuracy | Fixed recall | Tuned recall | Fixed F1 | Tuned F1 |
|---|---:|---:|---:|---:|---:|---:|
| 7 | 77.92% | 75.97% | 72.22% | 74.07% | 69.64% | 68.38% |
| 21 | 81.17% | 78.57% | 72.22% | 64.81% | 72.90% | 67.96% |
| 42 | 75.97% | 75.97% | 77.78% | 81.48% | 69.42% | 70.40% |
| Mean of all three runs | 78.36% | 76.84% | 74.07% | 73.46% | 70.65% | 68.91% |

Decision: keep threshold tuning disabled by default. A gain in one split does not support replacing the existing default when the full comparison degrades. The experiment remains opt-in through the Python selector and the benchmark script. Artifact metadata and inference support an explicit cutoff consistently, with regression checks that exclude final test records from selection.

These are previously evaluated public PIMA holdouts, not fresh external validation. CV values used to select both the model and cutoff are selection estimates. Three repeated runs have overlapping records and are not three independent cohorts. The centralized baseline is a different training method from network FedAvg. Neither the best split nor the mean is evidence of clinical validity.

Reproduce from the project root using the ML service environment:

```powershell
& backend/ml-service/.venv/Scripts/python.exe scripts/benchmark_prediction_thresholds.py
```

The [machine-readable report](benchmarks/prediction-threshold-multiseed.json) records all runs, selected estimator settings, cutoff candidates, confusion matrices, majority-class baselines, split hashes and the source file checksum. The script writes only this benchmark report. It does not alter the active registry model or database.

## Data requirements for the next iteration

The current PIMA file contains 768 records. The [incoming archive audit](DATASET_AUDIT.md) found that one supplied archive duplicates this file, the large headerless synthetic file has 97.10% repeated rows, and the other archives use incompatible feature/target definitions. None is additional validated PIMA training data. The new 880-row mock pack tests application behavior and must not be used to claim improved real-data accuracy.

For the current eight-input model, obtain independently labeled records with the same feature definitions, units, population/collection context and target definition. Document source, license, missingness, identifiers used for deduplication and hospital membership. Group related records before splitting and reserve a new external cohort for a final evaluation after the development protocol is frozen. Keep identifiers out of model inputs and use only data authorized for research.

For a separate, larger survey model, [UCI CDC Diabetes Health Indicators](https://archive.ics.uci.edu/dataset/891/cdc+diabetes+health+indicators) lists 253,680 records and 21 features. This changes the feature contract and target/population context, so it requires a separate model family, preprocessing and input form. It is not extra PIMA rows and does not guarantee 90% accuracy.

Changing a cutoff can trade recall against precision. See [scikit-learn's threshold guidance](https://scikit-learn.org/stable/modules/classification_threshold.html). Preprocessing, model selection and threshold selection must stay inside development data, following [scikit-learn's leakage guidance](https://scikit-learn.org/stable/common_pitfalls.html). Report accuracy, positive-class recall, precision, F1, class support and a confusion matrix together.
