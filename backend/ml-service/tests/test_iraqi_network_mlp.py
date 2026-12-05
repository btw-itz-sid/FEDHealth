import numpy as np
import pandas as pd
from app.services.iraqi_profile import (FEATURES, PROTOCOL, PARAMETER_COUNT, IraqiEncoder,
    IraqiMLPClassifier, IraqiResearchPipeline, initialize, positive_probability, train_delta)


def test_fixed_profile_and_backprop_update_roundtrip():
    rng=np.random.default_rng(7)
    frame=pd.DataFrame(rng.normal(size=(64,11)),columns=FEATURES)
    frame['Gender']=np.where(frame.Gender>=0,'M','F')
    X=IraqiEncoder().fit(None).transform(frame)
    y=np.array([0,1]*32)
    initial=initialize()
    assert len(initial)==PARAMETER_COUNT==PROTOCOL['parameterCount']
    assert np.array_equal(initial,initialize())
    delta=train_delta(initial,X,y,1,0)
    assert delta.shape==initial.shape and np.isfinite(delta).all()
    assert np.linalg.norm(delta)<=PROTOCOL['clipNorm']+1e-10
    assert np.linalg.norm(delta)>0
    p=positive_probability(initial+delta,X)
    assert p.shape==(64,) and np.isfinite(p).all() and ((p>=0)&(p<=1)).all()
    model=IraqiResearchPipeline(IraqiEncoder().fit(None),IraqiMLPClassifier().set_parameters(initial+delta))
    assert np.allclose(model.predict_proba(frame)[:,1],p,rtol=0,atol=1e-12)


def test_client_payload_has_no_row_fields():
    fields=set(PROTOCOL)
    assert 'features' in fields and PROTOCOL['excludedColumns']==['ID','No_Pation']
    assert 'raw_rows' not in fields and 'records' not in fields
