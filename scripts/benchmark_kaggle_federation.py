"""Audit Kaggle v1 and select a four-hospital protocol on validation only.

Exactly one source, seed, deduplication policy and frozen search are used.
No raw data is redistributed, no existing PIMA model or DB is changed.
"""
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend/ml-service'))
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.metrics import average_precision_score, balanced_accuracy_score
from app.services.clinical_profile import FEATURES, TARGET, PARAMETERS, ClinicalEncoder, validate_features, validate_labeled, local_delta
from app.services.evaluation_service import make_evaluation_split
from app.services.aggregation_service import ClientUpdate, aggregate_updates
from app.services.training_service import compute_metrics

EXPECTED_SHA = 'f233fc470e904201f35310d061cb46ca0a6bc7ca5c3e428b769fb4f87f69929b'


def prepare():
    source = ROOT / 'data/kaggle_diabetes_prediction.csv'
    if hashlib.sha256(source.read_bytes()).hexdigest() != EXPECTED_SHA:
        raise ValueError('Source differs from the frozen Kaggle v1 experiment')
    raw = pd.read_csv(source)
    validate_features(raw[FEATURES])
    if not raw[TARGET].isin([0, 1]).all():
        raise ValueError('Invalid labels')
    grouped = raw.groupby(FEATURES, dropna=False)[TARGET].transform('nunique')
    conflicts = grouped.gt(1)
    # Drop every row in contradictory groups before deduplication/splitting.
    clean = raw.loc[~conflicts].drop_duplicates(subset=FEATURES).reset_index(drop=True)
    validate_labeled(clean)
    indices = np.arange(len(clean))
    first, second = train_test_split(indices, test_size=.5, random_state=42, stratify=clean[TARGET])
    hospitals = []
    for half in (first, second):
        a, b = train_test_split(half, test_size=.5, random_state=42, stratify=clean[TARGET].to_numpy()[half])
        hospitals.extend([clean.iloc[a].reset_index(drop=True), clean.iloc[b].reset_index(drop=True)])
    return source, raw, clean, hospitals, int(conflicts.sum())


def main():
    started = time.time()
    source, raw, clean, hospitals, conflicts = prepare()
    clients, sources = [], []
    for index, frame in enumerate(hospitals):
        x = ClinicalEncoder().fit_transform(frame[FEATURES])
        y = frame[TARGET].to_numpy(dtype=int)
        split = make_evaluation_split(y, .2, 42)
        clients.append((x, y, split))
        sources.append({'hospital': f'Hospital {"ABCD"[index]} (public-data simulation)', 'records': len(frame), 'split': split.manifest()})
    vx = np.concatenate([x[split.validation] for x, y, split in clients])
    vy = np.concatenate([y[split.validation] for x, y, split in clients])
    candidates = []
    best = None
    # Frozen before any holdout evaluation. Model selection uses validation.
    for learning_rate in (.02, .05):
        for balanced in (False, True):
            parameters = np.zeros(len(PARAMETERS))
            for round_number in range(1, 41):
                updates = [ClientUpdate(index, len(split.train), np.array(local_delta(parameters, x, y, split.train,
                           round_number, index, learning_rate=learning_rate, balanced=balanced)))
                           for index, (x, y, split) in enumerate(clients)]
                parameters, trace = aggregate_updates(parameters, updates, PARAMETERS, round_number=round_number)
                if round_number not in (10, 20, 40):
                    continue
                probability = 1 / (1 + np.exp(-np.clip(vx @ parameters[:-1] + parameters[-1], -35, 35)))
                for threshold in (.35, .5, .65):
                    metrics = compute_metrics(vy, (probability >= threshold).astype(int), probability)
                    config = {'learningRate': learning_rate, 'balanceClasses': balanced, 'numRounds': round_number,
                              'decisionThreshold': threshold, 'localEpochs': 5, 'batchSize': 256}
                    row = {'configuration': config, 'validationMetrics': metrics}
                    candidates.append(row)
                    eligible = metrics['accuracy'] >= .90 and metrics['recall'] >= .70
                    rank = (eligible, metrics['f1_score'], metrics['accuracy'], -round_number)
                    if best is None or rank > best[0]:
                        best = rank, parameters.copy(), row
                print(json.dumps({'stage': 'validation', 'learningRate': learning_rate, 'balanced': balanced,
                                  'round': round_number, 'candidates': len(candidates)}), flush=True)
    # Freeze the chosen configuration before reading any local test rows.
    _, parameters, selected = best
    test_counts = np.zeros(4, dtype=int)
    all_labels, all_probabilities = [], []
    for x, y, split in clients:
        probability = 1 / (1 + np.exp(-np.clip(x[split.test] @ parameters[:-1] + parameters[-1], -35, 35)))
        prediction = (probability >= selected['configuration']['decisionThreshold']).astype(int)
        test_counts += np.bincount(2 * y[split.test] + prediction, minlength=4)
        all_labels.extend(y[split.test].tolist())
        all_probabilities.extend(probability.tolist())
    labels, probabilities = np.array(all_labels), np.array(all_probabilities)
    predictions = probabilities >= selected['configuration']['decisionThreshold']
    metrics = compute_metrics(labels, predictions, probabilities)
    metrics['balanced_accuracy'] = float(balanced_accuracy_score(labels, predictions))
    metrics['average_precision'] = float(average_precision_score(labels, probabilities))
    majority = compute_metrics(labels, np.zeros(len(labels), dtype=int))
    report = {'source': json.loads(source.with_suffix('.json').read_text()),
              'audit': {'rawRows': len(raw), 'rawPositive': int(raw[TARGET].sum()), 'exactDuplicateRows': int(raw.duplicated().sum()),
                        'conflictingFeatureRowsRemoved': conflicts, 'uniqueNonconflictingRows': len(clean),
                        'positiveAfterCleaning': int(clean[TARGET].sum()), 'missingCells': int(raw.isna().sum().sum())},
              'protocol': 'clinical-poly-logreg-v1', 'seed': 42, 'parameterOrder': PARAMETERS,
              'selectedOn': 'hospital_local_validation_only', 'testUsedForSelection': False,
              'hospitalSources': sources, 'selected': selected, 'candidates': candidates,
              'test': {'samples': len(labels), 'positiveSamples': int(labels.sum()), 'metrics': metrics,
                       'majorityNegativeBaseline': majority, 'aggregateConfusionCounts': test_counts.tolist()},
              'limitations': ['Public Kaggle current-status classification with contemporaneous HbA1c and glucose.',
                              'Collection sites, labeling process and independent clinical provenance are not verified.',
                              'Four disjoint partitions of one source, not four real hospitals.',
                              'Benchmark runs in process; authenticated HTTP deployment requires separate rehearsal.',
                              'ROC-AUC and average precision are offline benchmark diagnostics; network clients send confusion counts only.',
                              'High negative prevalence makes a majority baseline essential. No clinical validity is established.'],
              'durationSeconds': round(time.time() - started, 2)}
    output = ROOT / 'docs/benchmarks/kaggle-four-hospital-v1.json'
    output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf8')
    (ROOT / 'tmp/kaggle-selected-parameters.json').write_text(json.dumps({'parameters': parameters.tolist(), 'selected': selected}, indent=2))
    print(json.dumps({'report': str(output), 'audit': report['audit'], 'selected': selected['configuration'],
                      'test': report['test'], 'durationSeconds': report['durationSeconds']}), flush=True)


if __name__ == '__main__':
    main()
