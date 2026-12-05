"""Frozen four-candidate nested-group-CV study; no automatic serving integration."""
import os
for key in ['OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS']:
    os.environ[key] = '1'
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT/'tmp/torch-research-deps'), str(HERE.parent)]
import json, hashlib, copy, time
from datetime import datetime, timezone
import numpy as np
import pandas as pd
import torch
import joblib
import sklearn
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.ensemble import HistGradientBoostingClassifier
from iraqi_research import FEATURES, TARGETS, load_data, IraqiResearchEncoder, metrics, achieved, rank, cutoff, portable

torch.set_num_threads(1)
torch.use_deterministic_algorithms(True)
RUN = HERE/'runs/iraqi-bounded-v1'
REPORT = ROOT/'docs/benchmarks/iraqi-bounded-v1.json'
PROTOCOL = ROOT/'docs/benchmarks/iraqi-bounded-v1.protocol.json'
SOURCE = ROOT/'Datasets/Dataset of Diabetes .csv'
BASE = dict(hidden=[32,16], lr=.003, batch=64, rounds=30, local_epochs=2,
            dropout=0., weight_decay=0., negative_weight=1., hinges=False)
CANDIDATES = {
    'compact_regularized': {**BASE, 'hidden':[16,8], 'rounds':40, 'dropout':.1, 'weight_decay':.001},
    'class_weighted': {**BASE, 'rounds':40, 'negative_weight':2.5, 'weight_decay':.0001},
    'fedavg_hinges': {**BASE, 'rounds':60, 'hidden':[64,32], 'batch':32, 'hinges':True,
                      'weight_decay':.0001, 'negative_weight':1.5},
}


def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False), encoding='utf-8')


def make_model(dim, cfg, seed):
    torch.manual_seed(seed)
    a,b = cfg['hidden']
    return torch.nn.Sequential(torch.nn.Linear(dim,a), torch.nn.ReLU(), torch.nn.Dropout(cfg['dropout']),
        torch.nn.Linear(a,b), torch.nn.ReLU(), torch.nn.Dropout(cfg['dropout']), torch.nn.Linear(b,1))


def clients_for(y, groups, seed):
    # Approximate IID synthetic hospitals; related records also stay in one client.
    return [test for _,test in StratifiedGroupKFold(4, shuffle=True, random_state=seed).split(y,y,groups)]


def train(frame, y, groups, cfg, include, seed, validation=None, tune=False, fixed_rounds=None):
    enc = IraqiResearchEncoder(include, cfg['hinges']).fit(frame)
    x = torch.from_numpy(enc.transform(frame)); labels = torch.from_numpy(y.astype(np.float32))
    clients = clients_for(y, groups, seed)
    model = make_model(x.shape[1], cfg, seed)
    states, history, best, stale = [], [], None, 0
    limit = fixed_rounds or cfg['rounds']
    if validation is not None:
        vx = torch.from_numpy(enc.transform(validation[0])); vy = validation[1]
    for rnd in range(1, limit+1):
        initial = copy.deepcopy(model.state_dict()); states = []
        for cid, rows in enumerate(clients):
            local = copy.deepcopy(model); local.train()
            optimizer = torch.optim.Adam(local.parameters(), lr=cfg['lr'], weight_decay=cfg['weight_decay'])
            torch.manual_seed(seed + rnd*100 + cid)
            rng = np.random.default_rng(seed + rnd*100 + cid)
            for _ in range(cfg['local_epochs']):
                order = rng.permutation(rows)
                for offset in range(0,len(order),cfg['batch']):
                    ids = order[offset:offset+cfg['batch']]
                    optimizer.zero_grad()
                    logits = local(x[ids]).flatten()
                    loss = torch.nn.functional.binary_cross_entropy_with_logits(logits,labels[ids],reduction='none')
                    weights = torch.where(labels[ids] == 0, cfg['negative_weight'], 1.)
                    (loss*weights).mean().backward(); optimizer.step()
            states.append((len(rows),copy.deepcopy(local.state_dict())))
        averaged = {k: sum(s[k]*(n/len(y)) for n,s in states) for k in initial}
        model.load_state_dict(averaged); model.eval()
        if validation is not None:
            with torch.no_grad(): p = torch.sigmoid(model(vx).flatten()).numpy()
            m = metrics(vy,p,.5)
            history.append(dict(round=rnd, **{k:m[k] for k in ['accuracy','specificity','recall','precision','f1','roc_auc','log_loss']}))
            if tune:
                if best is None or rank(m) > rank(best['metrics']):
                    best = dict(state=copy.deepcopy(model.state_dict()), metrics=m, round=rnd); stale=0
                else: stale+=1
                if rnd >= 15 and stale >= 10: break
    if tune:
        model.load_state_dict(best['state']); selected_round=best['round']
    else: selected_round=limit
    bundle = dict(encoder=enc, model=portable(model,cfg['hidden']), config=cfg, round=selected_round,
        client_samples=[len(r) for r in clients], client_class_counts=[np.bincount(y[r],minlength=2).tolist() for r in clients],
        training='sample-count weighted FedAvg of four independently trained local neural parameter states',
        transport='in-process simulation; pooled train-only preprocessing; no privacy guarantee')
    return bundle, history


def predict(bundle, frame): return bundle['model'].predict_proba(bundle['encoder'].transform(frame))[:,1]


def fingerprint_indices(indices): return hashlib.sha256(np.asarray(indices,dtype=np.int64).tobytes()).hexdigest()


def main():
    if PROTOCOL.exists() or REPORT.exists(): raise SystemExit('Bounded run already started. Do not repeat automatically.')
    RUN.mkdir(parents=True,exist_ok=True)
    frame,y,groups,audit = load_data(SOURCE)
    assert len(frame)==1000
    folds = list(StratifiedGroupKFold(5,shuffle=True,random_state=42).split(frame,y,groups))
    split_records=[]
    for fold,(dev,test) in enumerate(folds):
        it,iv = next(StratifiedGroupKFold(5,shuffle=True,random_state=20261205+fold).split(dev,y[dev],groups[dev]))
        tr,va=dev[it],dev[iv]
        assert not (set(groups[dev])&set(groups[test]))
        assert not (set(groups[tr])&set(groups[va]))
        split_records.append(dict(fold=fold,development=dev.tolist(),train=tr.tolist(),validation=va.tolist(),test=test.tolist()))
    save(RUN/'splits.json',split_records)
    protocol=dict(created_at=datetime.now(timezone.utc).isoformat(), source_sha256=sha(SOURCE), targets=TARGETS,
        versions=dict(torch=torch.__version__,numpy=np.__version__,pandas=pd.__version__,sklearn=sklearn.__version__),
        seed=42, outer='5fold StratifiedGroupKFold seed42, each record tested exactly once',
        inner='first fold of 5fold StratifiedGroupKFold seed20261205+outer index, development only',
        grouping=audit['grouping'], split_sha256=sha(RUN/'splits.json'), baseline=BASE,
        candidates={**CANDIDATES,'validation_threshold':dict(base='baseline',threshold='unique inner-validation scores; no new weights')},
        selection='joint targets, then recall/precision floors95, accuracy, specificity, balanced accuracy, F1, AUC, lower logloss',
        early_stop='candidate rounds >=15, patience10 on fixed validation selection ranking',
        refit='winner refit on full outer development for validation-selected rounds; threshold frozen before outer predictions',
        majority_comparator='always Y', central=dict(model='HistGradientBoostingClassifier',max_iter=100,learning_rate=.1,
            max_leaf_nodes=31,min_samples_leaf=20,l2_regularization=0.,early_stopping=False,random_state=42),
        labels='Y positive; N/P not currently classified diabetic; P is not asserted healthy',
        ablations=['with_hba1c_primary','without_hba1c_sensitivity'],
        user_reported_scores='Unverified independent reference; original experiment script/folds not found in restored tmp',
        architecture_comparison='genuine neural FedAvg simulation; centralized HGB never called federated',
        max_new_configurations=4, source_code_sha256={p.name:sha(p) for p in [Path(__file__),HERE/'iraqi_research.py']},
        provenance=dict(dataset='https://data.mendeley.com/datasets/wj9rwkp9c2/1', doi='10.17632/wj9rwkp9c2.1',
            publication='https://www.nature.com/articles/s41598-022-25813-y',
            hba1c_diagnostic_source='https://doi.org/10.2337/dci23-0036',
            limitations=['No verified per-record label-adjudication rule or diagnostic timing.',
                'HbA1c may participate in label assignment: possible diagnostic incorporation, not future risk prediction.',
                'No hospital/site identifiers for actual external-site evaluation.',
                'Pooled train-only scaling/knots in simulation; not a deployable privacy protocol.',
                'Prior independent CV scores mean this public dataset is not a pristine external cohort.']))
    save(PROTOCOL,protocol)
    result=dict(complete=False,dataset=audit,source_sha256=sha(SOURCE),protocol_sha256=sha(PROTOCOL),
        profiles={},new_candidate_configurations=4,neural_fits=0,centralized_fits=0,
        baseline_reproduction='specified recipe; original script, partition seed and exact folds unavailable',
        original_reference=dict(centralized=dict(accuracy=.977,precision=.987,recall=.9858,f1=.9864,roc_auc=.996),
            fedavg=dict(accuracy=.943,precision=.969,recall=.9633,f1=.9661,roc_auc=.9713)))
    save(REPORT,result); print(json.dumps({'audit':audit}),flush=True)
    # First reproduce the baseline in both predeclared feature views. No candidate selection uses these outer scores.
    for include,profile in [(True,'with_hba1c'),(False,'without_hba1c')]:
        directory=RUN/profile;directory.mkdir(exist_ok=True)
        baseline_p=np.zeros(len(y));central_p=np.zeros(len(y))
        for record in split_records:
            f=record['fold'];dev=np.asarray(record['development']);test=np.asarray(record['test'])
            bundle,_=train(frame.iloc[dev],y[dev],groups[dev],BASE,include,42+f)
            result['neural_fits']+=1;joblib.dump(bundle,directory/f'baseline-fold{f}.joblib')
            baseline_p[test]=predict(bundle,frame.iloc[test])
            encoder=IraqiResearchEncoder(include).fit(frame.iloc[dev])
            central=HistGradientBoostingClassifier(max_iter=100,learning_rate=.1,max_leaf_nodes=31,
                min_samples_leaf=20,l2_regularization=0.,early_stopping=False,random_state=42)
            central.fit(encoder.transform(frame.iloc[dev]),y[dev]);result['centralized_fits']+=1
            central_p[test]=central.predict_proba(encoder.transform(frame.iloc[test]))[:,1]
            joblib.dump(dict(encoder=encoder,model=central),directory/f'central-fold{f}.joblib')
            print(json.dumps({'stage':'baseline_reproduction','profile':profile,'fold':f,'done':True}),flush=True)
        np.savez_compressed(directory/'baseline-oof.npz',y=y,p=baseline_p)
        np.savez_compressed(directory/'central-oof.npz',y=y,p=central_p)
        result['profiles'][profile]=dict(baseline=metrics(y,baseline_p),centralized=metrics(y,central_p),folds=[])
        save(REPORT,result)
    # All training choices above are frozen. Optimize only on each fold's inner validation.
    for include,profile in [(True,'with_hba1c'),(False,'without_hba1c')]:
        directory=RUN/profile; selected_p=np.zeros(len(y));selected_pred=np.zeros(len(y),dtype=int)
        for record in split_records:
            f=record['fold'];tr,va,dev,test=[np.asarray(record[k]) for k in ['train','validation','development','test']]
            val=(frame.iloc[va],y[va]); entries={}
            inner_base,history=train(frame.iloc[tr],y[tr],groups[tr],BASE,include,42+f,validation=val)
            result['neural_fits']+=1
            p=predict(inner_base,val[0]); base_metric=metrics(y[va],p)
            entries['baseline']=dict(metrics=base_metric,round=30,threshold=.5,config=BASE)
            threshold_metric=cutoff(y[va],p)
            entries['validation_threshold']=dict(metrics=threshold_metric,round=30,
                threshold=threshold_metric['threshold'],config=BASE)
            joblib.dump(inner_base,directory/f'inner-baseline-fold{f}.joblib')
            for name,cfg in CANDIDATES.items():
                bundle,history=train(frame.iloc[tr],y[tr],groups[tr],cfg,include,42+f,validation=val,tune=True)
                result['neural_fits']+=1
                m=metrics(y[va],predict(bundle,val[0]))
                entries[name]=dict(metrics=m,round=bundle['round'],threshold=.5,config=cfg,history=history)
                joblib.dump(bundle,directory/f'inner-{name}-fold{f}.joblib')
            winner=max(entries,key=lambda n:rank(entries[n]['metrics']))
            choice=entries[winner]
            freeze=dict(fold=f,selected=winner,round=choice['round'],threshold=choice['threshold'],
                        validation_candidates=entries,outer_test_index_sha256=fingerprint_indices(test))
            save(directory/f'freeze-fold{f}.json',freeze)
            if winner in ['baseline','validation_threshold']:
                final=joblib.load(directory/f'baseline-fold{f}.joblib')
            else:
                final,_=train(frame.iloc[dev],y[dev],groups[dev],choice['config'],include,42+f,fixed_rounds=choice['round'])
                result['neural_fits']+=1
            final['threshold']=choice['threshold'];joblib.dump(final,directory/f'selected-fold{f}.joblib')
            p=predict(final,frame.iloc[test]);selected_p[test]=p;selected_pred[test]=p>=choice['threshold']
            fold_report=dict(fold=f,selected=winner,round=choice['round'],threshold=choice['threshold'],
                validation=choice['metrics'],test=metrics(y[test],p,choice['threshold']),
                test_rows=len(test),test_groups=len(np.unique(groups[test])),
                client_samples=final['client_samples'],client_class_counts=final['client_class_counts'],
                freeze_sha256=sha(directory/f'freeze-fold{f}.json'))
            result['profiles'][profile]['folds'].append(fold_report);save(REPORT,result)
            print(json.dumps({'stage':'validation_selected','profile':profile,'fold':f,'selected':winner,
                'validation_accuracy':choice['metrics']['accuracy'],'round':choice['round']}),flush=True)
        np.savez_compressed(directory/'selected-oof.npz',y=y,p=selected_p,pred=selected_pred,groups=groups)
        m=metrics(y,selected_p,pred=selected_pred);m['threshold']=None
        result['profiles'][profile]['selected_nested_oof']=m
        result['profiles'][profile]['joint_target_achieved']=achieved(m)
        result['profiles'][profile]['interpretation']='Out-of-fold performance of validation-selected training procedure; five models/cutoffs, not a single externally tested model.'
        result['profiles'][profile]['fold_mean_sd']={k:dict(mean=float(np.mean([r['test'][k] for r in result['profiles'][profile]['folds']])),
            sd=float(np.std([r['test'][k] for r in result['profiles'][profile]['folds']],ddof=1)))
            for k in ['accuracy','precision','recall','f1','roc_auc','specificity','balanced_accuracy']}
        save(REPORT,result)
    result.update(complete=True,production_modified=False,stop_reason='Four fixed configurations evaluated; no additional search or deployment.')
    save(REPORT,result)
    print(json.dumps({'complete':True,'results':{n:{k:v[k] for k in ['baseline','centralized','selected_nested_oof','joint_target_achieved']} for n,v in result['profiles'].items()}}),flush=True)


if __name__=='__main__': main()
