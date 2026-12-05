"""One bounded, validation-selected study. Never deploys or repeats a finished run."""
import os
for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ[key] = '1'
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / '.deps'), str(ROOT / 'tmp/optimization-deps'), str(HERE.parent)]
import json
import hashlib
from datetime import datetime, timezone
from concurrent.futures import ProcessPoolExecutor
import multiprocessing
import numpy as np
import pandas as pd
import joblib
from sklearn.model_selection import train_test_split, StratifiedGroupKFold
from sklearn.tree import export_text
from app.services.clinical_profile import FEATURES, validate_features
from app.services.clinical_optimization import TrainClinicalEncoder, binary_metrics
from app.services.deep_fedavg_research import initialize
from app.services.hard_example_fedavg_research import local_delta
from one_shot_models import HIDDEN, LABS, laboratory_histogram, fit_router, route, transform, predict, frontier

RUN = HERE / 'runs/final-one-shot-v1'
REPORT = ROOT / 'docs/benchmarks/clinical8-final-one-shot-v1.json'
PROTOCOL = REPORT.with_suffix('.protocol.json')


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, allow_nan=False), encoding='utf-8')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def local_summary(path):
    frame = pd.read_csv(path)
    return TrainClinicalEncoder.summary(frame[FEATURES]), laboratory_histogram(frame, frame.diabetes)


def client_round(path, bundle, round_number):
    # This process opens only its own hospital file. It returns updates/counts only.
    frame = pd.read_csv(path)
    p, overlap = route(bundle['router'], frame)
    x = transform(bundle['encoder'], frame.loc[overlap, FEATURES])
    y = frame.loc[overlap, 'diabetes'].to_numpy(int)
    weights = frame.loc[overlap, 'sample_weight'].to_numpy(float)
    delta, info = local_delta(bundle['theta'], x, y, weights, hidden=HIDDEN,
                             epochs=1, learning_rate=.001, batch_size=512,
                             seed=42 + round_number, l2=.0001)
    return delta, len(frame), {'pid': os.getpid(), 'local_rows': len(frame),
                              'specialist_rows': int(overlap.sum()), **info}


def main():
    if PROTOCOL.exists() or REPORT.exists():
        raise SystemExit('Run already started/completed. Do not repeat this bounded study.')
    RUN.mkdir(parents=True, exist_ok=True)
    protocol = dict(created_at=datetime.now(timezone.utc).isoformat(),
        candidates=['two_stage_lightgbm', 'two_stage_catboost', 'prior_residual_embeddings_no_repeat',
                    'two_stage_mlp', 'equal_probability_top_two', 'gated_neural_fedavg'],
        seed=42, preprocessing='train-only clinical lab hinges + six numeric interactions',
        router='depth3 weighted lab histogram tree; min leaf weight .008; smoothed purity .005/.995',
        weights='min(2.5, 1 + 2*(label - grouped 3fold train-only router OOF probability)^2), normalized',
        lightgbm=dict(n_estimators=600, learning_rate=.05, num_leaves=15, min_child_samples=200,
                      reg_lambda=3, n_jobs=2, random_state=42, verbosity=-1, metric='average_precision'),
        catboost=dict(iterations=500, depth=5, learning_rate=.04, l2_leaf_reg=5,
                      random_seed=42, thread_count=2, loss_function='Logloss', eval_metric='PRAUC',
                      verbose=False, allow_writing_files=False),
        mlp=dict(hidden=list(HIDDEN), max_epochs=30, patience=5, min_delta=.0002,
                 learning_rate=.001, batch_size=512, l2=.0001, optimizer='local Adam reset each epoch'),
        fedavg=dict(max_rounds=30, local_epochs=1, original_sample_count_weighting=True,
                    four_separate_processes=True, partition='non_iid fixed seed42'),
        promotion_gate='MLP AP >= .8809360297008222 + .002 and (P@85 >= .6045049764274489 + .01 or R@80 >= .76713338 + .005)',
        threshold='unique validation scores: joint feasibility first, otherwise max F1 with precision>=.8',
        checkpoint='validation AP, minimum improvement .0002, patience5; freeze before reused internal test',
        ensemble='equal mean of best two new eligible full-cohort validation AP models; no alpha tuning',
        privacy='public-data process simulation; summaries and updates unprotected, no secure aggregation or DP',
        source_code_sha256={p.name: sha(p) for p in [Path(__file__), HERE/'one_shot_models.py']})
    save(PROTOCOL, protocol)
    source = ROOT / 'Datasets/diabetes_prediction_dataset.csv'
    assert sha(source) == 'f233fc470e904201f35310d061cb46ca0a6bc7ca5c3e428b769fb4f87f69929b'
    raw = pd.read_csv(source)
    validate_features(raw[FEATURES]); assert len(raw) == 100000 and set(raw.diabetes) == {0, 1}
    frame = raw.drop_duplicates().reset_index(drop=True)
    groups = pd.util.hash_pandas_object(frame[FEATURES], index=False).to_numpy(dtype=np.uint64)
    table = pd.DataFrame({'group': groups, 'label': frame.diabetes}).groupby('group', sort=True).label.agg(['min', 'max'])
    strata = np.where(table['min'] != table['max'], 2, table['min'])
    dev, te = train_test_split(np.arange(len(table)), test_size=.2, random_state=20261204, stratify=strata)
    tr, va = train_test_split(dev, test_size=.2, random_state=20261205, stratify=strata[dev])
    expected = ['5ae1a711ef167b7e8c83e4c85a274dfc6ad205efd0aafb844ef2252e43067bb1',
                '0d34c3d8bd09e4788430bd45a4ed1a89c365a4abde0e8243b87a07d95efcd04b',
                '6105607d33c3f340f0dca0f5685794af33318ddda9a28b1c8c7ab59a50c03749']
    indices = {}
    for name, positions, digest in zip(['train', 'validation', 'test'], [tr, va, te], expected):
        idx = np.flatnonzero(np.isin(groups, table.index.to_numpy()[positions])).astype(np.int64)
        assert hashlib.sha256(idx.tobytes()).hexdigest() == digest
        indices[name] = idx
    train, val = [frame.iloc[indices[n]].reset_index(drop=True) for n in ['train', 'validation']]
    y, yv = train.diabetes.to_numpy(int), val.diabetes.to_numpy(int)
    oof = np.zeros(len(train))
    for ti, vi in StratifiedGroupKFold(3, shuffle=True, random_state=42).split(train, y, groups[indices['train']]):
        router = fit_router([laboratory_histogram(train.iloc[ti], y[ti])])
        oof[vi] = route(router, train.iloc[vi])[0]
    weights = np.minimum(2.5, 1 + 2 * (y - oof)**2); weights /= weights.mean()
    router = fit_router([laboratory_histogram(train, y)])
    encoder = TrainClinicalEncoder('lab_hinges').fit(train[FEATURES])
    _, mask = route(router, train); _, vm = route(router, val)
    x, xv = transform(encoder, train[FEATURES]), transform(encoder, val[FEATURES])
    diagnostic = dict(train_rows=len(train), overlap_rows=int(mask.sum()),
        overlap_positive=int(y[mask].sum()), separated_rows=int((~mask).sum()),
        separated_errors=int(((route(router, train)[0][~mask] >= .5) != y[~mask]).sum()),
        oof_metrics=binary_metrics(y, oof, .5), router=export_text(router, feature_names=LABS),
        note='Training-only routing evidence; overlapping positives retained, not an irreducible error bound.')
    results = dict(complete=False, dataset=dict(source=str(source.relative_to(ROOT)), sha256=sha(source),
        raw_rows=len(raw), unique_rows=len(frame), conflict_groups=int((strata == 2).sum()),
        split={n: dict(rows=len(idx), index_sha256=hashlib.sha256(idx.tobytes()).hexdigest()) for n, idx in indices.items()}),
        training_diagnostic=diagnostic, validation={}, skipped={}, auxiliary_router_fits=4,
        new_model_fits=0, ensemble_configurations=0, test_cohort='reused internal evaluation; not external validation')
    save(REPORT, results)
    print(json.dumps({'training_diagnostic': diagnostic}), flush=True)
    bundles, scores = {}, {}

    def admit(name, bundle, extra=None):
        p = predict(bundle, val[FEATURES]); f = frontier(yv, p)
        results['validation'][name] = {**f, **(extra or {})}
        bundles[name], scores[name] = bundle, p
        joblib.dump(bundle, RUN / (name + '.joblib'))
        np.savez_compressed(RUN / (name + '-validation.npz'), y=yv, p=p)
        save(REPORT, results)
        print(json.dumps({'candidate': name, **f}), flush=True)

    import lightgbm as lgb
    model = lgb.LGBMClassifier(**protocol['lightgbm'])
    model.fit(x[mask], y[mask], sample_weight=weights[mask], eval_set=[(xv[vm], yv[vm])],
              eval_metric='average_precision', callbacks=[lgb.early_stopping(30, first_metric_only=True, verbose=False)])
    results['new_model_fits'] += 1
    admit('two_stage_lightgbm', dict(kind='tree', router=router, encoder=encoder, model=model),
          dict(best_iteration=int(model.best_iteration_)))
    from catboost import CatBoostClassifier
    model = CatBoostClassifier(**protocol['catboost'])
    model.fit(x[mask], y[mask], sample_weight=weights[mask], eval_set=(xv[vm], yv[vm]),
              early_stopping_rounds=40)
    results['new_model_fits'] += 1
    admit('two_stage_catboost', dict(kind='tree', router=router, encoder=encoder, model=model),
          dict(best_iteration=int(model.best_iteration_)))
    results['skipped']['residual_embeddings'] = dict(reason='Already completed in plateau study; checkpoint deleted by user. No repeat.',
        historical_validation_ap=.8890498128866102, historical_max_f1=.808979246)
    bundle = dict(kind='mlp', router=router, encoder=encoder, theta=initialize(x.shape[1], HIDDEN, 42))
    best, best_ap, stale, history = None, -1., 0, []
    for epoch in range(1, 31):
        delta, _ = local_delta(bundle['theta'], x[mask], y[mask], weights[mask], hidden=HIDDEN,
            epochs=1, learning_rate=.001, batch_size=512, seed=42+epoch, l2=.0001)
        bundle['theta'] += delta
        f = frontier(yv, predict(bundle, val[FEATURES])); ap = f['selected']['average_precision']
        history.append(dict(epoch=epoch, average_precision=ap))
        if ap > best_ap + .0002:
            best_ap, stale, best = ap, 0, {**bundle, 'theta': bundle['theta'].copy()}
        else: stale += 1
        print(json.dumps({'mlp_epoch': epoch, 'validation_ap': ap, 'stale': stale}), flush=True)
        if stale >= 5: break
    results['new_model_fits'] += 1
    admit('two_stage_mlp', best, dict(history=history))
    top = sorted(scores, key=lambda n: results['validation'][n]['selected']['average_precision'], reverse=True)[:2]
    results['ensemble_configurations'] = 1
    admit('equal_probability_top_two', dict(kind='ensemble', members=[bundles[n] for n in top]), dict(members=top))
    neural = results['validation']['two_stage_mlp']
    promote = neural['selected']['average_precision'] >= .8829360297008222 and (
        neural['precision_at_recall85'] >= .6145049764274489 or neural['recall_at_precision80'] >= .77213338)
    if promote:
        # Public dataset split is experimental provisioning, not patient collection.
        rng = np.random.default_rng(42); clients = [[] for _ in range(4)]
        for label, proportions in [(0, [.4, .3, .2, .1]), (1, [.05, .15, .3, .5])]:
            rows = rng.permutation(np.flatnonzero(y == label))
            edges = np.r_[0, np.floor(np.cumsum(proportions)*len(rows)).astype(int)]; edges[-1] = len(rows)
            for i in range(4): clients[i].extend(rows[edges[i]:edges[i+1]].tolist())
        paths = []
        for i, rows in enumerate(clients):
            local = train.iloc[rows].copy(); local['sample_weight'] = weights[rows]
            path = RUN / f'local-hospital-{i+1}.csv'; local.to_csv(path, index=False); paths.append(str(path))
        with ProcessPoolExecutor(max_workers=4, mp_context=multiprocessing.get_context('spawn')) as pool:
            summaries = list(pool.map(local_summary, paths))
            enc = TrainClinicalEncoder('lab_hinges').fit_summaries([s[0] for s in summaries])
            rt = fit_router([s[1] for s in summaries])
            fed = dict(kind='mlp', router=rt, encoder=enc, theta=initialize(x.shape[1], HIDDEN, 42))
            best_fed, ap_best, stale, history = None, -1., 0, []
            for r in range(1, 31):
                updates = [f.result() for f in [pool.submit(client_round, path, fed, r) for path in paths]]
                count = sum(n for _, n, _ in updates)
                fed['theta'] += sum(delta*n/count for delta, n, _ in updates)
                f = frontier(yv, predict(fed, val[FEATURES])); ap = f['selected']['average_precision']
                history.append(dict(round=r, average_precision=ap, clients=[info for _, _, info in updates]))
                if ap > ap_best + .0002 or f['joint_feasible']:
                    ap_best, stale, best_fed = ap, 0, {**fed, 'theta': fed['theta'].copy()}
                else: stale += 1
                print(json.dumps({'fedavg_round': r, 'validation_ap': ap, 'stale': stale}), flush=True)
                if f['joint_feasible'] or stale >= 5: break
        results['new_model_fits'] += 1
        admit('two_stage_neural_fedavg', best_fed, dict(history=history,
            privacy='Process-isolated public dataset demo. TRAIN-only weights provisioned centrally; summaries unprotected. Not clinical multi-site validation.'))
    else:
        results['skipped']['neural_fedavg'] = dict(reason='New compatible MLP failed predeclared validation frontier improvement gate.', promoted=False)
    # Freeze every cutoff and selected model before opening the historical TEST features.
    winner = max(scores, key=lambda n: (results['validation'][n]['joint_feasible'],
        results['validation'][n]['selected']['f1'], results['validation'][n]['selected']['average_precision']))
    freeze = dict(selected_benchmark=winner, cutoffs={n: f['selected']['threshold'] for n, f in results['validation'].items()},
        artifacts={n: sha(RUN/(n+'.joblib')) for n in bundles}, timestamp=datetime.now(timezone.utc).isoformat())
    save(RUN/'test-freeze.json', freeze)
    test = frame.iloc[indices['test']]
    results['test'] = {}
    for name, bundle in bundles.items():
        p = predict(bundle, test[FEATURES]); cutoff = freeze['cutoffs'][name]
        results['test'][name] = binary_metrics(test.diabetes.to_numpy(int), p, cutoff)
        np.savez_compressed(RUN/(name+'-test.npz'), y=test.diabetes.to_numpy(int), p=p, threshold=cutoff)
    results.update(complete=True, selected_benchmark=winner, freeze_sha256=sha(RUN/'test-freeze.json'),
        joint_federated_validation_target_achieved=results['validation'].get('two_stage_neural_fedavg', {}).get('joint_feasible', False),
        prior_checkpoint_available=False, production_modified=False,
        stop_reason='All six slots resolved: new fits, previous completed residual, ensemble, and gated federation; no further cycle.')
    save(REPORT, results)
    print(json.dumps({'complete': True, 'report': str(REPORT), 'test': results['test']}), flush=True)


if __name__ == '__main__':
    main()
