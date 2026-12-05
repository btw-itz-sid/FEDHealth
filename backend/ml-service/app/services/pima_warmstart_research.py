"""Offline FedAvg linear warm start plus a zero-output neural residual branch."""
import numpy as np
import torch
from torch import nn
from .pima_development_research import ResidualClassifier,get_vector,set_vector
from .early_stage_research import four_client_partition
from .aggregation_service import ClientUpdate,aggregate_updates


class WarmResidualClassifier(nn.Module):
    def __init__(self,features,width,dropout):
        super().__init__()
        self.linear=nn.Linear(features,1)
        self.residual=ResidualClassifier(features,width,dropout)
        nn.init.zeros_(self.residual.network[-1].weight)
        nn.init.zeros_(self.residual.network[-1].bias)
    def forward(self,x):return self.linear(x).ravel()+self.residual(x)


def initialize(features,cfg,linear_theta,seed):
    torch.manual_seed(seed)
    m=WarmResidualClassifier(features,cfg['width'],cfg['dropout'])
    with torch.no_grad():
        m.linear.weight.copy_(torch.tensor(linear_theta[:-1].reshape(1,-1),dtype=torch.float32))
        m.linear.bias.copy_(torch.tensor(linear_theta[-1:],dtype=torch.float32))
    return get_vector(m)


def probabilities(theta,x,cfg):
    m=WarmResidualClassifier(x.shape[1],cfg['width'],cfg['dropout']);set_vector(m,theta);m.eval()
    with torch.no_grad():return torch.sigmoid(m(torch.tensor(x,dtype=torch.float32))).numpy().astype(float)


def train(x,y,cfg,seed,linear_theta,checkpoints):
    torch.set_num_threads(1);torch.manual_seed(seed);torch.use_deterministic_algorithms(True)
    x=np.asarray(x,dtype=np.float32);y=np.asarray(y,dtype=np.float32)
    if x.ndim!=2 or not np.isfinite(x).all() or y.shape!=(len(x),) or not np.isin(y,[0,1]).all():raise ValueError('Invalid warm-start training data')
    theta=initialize(x.shape[1],cfg,linear_theta,seed)
    parts=four_client_partition(y.astype(int),seed)
    models=[WarmResidualClassifier(x.shape[1],cfg['width'],cfg['dropout']) for _ in parts]
    optimizers=[torch.optim.AdamW(m.parameters(),lr=cfg['lr'],weight_decay=cfg['decay']) for m in models]
    criterion=nn.BCEWithLogitsLoss(pos_weight=torch.tensor(cfg['positive_weight']))
    rngs=[np.random.default_rng([seed,cid,61207]) for cid in range(4)]
    tensors=[(torch.tensor(x[p]),torch.tensor(y[p])) for p in parts];results={}
    for rnd in range(1,max(checkpoints)+1):
        updates=[]
        for cid,(m,opt,part,(tx,ty),rng) in enumerate(zip(models,optimizers,parts,tensors,rngs)):
            set_vector(m,theta);m.train();order=rng.permutation(len(part))
            for start in range(0,len(part),32):
                batch=order[start:start+32];opt.zero_grad(set_to_none=True)
                loss=criterion(m(tx[batch]),ty[batch]);loss.backward();nn.utils.clip_grad_norm_(m.parameters(),5.);opt.step()
            delta=get_vector(m)-theta;norm=float(np.linalg.norm(delta))
            if norm>5:delta*=5/norm
            updates.append(ClientUpdate(cid,len(part),delta))
        theta,trace=aggregate_updates(theta,updates,[str(i) for i in range(len(theta))],round_number=rnd)
        if rnd in checkpoints:results[rnd]=dict(parameters=theta.copy(),trace=trace)
    return results
