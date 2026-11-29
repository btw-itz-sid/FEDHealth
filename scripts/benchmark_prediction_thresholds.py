"""Compare fixed and development-tuned cutoffs on all three frozen PIMA splits.

No active models, database records or hospital-client protocols are changed.
The holdouts were evaluated historically, so this is a development benchmark,
not an untouched external validation study. Never select a seed from its result.
"""

import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend' / 'ml-service'))

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from app.config import PIMA_FEATURE_COLUMNS
from app.services.dataset_service import validate_dataset
from app.services.evaluation_service import make_evaluation_split
from app.services.optimization_service import select_prediction_pipeline
from app.services.training_service import compute_metrics, preprocess_pima


def main():
    source = ROOT / 'data' / 'diabetes.csv'
    frame = pd.read_csv(source)
    validation = validate_dataset(frame)
    if not validation.is_valid:
        raise ValueError(validation.errors)
    processed = preprocess_pima(frame)
    x = processed[PIMA_FEATURE_COLUMNS].to_numpy(dtype=float)
    y = processed.Outcome.to_numpy(dtype=int)
    results = []
    for seed in (7, 21, 42):
        split = make_evaluation_split(y, .2, seed)
        development = np.sort(np.r_[split.train, split.validation])
        pipeline, selection = select_prediction_pipeline(x[development], y[development], seed, objective='f1', tune_threshold=True)
        # Selection is now frozen. Test labels are used only to report both arms.
        probability = pipeline.predict_proba(x[split.test])[:, 1]
        baseline = compute_metrics(y[split.test], (probability >= .5).astype(int), probability)
        threshold = selection['decision_threshold']
        tuned = compute_metrics(y[split.test], (probability >= threshold).astype(int), probability)
        dummy = DummyClassifier(strategy='most_frequent').fit(x[development], y[development])
        majority_accuracy = float(np.mean(dummy.predict(x[split.test]) == y[split.test]))
        result = {'seed': seed, 'method': 'centralized_prediction_baseline',
                  'developmentSamples': len(development), 'testSamples': len(split.test),
                  'testIndicesSha256': split.manifest()['splits']['test']['indices_sha256'],
                  'majorityBaselineAccuracy': round(majority_accuracy, 6),
                  'estimator': selection['selected']['estimator'], 'decisionThreshold': threshold,
                  'fixedThresholdTest': baseline, 'developmentTunedTest': tuned,
                  'selection': selection}
        results.append(result)
        print(json.dumps({'seed': seed, 'threshold': threshold,
                          'fixed': {key: baseline[key] for key in ('accuracy', 'recall', 'f1_score')},
                          'tuned': {key: tuned[key] for key in ('accuracy', 'recall', 'f1_score')}}), flush=True)
    report = {'protocol': 'development_cv3_prediction_threshold_v4',
              'tuningEnabledByDefault': False,
              'deploymentDecision': 'Retain the existing fixed cutoff. Experimental tuning reduced mean accuracy and F1.',
              'datasetSha256': hashlib.sha256(source.read_bytes()).hexdigest(), 'datasetRows': len(frame),
              'objective': 'f1', 'seedsFrozenBeforeEvaluation': [7, 21, 42],
              'testUsedForThresholdSelection': False, 'historicallyEvaluatedHoldouts': True,
              'limitations': ['Repeated public benchmark holdouts, not fresh external validation.',
                              'Cross-validation scores are selection estimates after candidate and threshold search.',
                              'Centralized comparison is not the four-client network FedAvg model.',
                              'No deployed model was replaced. No greater-than-90-percent claim is established.'],
              'runs': results,
              'meanAcrossThreeRuns': {arm: {key: round(float(np.mean([row[arm][key] for row in results])), 6)
                                                    for key in ('accuracy', 'precision', 'recall', 'f1_score', 'roc_auc')}
                                     for arm in ('fixedThresholdTest', 'developmentTunedTest')}}
    output = ROOT / 'docs' / 'benchmarks' / 'prediction-threshold-multiseed.json'
    output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf8')
    print(json.dumps({'report': str(output), 'means': report['meanAcrossThreeRuns']}), flush=True)


if __name__ == '__main__':
    main()
