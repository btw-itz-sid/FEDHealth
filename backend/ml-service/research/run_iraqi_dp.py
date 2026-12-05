"""Three predeclared Opacus experiments; no tuning, checkpoint selection or release.

Accounting is CONDITIONAL on fixed public routing/split metadata. This is not an
end-to-end privacy guarantee for the dataset construction or existing SHAP files.
"""
import os
for key in ('OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS'):
    os.environ[key] = '1'
import sys, json, hashlib, time, argparse, warnings
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT/'backend/ml-service'), str(Path(__file__).parent)]
extra = ROOT/'tmp/torch-research-deps'
if extra.exists(): sys.path.insert(0, str(extra))
import numpy as np
import pandas as pd
import torch
from torch import nn
from torch.utils.data import TensorDataset, DataLoader
from opacus import PrivacyEngine
from opacus.accountants import RDPAccountant
import opacus
from app.services.iraqi_profile import IraqiEncoder, CENTERS, SCALES, initialize, _unpack
from app.services.iraqi_research_profile import PROTOCOL
from iraqi_research import load_data
from run_iraqi_matched import score, quick

NOISE = (0.8, 1.2, 2.0)  # Fixed before any DP fit. All results reported.
DELTA = 1e-5
OUT = Path(__file__).parent/'runs/iraqi-dp-v1-20261206'

def save(p, obj):
    Path(p).write_text(json.dumps(obj, indent=2, allow_nan=False), encoding='utf8')

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def fixed_encoder():
    # Fixed, pre-existing v1 engineering coordinates; no empirical fitting or quantiles.
    knots = CENTERS[None, 1:] + np.array([-1., -.5, 0., .5, 1.])[:, None]*SCALES[None, 1:]
    return IraqiEncoder(centers=CENTERS.tolist(), scales=SCALES.tolist(), knots=knots.tolist()).fit()

def model(theta=None):
    net = nn.Sequential(nn.Linear(61,64), nn.ReLU(), nn.Linear(64,32), nn.ReLU(), nn.Linear(32,1))
    if theta is not None:
        with torch.no_grad():
            for layer, (w,b) in zip((m for m in net if isinstance(m,nn.Linear)), _unpack(theta, PROTOCOL)):
                layer.weight.copy_(torch.tensor(w,dtype=torch.float32));layer.bias.copy_(torch.tensor(b,dtype=torch.float32))
    assert sum(p.numel() for p in net.parameters()) == 6081
    return net

def vector(net):
    return np.concatenate([p.detach().cpu().numpy().ravel() for p in net.parameters()]).astype(np.float64)

def set_vector(net, v):
    with torch.no_grad():
        pos=0
        for p in net.parameters():
            size=p.numel();p.copy_(torch.tensor(v[pos:pos+size].reshape(tuple(p.shape)),dtype=p.dtype));pos+=size
    assert pos==6081

def predict(net, X):
    net.eval()
    with torch.no_grad(): return torch.sigmoid(net(torch.tensor(X,dtype=torch.float32))).numpy().ravel().astype(float)

def entropy_generator():
    # Noise/sampling seed is never persisted or published. Not a cryptographic RNG.
    g=torch.Generator();g.manual_seed(int.from_bytes(os.urandom(8),'little')%(2**63-1));return g

def epsilon(accountant): return float(accountant.get_epsilon(delta=DELTA))

def main():
    torch.set_num_threads(1)
    if OUT.exists(): raise SystemExit('Refusing to overwrite DP research artifacts')
    OUT.mkdir(parents=True)
    source=ROOT/'Datasets/Dataset of Diabetes .csv'
    f,y,groups,audit=load_data(source)
    matched=json.loads((Path(__file__).parent/'runs/iraqi-matched-v1-20261206/protocol.json').read_text(encoding='utf8'))
    train=np.array(matched['train_rows']);test=np.array(matched['test_rows'])
    # Public frozen hospital routing is side information, not a DP partition algorithm.
    clients=[np.array(v) for v in matched['iid_train_clients']]
    assert not set(groups[train]) & set(groups[test])
    assert sorted(np.concatenate(clients).tolist())==sorted(train.tolist())
    enc=fixed_encoder();X=enc.transform(f[PROTOCOL['features']])
    protocol=dict(study='iraqi-dp-v1-20261206',created_before_training=True,
        noise_multipliers=list(NOISE),delta=DELTA,max_grad_norm=1.0,rounds=13,local_epochs=2,
        architecture=[61,64,32,1],parameters=6081,batch_size=32,optimizer='Adam on DP-SGD clipped/noised gradients',
        learning_rate=.003,negative_loss_weight=1.5,l2=.0001,postprocess_delta_clip=5.,threshold=.5,
        public_initialization_seed=20261205,private_noise_seeds_released=False,secure_mode=False,
        sampling='Independent Poisson inclusion on each local step; q=1/ceil(client_records/32), including empty batches',
        dataset_sha256=sha(source),cohort_protocol_sha256=sha(Path(__file__).parent/'runs/iraqi-matched-v1-20261206/protocol.json'),
        train_rows=train.tolist(),test_rows=test.tolist(),hospital_rows=[r.tolist() for r in clients],
        encoder=dict(id='iraqi-data-independent-hinges-dp-v1',centers=enc.centers_.tolist(),scales=enc.scales_.tolist(),knots=enc.knots_.tolist(),fitted_on_records=False),
        privacy_unit='One training record, not one patient',
        adjacency='Add/remove one record at a fixed public hospital, conditional on public split/routing. Counts and sample-weighted aggregation are frozen public protocol side information; membership/count secrecy is outside this experiment.',
        threat='Coordinator observes every local DP update and all global rounds; honest clients clip/noise correctly. No secure aggregation, malicious-client protection or client-level DP.',
        composition='Sequential local steps over all13rounds; parallel across fixed disjoint hospitals; sequential across all THREE published runs at the same delta using merged RDP histories.',
        scope='Conditional training-mechanism accountant only. Existing label-dependent/grouped public cohort construction is NOT privatized. Raw public test metrics are postprocessing using unprotected held-out data. Existing non-private models and SHAP references are outside this guarantee. No end-to-end or cryptographic production privacy claim.',
        baseline_not_strictly_matched='Same architecture/schedule/cohort/loss/Adam learning rate, but baseline uses data-fitted quantile encoder, ordinary shuffled batches and NumPy float64. DP uses data-independent hinges, Poisson sampling, per-example clipping and PyTorch float32.',
        execution='Four distinct client models and privacy engines orchestrated locally. DP experiment is offline simulation, NOT the independently verified non-private HTTP workflow.',
        release_policy='Inactive offline candidates only; no API registry activation, no DP SHAP background release; retain all three without choosing by test score.')
    save(OUT/'protocol.json',protocol)
    all_results=[];histories=[];prediction_frame=pd.DataFrame({'source_row':test,'evaluation_group':groups[test],'known_label':y[test]})
    accountants_by_config=[]
    theta0=initialize(20261205,PROTOCOL)
    for sigma in NOISE:
        started=time.perf_counter();global_theta=theta0.copy();local=[];engines=[];qs=[]
        for rows in clients:
            net=model(theta0);optim=torch.optim.Adam(net.parameters(),lr=.003,weight_decay=.0001)
            loader=DataLoader(TensorDataset(torch.tensor(X[rows]),torch.tensor(y[rows],dtype=torch.float32)),batch_size=32,generator=entropy_generator())
            engine=PrivacyEngine(accountant='rdp',secure_mode=False)
            net,optim,loader=engine.make_private(module=net,optimizer=optim,data_loader=loader,noise_multiplier=sigma,max_grad_norm=1.,noise_generator=entropy_generator(),poisson_sampling=True)
            local.append((net,optim,loader));engines.append(engine);qs.append(float(loader.sample_rate))
        max_aggregation_error=0.
        for rnd in range(1,14):
            deltas=[];eps=[]
            for cid,(net,optim,loader) in enumerate(local):
                set_vector(net._module,global_theta);optim.original_optimizer.state.clear();net.train()
                for _ in range(2):
                    for xb,yb in loader:
                        optim.zero_grad()
                        logits=net(xb).flatten()
                        # Empty Poisson batches still receive a noise-only optimizer step.
                        losses=nn.functional.binary_cross_entropy_with_logits(logits,yb,reduction='none')
                        loss=(losses*torch.where(yb==0,1.5,1.)).mean() if len(yb) else logits.sum()
                        loss.backward();optim.step()
                delta=vector(net._module)-global_theta
                norm=float(np.linalg.norm(delta));delta*=min(1.,5./max(norm,1e-12));deltas.append(delta)
                eps.append(epsilon(engines[cid].accountant))
            weighted=sum(len(rows)/len(train)*d for rows,d in zip(clients,deltas))
            after=global_theta+weighted
            reconstructed=global_theta+np.sum(np.stack(deltas)*np.array([len(r)/len(train) for r in clients])[:,None],axis=0)
            max_aggregation_error=max(max_aggregation_error,float(np.max(np.abs(after-reconstructed))))
            global_theta=after;probe=model(global_theta);p=predict(probe,X[test]);m=score(y[test],p)
            # Only public held-out loss/utility released. No unnoised training loss.
            histories.append(dict(noise_multiplier=sigma,round=rnd,epsilon=max(eps),client_epsilon=eps,
                public_test_log_loss=m['log_loss'],public_test_accuracy=m['accuracy'],public_test_recall=m['recall']))
        duration=time.perf_counter()-started;net=model(global_theta);p=predict(net,X[test]);m=score(y[test],p)
        checkpoint=OUT/f'dp-noise-{sigma:.1f}.pt'
        torch.save({'state_dict':net.state_dict(),'architecture':[61,64,32,1],'encoder':protocol['encoder'],'threshold':.5,'protocol_sha256':sha(OUT/'protocol.json')},checkpoint)
        restored=model();restored.load_state_dict(torch.load(checkpoint,weights_only=True)['state_dict'])
        parity=float(np.max(np.abs(predict(restored,X[test])-p)));assert parity==0
        accs=[engine.accountant for engine in engines];accountants_by_config.append(accs)
        client_accounting=[dict(hospital=chr(65+i),records=len(clients[i]),sample_rate=qs[i],steps=sum(h[2] for h in a.history),epsilon=epsilon(a),history=[list(h) for h in a.history]) for i,a in enumerate(accs)]
        result=dict(method=f'dp_fedavg_noise_{sigma:.1f}',noise_multiplier=sigma,metrics=m,epsilon=max(epsilon(a) for a in accs),delta=DELTA,
            training_seconds=duration,communication=dict(training_parameter_bytes=13*4*2*6081*8,scope='Logical float64 serialization budget equivalent to network protocol; offline run does not send HTTP traffic.'),
            client_accounting=client_accounting,checkpoint=str(checkpoint.relative_to(ROOT)),checkpoint_sha256=sha(checkpoint),
            prediction_reload_max_error=parity,aggregation_max_error=max_aggregation_error,status='inactive_offline_research_candidate')
        save(OUT/f'dp-noise-{sigma:.1f}.candidate.json',result);all_results.append(result)
        prediction_frame[result['method']]=p
        print(json.dumps({k:result[k] for k in ('method','epsilon','training_seconds')}|{'metrics':m}),flush=True)
    combined=[]
    for cid in range(4):
        a=RDPAccountant()
        for config in accountants_by_config: a.history.extend(config[cid].history)
        combined.append(dict(hospital=chr(65+cid),epsilon=epsilon(a),delta=DELTA,steps=sum(h[2] for h in a.history)))
    # Conditional grouped test uncertainty, not uncertainty over DP noise draws.
    from run_iraqi_matched import SEEDS
    rng=np.random.default_rng(81821);unique=np.unique(groups[test]);blocks=[np.flatnonzero(groups[test]==g) for g in unique]
    draws=[]
    while len(draws)<1000:
        ids=np.concatenate([blocks[i] for i in rng.integers(len(blocks),size=len(blocks))])
        if len(np.unique(y[test][ids]))==2: draws.append(ids)
    ci={}
    for r in all_results:
        values=[quick(y[test][ids],prediction_frame[r['method']].to_numpy()[ids]) for ids in draws]
        ci[r['method']]={k:dict(lower=float(np.percentile([v[k] for v in values],2.5)),upper=float(np.percentile([v[k] for v in values],97.5))) for k in values[0]}
    prediction_frame.to_csv(OUT/'predictions.csv',index=False)
    pd.DataFrame(histories).to_json(OUT/'convergence.json',orient='records',indent=2)
    save(OUT/'results.json',dict(complete=True,results=all_results,combined_three_runs=dict(epsilon=max(r['epsilon'] for r in combined),delta=DELTA,clients=combined),
        grouped_bootstrap_95ci=ci,privacy_claim='Conditional mechanism accounting / noise-utility study; no end-to-end private data pipeline or cryptographic security guarantee',
        runtime=dict(torch=torch.__version__,opacus=opacus.__version__,numpy=np.__version__),protocol_sha256=sha(OUT/'protocol.json')))
    print(json.dumps({'complete':True,'combined_three_run_epsilon':max(r['epsilon'] for r in combined)}),flush=True)

if __name__=='__main__': main()
