"""Verify saved evidence and inference without fitting any model."""
from run_final_one_shot import ROOT, HERE, RUN, REPORT, PROTOCOL, sha, save
import json
import numpy as np
import pandas as pd
import joblib
from sklearn.model_selection import train_test_split
from app.services.clinical_profile import FEATURES
from app.services.clinical_optimization import binary_metrics
from one_shot_models import frontier, predict


def main():
    result = json.loads(REPORT.read_text(encoding='utf-8'))
    protocol = json.loads(PROTOCOL.read_text(encoding='utf-8'))
    freeze = json.loads((RUN/'test-freeze.json').read_text(encoding='utf-8'))
    assert result['complete'] and result['freeze_sha256'] == sha(RUN/'test-freeze.json')
    for name, digest in protocol['source_code_sha256'].items():
        assert sha(HERE/name) == digest
    # Independent brute-force check of tie handling and the joint-selection policy.
    for seed in range(20):
        rng = np.random.default_rng(seed)
        y = np.r_[0, 1, rng.integers(0, 2, 98)]
        p = np.round(rng.random(len(y)), 1)
        rows = [binary_metrics(y, p, t) for t in np.unique(p)]
        feasible = [r for r in rows if r['accuracy'] >= .97 and r['precision'] >= .8
                    and r['recall'] >= .85 and r['f1'] >= .82 and r['roc_auc'] >= .97]
        eligible = feasible or [r for r in rows if r['precision'] >= .8] or rows
        best = max(eligible, key=lambda r: (r['f1'], r['recall'], r['accuracy'], r['threshold']))
        found = frontier(y, p)
        assert found['selected'] == best and found['joint_feasible'] == bool(feasible)
    # Include a feasible target case; randomized imbalanced cases seldom reach it.
    y = np.r_[np.zeros(90, int), np.ones(10, int)]
    assert frontier(y, y*.8+.1)['joint_feasible']
    source = ROOT/result['dataset']['source']
    assert sha(source) == result['dataset']['sha256']
    frame = pd.read_csv(source).drop_duplicates().reset_index(drop=True)
    group = pd.util.hash_pandas_object(frame[FEATURES], index=False).to_numpy(np.uint64)
    table = pd.DataFrame({'group': group, 'label': frame.diabetes}).groupby('group', sort=True).label.agg(['min', 'max'])
    strata = np.where(table['min'] != table['max'], 2, table['min'])
    _, positions = train_test_split(np.arange(len(table)), test_size=.2, random_state=20261204, stratify=strata)
    test = frame.iloc[np.flatnonzero(np.isin(group, table.index.to_numpy()[positions]))]
    checks = {}
    for name, digest in freeze['artifacts'].items():
        path = RUN/(name+'.joblib'); assert sha(path) == digest
        bundle = joblib.load(path)
        predictions = np.load(RUN/(name+'-test.npz'))
        replay = predict(bundle, test[FEATURES])
        assert np.array_equal(predictions['y'], test.diabetes.to_numpy(int))
        assert np.allclose(predictions['p'], replay, rtol=0, atol=1e-12)
        actual = binary_metrics(predictions['y'], replay, freeze['cutoffs'][name])
        for key, expected in result['test'][name].items():
            if isinstance(expected, float): assert np.isclose(actual[key], expected, rtol=0, atol=1e-12), (name, key)
            else: assert actual[key] == expected, (name, key)
        val = np.load(RUN/(name+'-validation.npz'))
        assert frontier(val['y'], val['p'])['selected']['threshold'] == freeze['cutoffs'][name]
        checks[name] = dict(model_reload=True, full_test_predictions_match=True,
                           metrics_and_confusion_matrix_match=True, validation_cutoff_reproduced=True)
    prior_path = ROOT/'docs/benchmarks/clinical8-plateau-break-v1-frozen-test.json'
    prior = json.loads(prior_path.read_text(encoding='utf-8'))
    baseline = next(e for e in prior['evaluations'] if e['name'] == 'previous_fedavg_non_iid_42')
    result['historical_fedavg_reference'] = dict(source=str(prior_path.relative_to(ROOT)),
        name=baseline['name'], metrics=baseline['operating_points']['max_f1'],
        status='Previously verified report only; checkpoint deleted by user and no matching copy found. Not replayed.',
        inference_artifact_available=False)
    result['decision'] = ('No global FedAvg improvement demonstrated. Do not replace production. '
        'Validation-selected two-stage CatBoost is a centralized benchmark only; '
        'the historical research reference cannot be restored from metrics alone.')
    result['verification'] = dict(exact_threshold_bruteforce_cases=21, artifacts=checks,
        source_and_protocol_hashes_match=True, new_training_runs_during_verification=0)
    save(REPORT, result)
    print(json.dumps(dict(verification=result['verification'], decision=result['decision']), indent=2))


if __name__ == '__main__':
    main()
