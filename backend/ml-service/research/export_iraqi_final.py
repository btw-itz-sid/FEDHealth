"""Export the already-frozen fold-0 Iraqi FedAvg checkpoint as a versioned candidate.

No new candidate search or training is performed. The outer fold-0 test split is
scored once and its metrics belong only to this checkpoint.
"""
import json, hashlib, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path[:0]=[str(ROOT/'tmp/torch-research-deps'),str(HERE.parent)]
import joblib, numpy as np
from datetime import datetime,timezone
from app.config import MODELS_DIR
from app.services.iraqi_profile import FEATURES, IraqiEncoder, PortableIraqiMLP, IraqiResearchPipeline
from iraqi_research import load_data, metrics

RUN=HERE/'runs/iraqi-bounded-v1';REPORT=ROOT/'docs/benchmarks/iraqi-bounded-v1.json'
PROTOCOL=ROOT/'docs/benchmarks/iraqi-bounded-v1.protocol.json';SOURCE=ROOT/'Datasets/Dataset of Diabetes .csv'
OUT=HERE/'runs/iraqi-final-v1'
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def main():
    if OUT.exists():raise SystemExit(f'{OUT} already exists; export is non-overwriting')
    protocol=json.loads(PROTOCOL.read_text());report=json.loads(REPORT.read_text())
    if not report.get('complete'):raise SystemExit('Frozen Iraqi CV report is incomplete')
    if sha(SOURCE)!=protocol['source_sha256']:raise SystemExit('Dataset source hash does not match the frozen evaluation')
    split_records=json.loads((RUN/'splits.json').read_text());split=split_records[0]
    freeze=json.loads((RUN/'with_hba1c/freeze-fold0.json').read_text())
    expected=report['profiles']['with_hba1c']['folds'][0]
    if freeze['selected']!=expected['selected'] or freeze['round']!=expected['round'] or freeze['threshold']!=expected['threshold']:
        raise SystemExit('Fold-0 development selection disagrees with frozen evidence')
    bundle=joblib.load(RUN/'with_hba1c/selected-fold0.joblib')
    if bundle['config']!=freeze['validation_candidates'][freeze['selected']]['config'] or bundle['round']!=freeze['round']:
        raise SystemExit('Selected fold-0 model does not match its development-only selection record')
    frame,y,groups,audit=load_data(SOURCE);dev=np.asarray(split['development']);test=np.asarray(split['test'])
    encoder=bundle['encoder'];scaler=encoder.scaler
    serving_encoder=IraqiEncoder(centers=scaler.mean_.tolist(),scales=scaler.scale_.tolist(),knots=encoder.knots.tolist() if bundle['config']['hinges'] else None).fit(None)
    source_model=bundle['model']
    classifier=PortableIraqiMLP().set_layers(source_model.weights_,source_model.biases_)
    pipeline=IraqiResearchPipeline(serving_encoder,classifier)
    p=pipeline.predict_proba(frame.iloc[test][FEATURES])[:,1]
    observed=metrics(y[test],p,float(bundle['threshold']))
    if observed['confusion_matrix']!=expected['test']['confusion_matrix'] or not np.isclose(observed['roc_auc'],expected['test']['roc_auc'],atol=1e-12):
        raise SystemExit('Portable saved candidate does not reproduce its frozen held-out predictions')
    stamp=datetime.now(timezone.utc).isoformat();model_id='iraqi_final_fedavg_fold0_v1'
    actual={**observed,'f1_score':observed.pop('f1'),'num_test_samples':len(test),
        'evaluation_protocol':'grouped_outer_fold0_once','evaluation_scope':'one held-out group-disjoint fold; not the pooled nested-CV procedure'}
    metadata={'model_id':model_id,'model_version':'iraqi-final-v1-fold0','model_type':'fedavg_iraqi_mlp',
        'training_method':'fedavg','input_profile':'iraqi-clinical-v1','feature_columns':FEATURES,'target_column':'CLASS',
        'dataset_fingerprint':protocol['source_sha256'],'preprocessing':{'encoder':'IraqiResearchEncoder_fixed_fold0_dev_fit',
            'centers':scaler.mean_.tolist(),'scales':scaler.scale_.tolist(),'hinge_knots':encoder.knots.tolist() if bundle['config']['hinges'] else None,
            'excluded_columns':['ID','No_Pation'],'positive_label':'Y','negative_labels':['N','P']},
        'training_config':{'protocol_id':'iraqi-bounded-v1','selected_candidate':freeze['selected'],'architecture':[int(encoder.transform(frame.iloc[dev]).shape[1]),64,32,1],
            'activation':'ReLU','optimizer':'Adam','learning_rate':bundle['config']['lr'],'batch_size':bundle['config']['batch'],
            'communication_rounds':bundle['round'],'local_epochs':bundle['config']['local_epochs'],'dropout':bundle['config']['dropout'],
            'weight_decay':bundle['config']['weight_decay'],'negative_class_weight':bundle['config']['negative_weight'],
            'decision_threshold':float(bundle['threshold']),'selection_split':'fold-0 development validation only',
            'training_rows':len(dev),'grouping':'patient number OR identical non-HbA1c profile; transitive',
            'outer_test_rows':len(test),'outer_test_groups':len(np.unique(groups[test]))},
        'metrics':actual,'decision_threshold':float(bundle['threshold']),'created_at':stamp,'status':'ready',
        'research_context':'N/P are grouped as not currently classified diabetic, not asserted healthy. HbA1c may participate in source label assignment. Research estimate only; no clinical validation.'}
    OUT.mkdir(parents=True)
    joblib.dump(pipeline,OUT/'pipeline.joblib')
    for name,obj in [('encoder.json',metadata['preprocessing']),('architecture.json',{'layers':metadata['training_config']['architecture'],'activation':'ReLU','parameter_count':sum(w.size+b.size for w,b in zip(classifier.weights_,classifier.biases_))}),
                     ('threshold.json',{'threshold':metadata['decision_threshold'],'selection':'fixed from fold-0 development validation before fold-0 test'}),
                     ('configuration.json',metadata['training_config']),('metrics.json',actual),('provenance.json',{'dataset_sha256':protocol['source_sha256'],'protocol_sha256':sha(PROTOCOL),'split_sha256':protocol['split_sha256'],'checkpoint_source':'with_hba1c/selected-fold0.joblib','freeze_record_sha256':sha(RUN/'with_hba1c/freeze-fold0.json'),'fold':0,'test_indices_sha256':hashlib.sha256(test.astype(np.int64).tobytes()).hexdigest(),'metrics_scope':'fold-0 held-out groups only; do not substitute pooled five-fold procedure metrics'})]:
        (OUT/name).write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8')
    model_dir=MODELS_DIR/model_id
    if model_dir.exists():raise SystemExit(f'{model_dir} already exists; refusing to overwrite')
    model_dir.mkdir(parents=True);joblib.dump(pipeline,model_dir/'pipeline.joblib');(model_dir/'metadata.json').write_text(json.dumps(metadata,indent=2,allow_nan=False),encoding='utf-8')
    print(json.dumps({'model_id':model_id,'output':str(OUT),'heldout_metrics':actual,'test_rows':len(test),'negative_test_groups':int((y[test]==0).sum()),'positive_test_groups':int((y[test]==1).sum()),'cross_validation_metrics_attached':False},indent=2))
if __name__=='__main__':main()
