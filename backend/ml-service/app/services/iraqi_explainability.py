"""Kernel SHAP of the actual frozen network, in probability units and raw groups.

The 50 hinge coordinates are recomputed inside the prediction function, so a
clinical feature and all its derived coordinates move together. No causal claim.
"""
from __future__ import annotations
import hashlib,json,os,threading
from pathlib import Path
import numpy as np
import pandas as pd
from . import prediction_service
from .iraqi_profile import FEATURES
from .iraqi_research_profile import PROTOCOL

REFERENCE_DIR=Path(os.getenv('EXPLAINABILITY_REFERENCE_DIR',str(Path(__file__).resolve().parents[1]/'resources/explainability')))
LOCK=threading.Lock()
SEED=20261206
NSAMPLES=512

def fingerprint(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def raw_matrix(frame):
    frame=frame[FEATURES].copy();gender=frame.Gender.astype(str).str.strip().str.upper()
    if not gender.isin(['F','M']).all():raise ValueError('Gender must be F or M')
    frame['Gender']=gender.eq('M').astype(float)
    x=frame.to_numpy(float)
    if not np.isfinite(x).all():raise ValueError('Features must be finite')
    return x

def clinical_frame(x):
    x=np.asarray(x,float)
    if x.ndim!=2 or x.shape[1]!=11 or not np.isfinite(x).all() or not np.isin(x[:,0],[0.,1.]).all():
        raise ValueError('Invalid raw clinical matrix')
    frame=pd.DataFrame(x,columns=FEATURES);frame['Gender']=np.where(x[:,0]==1,'M','F');return frame

def predict_raw(pipeline,x):
    # Bound memory for large coalition/reference matrices.
    return np.concatenate([pipeline.predict_proba(clinical_frame(x[i:i+2048]))[:,1] for i in range(0,len(x),2048)])

def encoded_groups():
    return {name:([0] if i==0 else [i]+[11+10*q+i-1 for q in range(5)]) for i,name in enumerate(FEATURES)}

def kernel_values(pipeline,background,rows,nsamples=NSAMPLES):
    import shap
    # SHAP 0.50 KernelExplainer uses numpy's legacy random state internally.
    with LOCK:
        state=np.random.get_state();np.random.seed(SEED)
        try:
            explainer=shap.KernelExplainer(lambda x:predict_raw(pipeline,x),background,feature_names=FEATURES,link='identity')
            values=np.asarray(explainer.shap_values(rows,nsamples=nsamples,l1_reg=0.0,silent=True))
            base=float(explainer.expected_value)
        finally:np.random.set_state(state)
    probabilities=predict_raw(pipeline,rows);errors=np.abs(base+values.sum(axis=1)-probabilities)
    if values.shape!=(len(rows),11) or not np.isfinite(values).all() or errors.max()>1e-7:
        raise ValueError('SHAP additivity verification failed')
    return base,values,probabilities,errors

def explain(features,model_id,expected_version,expected_probability,expected_prediction):
    pipeline,meta=prediction_service.load_model(model_id)
    if meta.get('training_config',{}).get('protocol_id')!=PROTOCOL['id'] or meta.get('model_version')!=expected_version:
        raise ValueError('Saved assessment model/version does not match the supported frozen neural model')
    model_path=prediction_service.MODELS_DIR/model_id/'pipeline.joblib';digest=fingerprint(model_path)
    reference_path=REFERENCE_DIR/'iraqi-network-v2-reference.json'
    if reference_path.exists():
        ref=json.loads(reference_path.read_text());reference_sha=fingerprint(reference_path)
    elif isinstance(meta.get('explainability_reference'),dict):
        # Restored with the private model metadata from PostgreSQL, not from Git.
        ref=meta['explainability_reference']
        reference_sha=hashlib.sha256(json.dumps(ref,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    else:raise FileNotFoundError('Training-only explanation reference is not installed')
    if ref['model_sha256']!=digest or ref['protocol_id']!=PROTOCOL['id']:
        raise ValueError('Explanation reference belongs to a different model artifact')
    if ref['feature_names']!=FEATURES or ref['training_test_group_overlap']!=0:
        raise ValueError('Invalid training-only explanation reference provenance')
    rows=raw_matrix(pd.DataFrame([features],columns=FEATURES));probability=float(predict_raw(pipeline,rows)[0])
    threshold=float(meta.get('decision_threshold',.5));label=int(probability>=threshold)
    saved_probability=float(expected_probability)
    matches_saved=abs(probability-saved_probability)<=1e-8 or abs(round(probability,6)-saved_probability)<=1e-12
    if not matches_saved or label!=expected_prediction:
        raise ValueError('Saved assessment prediction no longer matches the loaded artifact')
    base,values,_,errors=kernel_values(pipeline,np.asarray(ref['background'],float),rows)
    mapping=encoded_groups();contributions=[{'feature':name,'value':features[name],'shap_value':float(values[0,i]),'encoded_indices':mapping[name]} for i,name in enumerate(FEATURES)]
    summary_path=REFERENCE_DIR/'iraqi-network-v2-summary.json';importance=None
    if summary_path.exists():
        summary=json.loads(summary_path.read_text())
        if summary.get('model_sha256')==digest:importance=summary['global_importance']
    elif isinstance(meta.get('explainability_summary'),dict):
        summary=meta['explainability_summary']
        if summary.get('model_sha256')==digest:importance=summary['global_importance']
    return {'model_id':model_id,'model_version':expected_version,'model_sha256':digest,'method':'Kernel SHAP (512 coalition samples; no L1 selection)',
        'output_units':'positive-class probability','base_value':base,'probability':saved_probability,'model_probability':probability,
        'saved_probability_rounding_error':abs(probability-saved_probability),'prediction':label,'decision_threshold':threshold,
        'contributions':contributions,'additivity_error':float(errors[0]),'background_size':len(ref['background']),
        'background_scope':'Public training-only fold-0 development groups; no held-out background records',
        'global_importance':importance,'reference_sha256':reference_sha,
        'notice':'Model-attribution research explanation, not a causal medical conclusion. Correlated measurements and the chosen public background affect attributions. Gender is coded F=0/M=1; all derived hinge coordinates move with their clinical source.'}
