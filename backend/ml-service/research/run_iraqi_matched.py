"""Fixed-configuration matched study. No search, early stopping, or test selection."""
import os
for key in ('OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS'): os.environ[key]='1'
import sys,json,hashlib,time,platform,copy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT/'backend/ml-service'),str(Path(__file__).resolve().parent)]
import joblib,numpy as np,pandas as pd
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.metrics import roc_auc_score,average_precision_score,precision_recall_curve,auc
from iraqi_research import load_data,metrics
from app.services import iraqi_profile as neural
from app.services.iraqi_research_profile import PROTOCOL,encoder

OUT=Path(__file__).parent/'runs/iraqi-matched-v1-20261206'
NETWORK=ROOT/'tmp/iraqi-real-stack-EPO6ti'
SEEDS=[20261205,20261206,20261207]
METHODS=['centralized','local_only','iid_fedavg','non_iid_fedavg','selected_http']
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,v):Path(p).write_text(json.dumps(v,indent=2,allow_nan=False),encoding='utf8')
def score(y,p):
    m=metrics(y,p,.5);precision,recall,_=precision_recall_curve(y,p)
    m.update(positive_f1=m['f1'],minority_f1=m['per_class']['N_or_P']['f1-score'],macro_f1=m['per_class']['macro avg']['f1-score'],
        pr_auc_trapezoid=float(auc(recall[::-1],precision[::-1])))
    return m
def loss(y,p):
    p=np.clip(p,1e-15,1-1e-15)
    return float(np.mean(-(y*np.log(p)+(1-y)*np.log(1-p))*np.where(y==0,1.5,1.)))
def partitions(y,groups,rows,seed=42):
    return [rows[t] for _,t in StratifiedGroupKFold(4,shuffle=True,random_state=seed).split(rows,y[rows],groups[rows])]
def non_iid(y,groups,rows):
    # Label-skewed Dirichlet assignment of WHOLE training groups. Feasibility only.
    for attempt in range(100):
        rng=np.random.default_rng(71031+attempt);clients=[[] for _ in range(4)]
        unique=np.unique(groups[rows]);majority={g:int(y[rows[groups[rows]==g]].mean()>=.5) for g in unique}
        for cls in (0,1):
            gs=np.array([g for g in unique if majority[g]==cls]);rng.shuffle(gs)
            shares=rng.dirichlet([.3]*4)
            for g,cid in zip(gs,rng.choice(4,len(gs),p=shares)):clients[cid].extend(rows[groups[rows]==g].tolist())
        if min(map(len,clients))>=20:return [np.asarray(v,dtype=int) for v in clients],attempt
    raise RuntimeError('Predeclared non-IID feasibility constraint failed')
def comm(method,rounds=13):
    if method in ('centralized','local_only'):return {'training_parameter_bytes':0,'scope':'No model exchange; centralized record-transfer cost is not measured.'}
    return {'training_parameter_bytes':rounds*4*2*6081*8,'training_sample_count_bytes':rounds*4*8,
        'final_evaluation_parameter_bytes':4*6081*8,'final_confusion_count_bytes':4*4*8,
        'scope':'Logical float64 model/update payload, one downlink and uplink per client/round. Excludes JSON, HTTP, TLS, retries, credentials and protocol metadata; not measured wire traffic.'}
def quick(y,p):
    pred=p>=.5;tn,fp,fn,tp=np.bincount(2*y+pred,minlength=4);rec=tp/(tp+fn);spec=tn/(tn+fp)
    f=2*tp/(2*tp+fp+fn);nf=2*tn/(2*tn+fp+fn)
    return dict(accuracy=float((tn+tp)/len(y)),precision=float(tp/max(tp+fp,1)),recall=float(rec),specificity=float(spec),
        positive_f1=float(f),minority_f1=float(nf),macro_f1=float((f+nf)/2),balanced_accuracy=float((rec+spec)/2),
        roc_auc=float(roc_auc_score(y,p)),average_precision=float(average_precision_score(y,p)))

def main():
    if OUT.exists():raise SystemExit('Refusing to overwrite an existing study')
    OUT.mkdir(parents=True)
    source=ROOT/'Datasets/Dataset of Diabetes .csv';frozen_path=ROOT/'backend/ml-service/research/runs/iraqi-bounded-v1/splits.json'
    network=json.loads((NETWORK/'combined-final-result.json').read_text());assert network['status']=='passed'
    model_dir=NETWORK/'models'/network['model_id'];pipeline=joblib.load(model_dir/'pipeline.joblib')
    frame,y,groups,audit=load_data(source);record=json.loads(frozen_path.read_text())[0]
    train,test=[np.asarray(record[k]) for k in ('development','test')]
    assert not set(groups[train])&set(groups[test])
    X=encoder().transform(frame[PROTOCOL['features']]);iid=partitions(y,groups,train);test_clients=partitions(y,groups,test)
    skew,attempt=non_iid(y,groups,train)
    protocol={'study':'iraqi-matched-v1-20261206','created_before_training':True,'fixed_network_protocol':PROTOCOL,
        'source_sha256':sha(source),'split_sha256':sha(frozen_path),'model_sha256':sha(model_dir/'pipeline.joblib'),
        'training_seeds':SEEDS,'methods':METHODS,'rounds':13,'threshold':.5,'epochs_per_round':2,
        'centralized_budget':'26 full-data epochs, same Adam reset every two epochs and delta clipping; no model exchange',
        'local_only_budget':'Four independent unaggregated models, each 26 local epochs; route held-out hospital rows to its own model',
        'non_iid':'Whole training groups assigned by label-skew Dirichlet alpha=0.3; seed71031+feasibility attempt; minimum20 records/client',
        'non_iid_feasibility_attempt':attempt,'train_rows':train.tolist(),'test_rows':test.tolist(),
        'iid_train_clients':[v.tolist() for v in iid],'non_iid_train_clients':[v.tolist() for v in skew],
        'test_hospital_assignment':[v.tolist() for v in test_clients],
        'uncertainty':'1,000 paired whole-group bootstrap draws, 95% percentile intervals, seed81821; conditional on frozen split and primary fit. Three fixed initialization/minibatch seeds report training variability separately.',
        'reuse':'IID seed20261205 reuses actual HTTP round weights; selected_http is the same checkpoint/partition, not an independent algorithm.',
        'selection':'No searches, early stopping, threshold fitting, test-based configuration selection or new dataset cleaning.',
        'evaluation_scope':'One previously used frozen outer fold-0; not new cross-validation or external validation.'}
    save(OUT/'protocol.json',protocol) # Predeclared before any fit.
    results=[];predictions={};histories=[];hospital_rows=[]
    def probability(theta,rows):return neural.positive_probability(theta,X[rows],PROTOCOL)
    def record_result(method,seed,p,history,duration,theta=None):
        row={'method':method,'seed':seed,'metrics':score(y[test],p),'training_seconds':duration,'communication':comm(method)}
        results.append(row);predictions[(method,seed)]=p;histories.extend({'method':method,'seed':seed,**h} for h in history)
        for cid,rows in enumerate(test_clients):
            lookup={int(r):i for i,r in enumerate(test)};positions=np.array([lookup[int(r)] for r in rows])
            hospital_rows.append({'method':method,'seed':seed,'hospital':chr(65+cid),'metrics':score(y[rows],p[positions])})
        if theta is not None:np.save(OUT/f'{method}-{seed}-parameters.npy',theta)
        print(json.dumps({'method':method,'seed':seed,'accuracy':row['metrics']['accuracy'],'recall':row['metrics']['recall'],'f1':row['metrics']['f1'],'seconds':duration}),flush=True)
    actual_trace=json.loads((NETWORK/'federation-evidence.json').read_text())['rounds']
    actual_history=[]
    for r in actual_trace:
        t=r['evalMetrics']['federation_trace'];actual_history.append({'round':r['roundNumber'],'train_weighted_bce':loss(y[train],probability(t['global_after'],train)),'seconds':None})
    actual=pipeline.predict_proba(frame.iloc[test][PROTOCOL['features']])[:,1]
    assert score(y[test],actual)['confusion_matrix']==network['network_metrics']['confusion_matrix']
    assert np.array_equal(np.asarray(actual_trace[-1]['evalMetrics']['federation_trace']['global_after']),pipeline.classifier.parameters_)
    record_result('selected_http',SEEDS[0],actual,actual_history,None,pipeline.classifier.parameters_)
    record_result('iid_fedavg',SEEDS[0],actual.copy(),actual_history,None,pipeline.classifier.parameters_)
    for seed in SEEDS:
        config={**PROTOCOL,'seed':seed}
        for method in ('centralized','local_only','iid_fedavg','non_iid_fedavg'):
            if method=='iid_fedavg' and seed==SEEDS[0]:continue
            theta=neural.initialize(seed,PROTOCOL);local=[theta.copy() for _ in range(4)];history=[];started=time.perf_counter()
            clients=skew if method=='non_iid_fedavg' else iid
            for rnd in range(1,14):
                tick=time.perf_counter()
                if method=='centralized':theta+=neural.train_delta(theta,X[train],y[train],rnd,0,config)
                elif method=='local_only':
                    for cid,rows in enumerate(iid):local[cid]+=neural.train_delta(local[cid],X[rows],y[rows],rnd,cid,config)
                else:
                    delta=np.zeros(6081)
                    for cid,rows in enumerate(clients):delta+=len(rows)/len(train)*neural.train_delta(theta,X[rows],y[rows],rnd,cid,config)
                    theta+=delta
                if method=='local_only':
                    yp=np.concatenate([y[rows] for rows in iid]);pp=np.concatenate([probability(local[cid],rows) for cid,rows in enumerate(iid)]);value=loss(yp,pp)
                else:value=loss(y[train],probability(theta,train))
                history.append({'round':rnd,'train_weighted_bce':value,'seconds':time.perf_counter()-tick})
            duration=time.perf_counter()-started
            if method=='local_only':
                lookup={int(r):i for i,r in enumerate(test)};p=np.empty(len(test))
                for cid,rows in enumerate(test_clients):p[[lookup[int(r)] for r in rows]]=probability(local[cid],rows)
                np.save(OUT/f'local_only-{seed}-parameters.npy',np.stack(local))
            else:p=probability(theta,test)
            record_result(method,seed,p,history,duration,None if method=='local_only' else theta)
    # Same bootstrap resamples for all methods, preserving dependent patient/profile groups.
    rng=np.random.default_rng(81821);unique=np.unique(groups[test]);blocks=[np.flatnonzero(groups[test]==g) for g in unique]
    draws=[]
    while len(draws)<1000:
        ids=np.concatenate([blocks[i] for i in rng.integers(len(blocks),size=len(blocks))])
        if len(np.unique(y[test][ids]))==2:draws.append(ids)
    boot={};uncertainty={}
    for method in METHODS:
        vals=[quick(y[test][idx],predictions[(method,SEEDS[0])][idx]) for idx in draws];boot[method]=vals
        uncertainty[method]={k:{'lower':float(np.percentile([v[k] for v in vals],2.5)),'upper':float(np.percentile([v[k] for v in vals],97.5))} for k in vals[0]}
    paired={}
    for other in ('centralized','local_only','non_iid_fedavg'):
        paired[other]={k:{'lower':float(np.percentile([a[k]-b[k] for a,b in zip(boot['selected_http'],boot[other])],2.5)),
            'upper':float(np.percentile([a[k]-b[k] for a,b in zip(boot['selected_http'],boot[other])],97.5))} for k in boot[other][0]}
    stability={m:{k:{'mean':float(np.mean([r['metrics'][k] for r in results if r['method']==m])),
        'sd':float(np.std([r['metrics'][k] for r in results if r['method']==m],ddof=1))} for k in ('accuracy','recall','positive_f1','minority_f1','balanced_accuracy')} for m in METHODS if m!='selected_http'}
    prediction_frame=pd.DataFrame({'source_row':test,'evaluation_group':groups[test],'known_label':y[test]})
    for (method,seed),p in predictions.items():prediction_frame[f'{method}__{seed}']=p
    prediction_frame.to_csv(OUT/'predictions.csv',index=False)
    pd.DataFrame(histories).to_csv(OUT/'convergence.csv',index=False)
    pd.DataFrame([{'method':r['method'],'seed':r['seed'],'training_seconds':r['training_seconds'],**{k:v for k,v in r['metrics'].items() if np.isscalar(v)}} for r in results]).to_csv(OUT/'metrics.csv',index=False)
    distributions={name:[{'hospital':chr(65+i),'records':len(rows),'negative':int((y[rows]==0).sum()),'positive':int(y[rows].sum()),'groups':len(np.unique(groups[rows]))} for i,rows in enumerate(parts)] for name,parts in [('IID',iid),('non-IID',skew)]}
    result={'complete':True,'protocol_sha256':sha(OUT/'protocol.json'),'results':results,'hospital_results':hospital_rows,
        'grouped_bootstrap_95ci':uncertainty,'paired_difference_vs_selected_http_95ci':paired,'three_seed_stability':stability,
        'train_distributions':distributions,'runtime':{'python':platform.python_version(),'numpy':np.__version__},
        'historical_context':{'hba1c_inclusive_and_excluded_untouched':True,'original_report_sha256':sha(ROOT/'docs/benchmarks/iraqi-bounded-v1.json'),
            'separate_cv_fold0_http_scopes':'Do not pool scores or claim the reused IID checkpoint is a separate improved algorithm.'},
        'limitations':['One reused outer test fold, not external validation.','Three seeds are sensitivity checks, not hyperparameter search.',
            'HTTP historical training time and actual wire bytes were not recorded; null is intentional.','Non-IID settings are simulated label-skew groups, not real hospitals.',
            'Grouped intervals account for held-out group dependence, not all training or population uncertainty.']}
    save(OUT/'results.json',result);print(json.dumps({'completed':True,'output':str(OUT)}),flush=True)
if __name__=='__main__':main()
