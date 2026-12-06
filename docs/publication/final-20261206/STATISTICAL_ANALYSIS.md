# Conditional uncertainty and comparisons

Primary test:199 records in151 dependent patient/profile groups,31 minority records. All1,000 paired bootstrap replicates resample whole held-out groups with replacement using seed81821; all methods use the SAME bootstrap draws. Report95% percentile intervals. Rows per replicate may differ because groups vary in size. Samples without both classes are rejected for AUC computation.

| HTTP metric | 95% lower | 95% upper |
| --- | --- | --- |
| accuracy | 90.34% | 97.84% |
| precision | 94.16% | 100.00% |
| recall | 91.89% | 98.85% |
| specificity | 68.74% | 100.00% |
| positive_f1 | 94.15% | 98.71% |
| minority_f1 | 66.67% | 93.51% |
| macro_f1 | 80.69% | 96.02% |
| balanced_accuracy | 81.94% | 98.27% |
| roc_auc | 96.45% | 99.62% |
| average_precision | 99.33% | 99.93% |

HTTP minus centralized accuracy difference95% CI is[-1.105,3.826] percentage points. It crosses zero; do not claim a statistically established accuracy advantage. See COMPLETE_RESULTS.json for paired differences for every metric and other comparators. Group bootstrap accounts for dependent test records but not the full uncertainty of model selection, historical test reuse, hospital transport or external populations. No confirmatory p-value or multiplicity-adjusted superiority test is claimed.

Three fixed seeds are summarized separately as means/sample SD in COMPLETE_RESULTS.json and figure12. Rankings can change with seed. The single selected HTTP checkpoint is not repeatedly retrained or counted as three seeds; primary IID reuses it. The other two IID seeds are separately trained simulations. Central/local/Non-IID have three fixed fits each. No best-seed selection.

DP intervals use the same whole-group resampling protocol, conditional on ONE noise realization per configuration. No uncertainty over private noise was estimated. The accuracy target97% remains unmet by the selected network. Historical five-fold OOF results combine out-of-fold predictions, while mean/SD across folds describes split sensitivity; neither is the same as a checkpoint's independent test score.

Definitions: sensitivity/recall=TP/(TP+FN); specificity=TN/(TN+FP);positive F1=2TP/(2TP+FP+FN);minority F1=2TN/(2TN+FP+FN);macro F1=mean of both F1s;balanced accuracy=(recall+specificity)/2. ROC-AUC uses continuous probability; PR-AUC is average precision, with separately labeled trapezoidal area where present. Undefined quantities are null where the serving interface lacks a valid denominator.
