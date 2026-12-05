"""Public frozen-split fixtures and independent score checks for the real-stack test."""
import hashlib, json, sys, zipfile
from pathlib import Path
import joblib, numpy as np, pandas as pd
from sklearn.model_selection import StratifiedGroupKFold
ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT/'backend/ml-service'), str(ROOT/'backend/ml-service/research')]
from iraqi_research import load_data, metrics
from app.services.iraqi_research_profile import encoder, PROTOCOL, initialize
from app.services.iraqi_profile import PortableIraqiMLP

def prepare(out):
    out.mkdir(parents=True,exist_ok=True)
    frame,y,groups,audit = load_data(ROOT/'Datasets/Dataset of Diabetes .csv')
    frozen = json.loads((ROOT/'backend/ml-service/research/runs/iraqi-bounded-v1/splits.json').read_text())[0]
    dev,test = [np.array(frozen[k]) for k in ('development','test')]
    assert not set(groups[dev]) & set(groups[test])
    # Exact frozen public research encoder parity, with no fitting in this test.
    reference = joblib.load(ROOT/'backend/ml-service/research/runs/iraqi-bounded-v1/with_hba1c/selected-fold0.joblib')
    assert np.array_equal(encoder().transform(frame[PROTOCOL['features']]),reference['encoder'].transform(frame))
    reference_pipeline=joblib.load(ROOT/'backend/ml-service/research/runs/iraqi-final-v1/pipeline.joblib')
    assert np.array_equal(encoder().transform(frame[PROTOCOL['features']]),reference_pipeline.encoder.transform(frame[PROTOCOL['features']]))
    initial=initialize(); (out/'initial.json').write_text(json.dumps(initial.tolist()))
    assignments=[]
    for subset in (dev,test):
        assignments.append([subset[t] for _,t in StratifiedGroupKFold(4,shuffle=True,random_state=42).split(frame.iloc[subset],y[subset],groups[subset])])
    counts=[]
    for i in range(4):
        train,heldout=assignments[0][i],assignments[1][i]
        rows=np.concatenate([train,heldout]);csv=out/f'hospital-{i}.csv';frame.iloc[rows].to_csv(csv,index=False)
        manifest={'csv_sha256':hashlib.sha256(csv.read_bytes()).hexdigest(),'train':list(range(len(train))),
            'validation':[],'test':list(range(len(train),len(rows))),'fixed_schedule_no_validation':True,
            'scope':'Frozen outer fold-0 development/test; fixed 13 rounds, no selection on test'}
        (out/f'hospital-{i}.split.json').write_text(json.dumps(manifest))
        counts.append({'train':len(train),'test':len(heldout)})
    # Browser batch fixtures are deliberately small unique public examples, not the benchmark.
    batch=frame.iloc[test].drop_duplicates(PROTOCOL['features']).head(24)[PROTOCOL['features']+['CLASS']]
    batch.to_csv(out/'batch.csv',index=False)
    with zipfile.ZipFile(out/'groups.zip','w') as z:
        z.writestr('group-a.csv',batch.iloc[:12].to_csv(index=False));z.writestr('group-b.csv',batch.iloc[12:].to_csv(index=False))
    probe=frame.iloc[test[0]][PROTOCOL['features']].to_dict()
    (out/'fixtures.json').write_text(json.dumps({'counts':counts,'probe':probe,'test_rows':len(test),'encoder_exact_parity':True,
        'source_sha256':hashlib.sha256((ROOT/'Datasets/Dataset of Diabetes .csv').read_bytes()).hexdigest(),'protocol':PROTOCOL}))

def evaluate(out, model):
    pipeline=joblib.load(model/'pipeline.joblib');metadata=json.loads((model/'metadata.json').read_text())
    frame,y,groups,_=load_data(ROOT/'Datasets/Dataset of Diabetes .csv')
    test=np.array(json.loads((ROOT/'backend/ml-service/research/runs/iraqi-bounded-v1/splits.json').read_text())[0]['test'])
    probabilities=pipeline.predict_proba(frame.iloc[test][PROTOCOL['features']])[:,1]
    observed=metrics(y[test],probabilities,PROTOCOL['decisionThreshold'])
    saved_params=np.array(metadata['training_config']['final_parameters'])
    from app.services.iraqi_research_profile import positive_probability
    assert np.array_equal(probabilities,positive_probability(saved_params,encoder().transform(frame.iloc[test][PROTOCOL['features']])))
    assert np.array_equal(probabilities,joblib.load(model/'pipeline.joblib').predict_proba(frame.iloc[test][PROTOCOL['features']])[:,1])
    observed.update(evaluation_scope='Actual four-process HTTP FedAvg; frozen outer fold-0 groups; public reference development encoder; no test selection',
        model_id=metadata['model_id'],protocol_id=PROTOCOL['id'],prediction_reload_parity=True,encoder_exact_parity=True)
    (out/'network-evaluation.json').write_text(json.dumps(observed,indent=2))

if __name__=='__main__':
    output=Path(sys.argv[2])
    if sys.argv[1]=='prepare':prepare(output)
    else:evaluate(output,Path(sys.argv[3]))
