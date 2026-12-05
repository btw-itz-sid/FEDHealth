import json
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from app.services import iraqi_profile as base
from app.services import iraqi_research_profile as research

def test_frozen_encoder_shapes_and_parameter_compatibility():
    ts=Path(__file__).resolve().parents[2]/'api/src/modules/federation/iraqi-research-protocol.ts'
    text=ts.read_text()
    obj=json.loads(text[text.index('{'):text.rindex('}')+1])
    assert obj==research.PROTOCOL
    assert len(research.initialize())==6081
    with pytest.raises(ValueError):research.positive_probability(base.initialize(),np.zeros((1,61)))

def test_research_numpy_backprop_reload_and_forward_parity(tmp_path):
    import joblib
    frame=pd.DataFrame([dict(zip(base.FEATURES,['F',45,5,70,5.2,4.5,1.2,1.4,2.4,.6,26])),
        dict(zip(base.FEATURES,['M',60,6,80,9.5,6,3,1.1,3,1.2,32]))]*32)
    x=research.encoder().transform(frame);y=np.array([0,1]*32)
    theta=research.initialize();before=research.positive_probability(theta,x)
    delta=research.train_delta(theta,x,y,1,0)
    assert np.linalg.norm(delta)>0 and np.linalg.norm(delta)<=5+1e-10
    model=base.IraqiResearchPipeline(research.encoder(),base.IraqiMLPClassifier(protocol=research.PROTOCOL).set_parameters(theta+delta))
    assert np.array_equal(model.predict_proba(frame)[:,1],research.positive_probability(theta+delta,x))
    assert not np.array_equal(before,model.predict_proba(frame)[:,1])
    artifact=tmp_path/'research.joblib';joblib.dump(model,artifact)
    assert np.array_equal(model.predict_proba(frame),joblib.load(artifact).predict_proba(frame))
