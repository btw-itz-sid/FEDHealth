"""Replay and audit the bounded Iraqi study without additional model training."""
from run_iraqi_bounded import ROOT, HERE, RUN, REPORT, PROTOCOL, SOURCE, sha, save, predict
from iraqi_research import load_data, metrics, achieved, rank, cutoff, FEATURES
import json
import tempfile
from pathlib import Path
import numpy as np
import pandas as pd
import joblib


def check_metrics(a,b):
    for key in ['accuracy','precision','recall','f1','roc_auc','specificity','balanced_accuracy','average_precision','log_loss']:
        assert np.isclose(a[key],b[key],atol=1e-12,rtol=0),key
    assert a['confusion_matrix']==b['confusion_matrix']


def main():
    report=json.loads(REPORT.read_text(encoding='utf-8'))
    assert report['complete'], 'Training must finish before verification'
    protocol=json.loads(PROTOCOL.read_text(encoding='utf-8'))
    assert sha(PROTOCOL)==report['protocol_sha256']
    assert sha(SOURCE)==protocol['source_sha256']
    for name,digest in protocol['source_code_sha256'].items(): assert sha(HERE/name)==digest
    frame,y,groups,audit=load_data(SOURCE)
    splits=json.loads((RUN/'splits.json').read_text(encoding='utf-8'))
    assert sha(RUN/'splits.json')==protocol['split_sha256']
    assert np.array_equal(np.sort(np.concatenate([s['test'] for s in splits])),np.arange(1000))
    for s in splits:
        assert not set(groups[s['development']])&set(groups[s['test']])
        assert not set(groups[s['train']])&set(groups[s['validation']])
        assert set(s['train'])|set(s['validation'])==set(s['development'])
    # Check transitive group closure separately on a constructed three-record chain.
    toy=frame.iloc[:3].copy().reset_index(drop=True)
    toy['No_Pation']=[101,101,202]
    toy.loc[0,'AGE']=21;toy.loc[1,'AGE']=22
    for column in FEATURES: toy.loc[2,column]=toy.loc[1,column]
    toy['CLASS']=['N ','P','Y '];toy['Gender']=['f','M','M']
    with tempfile.TemporaryDirectory(dir=RUN) as directory:
        path=Path(directory)/'group-test.csv';toy.to_csv(path,index=False)
        normalized,labels,g,_=load_data(path)
        assert np.array_equal(labels,[0,0,1]) and len(set(g))==1
        assert normalized.Gender.tolist()==['F','M','M']
    # Exact tied-score threshold selection and specificity arithmetic.
    for seed in range(10):
        rng=np.random.default_rng(seed);yy=np.r_[0,1,rng.integers(0,2,18)];p=np.round(rng.random(20),1)
        chosen=cutoff(yy,p)
        reference=max((metrics(yy,p,t) for t in np.unique(np.r_[.5,p])),
                      key=lambda m:(rank(m),-abs(m['threshold']-.5)))
        assert chosen==reference
    for profile,entry in report['profiles'].items():
        directory=RUN/profile
        arrays={name:np.load(directory/(name+'-oof.npz')) for name in ['baseline','central','selected']}
        for arr in arrays.values(): assert np.array_equal(arr['y'],y)
        check_metrics(metrics(y,arrays['baseline']['p']),entry['baseline'])
        check_metrics(metrics(y,arrays['central']['p']),entry['centralized'])
        check_metrics(metrics(y,arrays['selected']['p'],pred=arrays['selected']['pred']),entry['selected_nested_oof'])
        replayed=[];fold_metrics={'baseline':[],'centralized':[]}
        for s,record in zip(splits,entry['folds']):
            fold=s['fold'];test=np.asarray(s['test']);val=np.asarray(s['validation'])
            freeze=json.loads((directory/f'freeze-fold{fold}.json').read_text(encoding='utf-8'))
            assert sha(directory/f'freeze-fold{fold}.json')==record['freeze_sha256']
            entries=freeze['validation_candidates']
            winner=max(entries,key=lambda n:rank(entries[n]['metrics']))
            assert winner==record['selected']==freeze['selected']
            for name in entries:
                base='baseline' if name=='validation_threshold' else name
                inner=joblib.load(directory/f'inner-{base}-fold{fold}.joblib')
                p=predict(inner,frame.iloc[val]);m=metrics(y[val],p,entries[name]['threshold'])
                check_metrics(m,entries[name]['metrics'])
                if name=='validation_threshold':assert cutoff(y[val],p)['threshold']==entries[name]['threshold']
            for label,file_label in [('baseline','baseline'),('centralized','central'),('selected','selected')]:
                bundle=joblib.load(directory/f'{file_label}-fold{fold}.joblib')
                p=predict(bundle,frame.iloc[test])
                assert np.allclose(p,arrays[file_label]['p'][test],rtol=0,atol=1e-12)
                if label=='selected':
                    pred=(p>=freeze['threshold']).astype(int)
                    assert np.array_equal(pred,arrays['selected']['pred'][test])
                    check_metrics(metrics(y[test],p,freeze['threshold']),record['test'])
                    assert sum(bundle['client_samples'])==len(s['development'])
                    assert len(bundle['client_samples'])==4
                else:fold_metrics[label].append(metrics(y[test],p))
                assert 'ID' not in bundle['encoder'].features and 'No_Pation' not in bundle['encoder'].features
                if profile=='without_hba1c':assert 'HbA1c' not in bundle['encoder'].features
                replayed.append(str((directory/f'{file_label}-fold{fold}.joblib').relative_to(ROOT)))
            # Verify fitted preprocessing contains only this artifact's training records.
            assert np.allclose(bundle['encoder'].scaler.mean_,bundle['encoder'].raw(frame.iloc[s['development']]).mean(axis=0))
        entry['comparator_fold_metrics']=fold_metrics
        entry['verification']=dict(replayed_model_artifacts=replayed,group_overlap=0,
            every_record_tested_once=True,validation_selection_reproduced=True,all_predictions_and_metrics_match=True)
        entry['improvement_vs_reproduced_baseline']={k:entry['selected_nested_oof'][k]-entry['baseline'][k]
            for k in ['accuracy','precision','recall','f1','roc_auc','specificity','balanced_accuracy']}
        entry['class_majority_baseline']=metrics(y,np.full(len(y),y.mean()),pred=np.ones(len(y),int))
    report['verification']=dict(passed=True,normalization_and_transitive_group_tests=True,
        threshold_tests=10,source_and_code_hashes_verified=True,new_training_runs=0)
    report['profile_integration_gate']=dict(
        eligible=report['profiles']['with_hba1c']['joint_target_achieved'],
        basis='All five joint targets on nested grouped out-of-fold primary profile; no central score substitution',
        serving_profile_created=False,production_modified=False)
    save(REPORT,report)
    print(json.dumps({'verification':report['verification'],
        'profile_gate':report['profile_integration_gate'],
        'results':{n:{k:e[k] for k in ['baseline','selected_nested_oof','centralized','joint_target_achieved']} for n,e in report['profiles'].items()}},indent=2))


if __name__=='__main__':main()
