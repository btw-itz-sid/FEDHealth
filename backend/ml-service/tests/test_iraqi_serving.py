import json, uuid
import pandas as pd
from app.routers import federation
from app.routers.federation import FederationArtifactRequest
from app.services import prediction_service
from app.services.batch_evaluation_service import evaluate_batch
from app.services.iraqi_profile import FEATURES, PROTOCOL, initialize


def test_inactive_iraqi_federation_candidate_reload_single_and_batch(tmp_path,monkeypatch):
    monkeypatch.setattr(federation,'MODELS_DIR',tmp_path)
    monkeypatch.setattr(prediction_service,'MODELS_DIR',tmp_path)
    session=uuid.uuid4()
    metadata=federation.register_federation(FederationArtifactRequest(session_id=session,
        protocol_id=PROTOCOL['id'],parameters=initialize().tolist(),num_rounds=2,
        metrics={'evaluation_protocol':'hospital_local_holdout_counts_v1'}))
    assert metadata['status']=='ready' and metadata['input_profile']=='iraqi-clinical-v1'
    assert metadata['training_config']['protocol_id']==PROTOCOL['id']
    assert (tmp_path/metadata['model_id']/'pipeline.joblib').exists()
    features={'Gender':'F','AGE':45,'Urea':5,'Cr':70,'HbA1c':5.2,'Chol':4.5,'TG':1.2,'HDL':1.4,'LDL':2.4,'VLDL':.6,'BMI':26}
    single=prediction_service.predict(features,metadata['model_id'])
    assert single['model_id']==metadata['model_id'] and 0<=single['probability']<=1
    frame=pd.DataFrame([{**features,'CLASS':'Y'},{**{**features,'Gender':'M','AGE':62,'BMI':32},'CLASS':'N'}])
    result=evaluate_batch(frame.to_csv(index=False).encode(), 'records.csv',metadata['model_id'])
    assert result['input_profile']=='iraqi-clinical-v1' and result['overall']['metrics']
    metrics=result['overall']['metrics']
    assert {'specificity','balanced_accuracy','negative_f1','macro_f1'}<=set(metrics)
    assert sum(map(sum,metrics['confusion_matrix']))==2
    one_class=frame.iloc[[0]].copy();one_class['CLASS']='N'
    one=evaluate_batch(one_class.to_csv(index=False).encode(),'one-class.csv',metadata['model_id'])
    assert one['overall']['metrics']['recall'] is None
    assert one['overall']['metrics']['balanced_accuracy'] is None
    assert one['overall']['rows']==1
