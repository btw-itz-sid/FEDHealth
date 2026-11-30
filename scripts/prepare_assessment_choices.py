"""Prepare four compatible public-PIMA research artifacts, without releasing/activating them.

Uses the frozen benchmark's three saved candidates plus a fixed centralized LR
baseline. No final-test tuning, synthetic data or normal-user data is used.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/'backend/ml-service'))
from app.config import MODELS_DIR
from app.services.training_service import train_centralized, compute_dataset_fingerprint, preprocess_pima
from app.services.prediction_service import load_model, predict
from app.services.dataset_service import validate_dataset


def prepare(output: Path):
    frame=pd.read_csv(ROOT/'data/diabetes.csv')
    validation=validate_dataset(frame)
    if not validation.is_valid:
        raise ValueError('The local public PIMA source is not valid')
    fingerprint=compute_dataset_fingerprint(preprocess_pima(frame))
    benchmark=json.loads((ROOT/'docs/benchmarks/algorithm-benchmark-v1.json').read_text(encoding='utf-8'))
    ids=benchmark['pima']['saved_models']
    ordered=[ids[key] for key in ['fedavg_lr','fedprox_lr','fedavg_nn']]
    for model_id in ordered:
        _,metadata=load_model(model_id)
        if metadata['dataset_fingerprint']!=fingerprint:
            raise ValueError('Benchmark artifact differs from the local public source')
    previous=json.loads(output.read_text()) if output.exists() else {}
    baseline_id=previous.get('baseline_model_id')
    try:
        _,baseline=load_model(baseline_id or '')
        if baseline.get('dataset_fingerprint')!=fingerprint or baseline.get('training_method')!='centralized':
            raise ValueError('Old baseline does not match')
    except (FileNotFoundError,ValueError):
        baseline=train_centralized(frame,random_seed=42,balance_classes=True,optimize=False,
                                   experiment_name='Public PIMA fixed centralized comparison baseline')
        baseline_id=baseline['model_id']
    ordered.append(baseline_id)
    samples={'higher':{'Pregnancies':6,'Glucose':168,'BloodPressure':72,'SkinThickness':35,'Insulin':0,'BMI':38.,'DiabetesPedigreeFunction':.627,'Age':50},
             'lower':{'Pregnancies':1,'Glucose':89,'BloodPressure':66,'SkinThickness':23,'Insulin':94,'BMI':24.2,'DiabetesPedigreeFunction':.167,'Age':21}}
    models=[]
    hashes=set();tests=set()
    for model_id in ordered:
        _,meta=load_model(model_id)
        digest=hashlib.sha256((MODELS_DIR/model_id/'pipeline.joblib').read_bytes()).hexdigest()
        hashes.add(digest)
        tests.add(meta['metrics']['evaluation_manifest']['splits']['test']['indices_sha256'])
        models.append({'model_id':model_id,'model_version':meta['model_version'],'model_type':meta['model_type'],
                       'training_method':meta['training_method'],'dataset_fingerprint':meta['dataset_fingerprint'],
                       'pipeline_sha256':digest,'metrics':{key:meta['metrics'].get(key) for key in ['accuracy','precision','recall','f1_score','roc_auc','num_train_samples','num_validation_samples','num_test_samples']},
                       'fictional_samples':{name:predict(values,model_id) for name,values in samples.items()}})
    assert len(hashes)==4,'Four choices must be actual distinct artifacts'
    assert len(tests)==1,'The four PIMA test splits must match'
    manifest={'schema_version':1,'input_profile':'pima-v1','source':'Local public PIMA CSV; distinct fixed/frozen algorithms, not synthetic fixtures.',
              'baseline_model_id':baseline_id,'model_ids':ordered,'models':models,
              'test_split_sha256':next(iter(tests)),
              'notice':'Artifacts only. Administrator review/release is still required. No current default or public deployment has been changed.'}
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'manifest':str(output),'four_distinct_artifacts':len(hashes),'same_heldout_split':len(tests)==1,
                      'models':[{k:m[k] for k in ['model_id','model_type','training_method','metrics']} for m in models]},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'tmp/assessment-choice-artifacts.json')
    prepare(parser.parse_args().output)
