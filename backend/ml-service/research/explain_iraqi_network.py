"""Build public TRAIN-ONLY SHAP reference and explain the actual HTTP checkpoint."""
import os
for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):os.environ[k]='1'
import sys,json,hashlib,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT/'backend/ml-service'),str(Path(__file__).resolve().parent)]
import numpy as np,pandas as pd,joblib
from iraqi_research import load_data
from app.services.iraqi_research_profile import PROTOCOL
from app.services.iraqi_explainability import raw_matrix,kernel_values,encoded_groups,REFERENCE_DIR

OUT=Path(__file__).parent/'runs/iraqi-shap-v1-20261206'
NETWORK=ROOT/'tmp/iraqi-real-stack-EPO6ti'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
    if OUT.exists():raise SystemExit('Refusing to overwrite SHAP evidence')
    OUT.mkdir(parents=True);REFERENCE_DIR.mkdir(parents=True,exist_ok=True)
    info=json.loads((NETWORK/'combined-final-result.json').read_text());model=NETWORK/'models'/info['model_id'];pipeline=joblib.load(model/'pipeline.joblib')
    frame,y,groups,_=load_data(ROOT/'Datasets/Dataset of Diabetes .csv');split=json.loads((ROOT/'backend/ml-service/research/runs/iraqi-bounded-v1/splits.json').read_text())[0]
    train,test=[np.array(split[k]) for k in ('development','test')]
    rng=np.random.default_rng(20261206);gs=rng.choice(np.unique(groups[train]),16,replace=False)
    rows=np.array([int(rng.choice(train[groups[train]==g])) for g in gs]);assert set(rows)<=set(train) and not set(groups[rows])&set(groups[test])
    raw=raw_matrix(frame);reference={'protocol_id':PROTOCOL['id'],'model_sha256':sha(model/'pipeline.joblib'),
        'feature_names':PROTOCOL['features'],'background':raw[rows].tolist(),'background_source_rows':rows.tolist(),
        'source_sha256':sha(ROOT/'Datasets/Dataset of Diabetes .csv'),'training_test_group_overlap':0,
        'scope':'16 public development-only groups, one randomly chosen row per group; fixed seed20261206; no test rows used as reference.',
        'encoded_clinical_groups':encoded_groups(),'nsamples':512,'l1_reg':0.0,'seed':20261206}
    reference_path=REFERENCE_DIR/'iraqi-network-v2-reference.json'
    if reference_path.exists():raise SystemExit('Explanation reference already exists; preserve it')
    reference_path.write_text(json.dumps(reference,indent=2),encoding='utf8')
    (OUT/'protocol.json').write_text(json.dumps(reference,indent=2),encoding='utf8')
    started=time.perf_counter();base,values,probabilities,errors=kernel_values(pipeline,raw[rows],raw[test])
    duration=time.perf_counter()-started
    np.savez_compressed(OUT/'shap-values.npz',values=values,base=np.array(base),probabilities=probabilities,raw_values=raw[test],source_rows=test,known_labels=y[test])
    pd.DataFrame(values,columns=PROTOCOL['features']).assign(source_row=test).to_csv(OUT/'shap-values.csv',index=False)
    importance=np.abs(values).mean(axis=0);rank=np.argsort(-importance)
    global_importance=[{'feature':PROTOCOL['features'][i],'mean_absolute_shap':float(importance[i])} for i in rank]
    examples={}
    for name,mask in [('true_positive',(y[test]==1)&(probabilities>=.5)),('false_negative',(y[test]==1)&(probabilities<.5)),('false_positive',(y[test]==0)&(probabilities>=.5))]:
        candidates=np.flatnonzero(mask)
        if not len(candidates):examples[name]={'available':False};continue
        # First original row in that outcome category, never "most convincing" attribution.
        i=int(candidates[0]);examples[name]={'available':True,'source_row':int(test[i]),'known_label':int(y[test[i]]),'prediction':int(probabilities[i]>=.5),
            'probability':float(probabilities[i]),'base_value':base,'features':frame.iloc[test[i]][PROTOCOL['features']].to_dict(),
            'shap_values':dict(zip(PROTOCOL['features'],values[i].tolist())),'additivity_error':float(errors[i])}
    result={'complete':True,'model_id':info['model_id'],'model_sha256':sha(model/'pipeline.joblib'),'reference_sha256':sha(reference_path),
        'method':'Kernel SHAP, raw clinical coalitions with deterministic re-encoding; 512 samples, identity probability link, no L1 feature selection',
        'global_scope':'All 199 frozen held-out records; explanation evaluation only, not model selection','global_importance':global_importance,
        'base_value':base,'max_additivity_error':float(errors.max()),'background_train_only_verified':True,'duration_seconds':duration,'examples':examples,
        'limitations':['Approximate coalition sampling; additive reconstruction does not prove attribution stability.','Correlated clinical variables and background distribution affect attribution.','No causal or clinical conclusions.']}
    (OUT/'results.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    summary_path=REFERENCE_DIR/'iraqi-network-v2-summary.json'
    if summary_path.exists():raise SystemExit('Refusing to overwrite an explanation summary')
    summary_path.write_text(json.dumps({'model_sha256':result['model_sha256'],'global_importance':global_importance,'scope':result['global_scope']},indent=2),encoding='utf8')
    print(json.dumps({'output':str(OUT),'seconds':duration,'max_additivity_error':float(errors.max()),'example_categories':list(examples),'global_importance':global_importance[:4]}),flush=True)
if __name__=='__main__':main()
