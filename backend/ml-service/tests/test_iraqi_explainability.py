import json,hashlib
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from app.services import iraqi_explainability as xai,prediction_service

ROOT=Path(__file__).resolve().parents[3]
NETWORK=ROOT/'tmp/iraqi-real-stack-EPO6ti'
SHAP=ROOT/'backend/ml-service/research/runs/iraqi-shap-v1-20261206'
pytestmark=pytest.mark.skipif(
    not (NETWORK/'combined-final-result.json').is_file() or not (xai.REFERENCE_DIR/'iraqi-network-v2-reference.json').is_file(),
    reason='Optional research replay needs the preserved trusted checkpoint and training-only reference; these are intentionally excluded from Git.')

def test_training_reference_excludes_heldout_and_groups_cover_all_encoded_coordinates():
    ref=json.loads((xai.REFERENCE_DIR/'iraqi-network-v2-reference.json').read_text())
    split=json.loads((ROOT/'backend/ml-service/research/runs/iraqi-bounded-v1/splits.json').read_text())[0]
    assert set(ref['background_source_rows'])<=set(split['development'])
    assert not set(ref['background_source_rows'])&set(split['test'])
    assert ref['training_test_group_overlap']==0
    assert sorted(i for v in xai.encoded_groups().values() for i in v)==list(range(61))

@pytest.mark.parametrize('category',['true_positive','false_negative','false_positive'])
def test_actual_saved_network_shap_reconstructs_each_outcome(category,monkeypatch):
    monkeypatch.setattr(prediction_service,'MODELS_DIR',NETWORK/'models')
    evidence=json.loads((SHAP/'results.json').read_text());case=evidence['examples'][category]
    model_id=evidence['model_id'];meta=json.loads((NETWORK/'models'/model_id/'metadata.json').read_text())
    result=xai.explain(case['features'],model_id,meta['model_version'],round(case['probability'],6),case['prediction'])
    assert result['model_sha256']==evidence['model_sha256']
    assert abs(result['base_value']+sum(c['shap_value'] for c in result['contributions'])-case['probability'])<1e-7
    assert result['background_size']==16 and len(result['contributions'])==11
    assert result['saved_probability_rounding_error']<=5.01e-7
    assert len(result['global_importance'])==11

def test_version_and_saved_probability_mismatches_fail_closed(monkeypatch):
    monkeypatch.setattr(prediction_service,'MODELS_DIR',NETWORK/'models')
    evidence=json.loads((SHAP/'results.json').read_text());case=evidence['examples']['true_positive'];mid=evidence['model_id']
    meta=json.loads((NETWORK/'models'/mid/'metadata.json').read_text())
    monkeypatch.setattr(xai,'kernel_values',lambda *_:pytest.fail('Must reject before expensive SHAP'))
    with pytest.raises(ValueError,match='version'):xai.explain(case['features'],mid,'wrong-version',case['probability'],case['prediction'])
    with pytest.raises(ValueError,match='prediction'):xai.explain(case['features'],mid,meta['model_version'],0.,case['prediction'])

def test_reference_hash_mismatch_rejected(monkeypatch,tmp_path):
    monkeypatch.setattr(prediction_service,'MODELS_DIR',NETWORK/'models')
    evidence=json.loads((SHAP/'results.json').read_text());case=evidence['examples']['true_positive'];mid=evidence['model_id']
    ref=json.loads((xai.REFERENCE_DIR/'iraqi-network-v2-reference.json').read_text());ref['model_sha256']='0'*64
    (tmp_path/'iraqi-network-v2-reference.json').write_text(json.dumps(ref));monkeypatch.setattr(xai,'REFERENCE_DIR',tmp_path)
    meta=json.loads((NETWORK/'models'/mid/'metadata.json').read_text())
    with pytest.raises(ValueError,match='different model'):xai.explain(case['features'],mid,meta['model_version'],case['probability'],case['prediction'])

def test_matched_evidence_is_complete_and_reused_iid_is_explicit():
    run=ROOT/'backend/ml-service/research/runs/iraqi-matched-v1-20261206'
    result=json.loads((run/'results.json').read_text());protocol=json.loads((run/'protocol.json').read_text())
    assert result['complete'] and len(result['results'])==13
    assert not set(protocol['train_rows'])&set(protocol['test_rows'])
    assert sum(map(len,protocol['iid_train_clients']))==801
    assert sum(map(len,protocol['non_iid_train_clients']))==801
    p=pd.read_csv(run/'predictions.csv')
    assert np.array_equal(p.iid_fedavg__20261205,p.selected_http__20261205)
    assert 'same checkpoint' in protocol['reuse']

def test_private_model_metadata_restores_reference_without_git_rows(monkeypatch,tmp_path):
    monkeypatch.setattr(prediction_service,'MODELS_DIR',NETWORK/'models')
    evidence=json.loads((SHAP/'results.json').read_text());mid=evidence['model_id'];case=evidence['examples']['false_negative']
    pipeline,meta=prediction_service.load_model(mid);meta=dict(meta)
    meta['explainability_reference']=json.loads((xai.REFERENCE_DIR/'iraqi-network-v2-reference.json').read_text())
    meta['explainability_summary']=json.loads((xai.REFERENCE_DIR/'iraqi-network-v2-summary.json').read_text())
    monkeypatch.setattr(xai,'REFERENCE_DIR',tmp_path)
    monkeypatch.setattr(prediction_service,'load_model',lambda _: (pipeline,meta))
    result=xai.explain(case['features'],mid,meta['model_version'],round(case['probability'],6),case['prediction'])
    assert result['additivity_error']<1e-7 and len(result['global_importance'])==11
