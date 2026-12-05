"""Offline token follow-up: omit first attention norm, balance embedding bias.

Source design details checked in official RTDL code (blob7e10435e6610536a32e00002
c217eab90b5f51b4). This remains our small model/training procedure, not an exact
reproduction of the paper. Frozen v1 modules are not changed.
"""
import numpy as np
import torch
from torch import nn
from .pima_tabular_research import FeatureTokenClassifier
from .pima_development_research import get_vector,set_vector
from .early_stage_research import four_client_partition
from .aggregation_service import ClientUpdate,aggregate_updates


class RefinedFeatureTokens(FeatureTokenClassifier):
    def __init__(self,features,width,heads,dropout):
        super().__init__(features,width,heads,dropout)
        self.block.norm1=nn.Identity()
        bound=width**-.5
        nn.init.uniform_(self.feature_weight,-bound,bound)
        nn.init.uniform_(self.feature_bias,-bound,bound)
        nn.init.uniform_(self.cls,-bound,bound)


def probabilities(theta,x,cfg):
    m=RefinedFeatureTokens(x.shape[1],cfg['width'],cfg['heads'],cfg['dropout']);set_vector(m,theta);m.eval()
    with torch.no_grad():return torch.sigmoid(m(torch.tensor(x,dtype=torch.float32))).numpy().astype(float)


def train(x,y,cfg,seed,checkpoints,federated=True):
    x=np.asarray(x,dtype=np.float32);y=np.asarray(y,dtype=np.float32)
    if x.ndim!=2 or not np.isfinite(x).all() or y.shape!=(len(x),) or not np.isin(y,[0,1]).all():raise ValueError('Invalid feature-token training data')
    torch.set_num_threads(1);torch.manual_seed(seed);torch.use_deterministic_algorithms(True)
    model=RefinedFeatureTokens(x.shape[1],cfg['width'],cfg['heads'],cfg['dropout'])
    prior=float(np.clip(y.mean(),1e-5,1-1e-5))
    with torch.no_grad():model.head[-1].bias.fill_(np.log(prior/(1-prior)))
    theta=get_vector(model)
    parts=four_client_partition(y.astype(int),seed) if federated else [np.arange(len(y))]
    models=[RefinedFeatureTokens(x.shape[1],cfg['width'],cfg['heads'],cfg['dropout']) for _ in parts]
    optimizers=[torch.optim.AdamW(m.parameters(),lr=cfg['lr'],weight_decay=cfg['decay']) for m in models]
    tensors=[(torch.tensor(x[p]),torch.tensor(y[p])) for p in parts]
    loss_fn=nn.BCEWithLogitsLoss(pos_weight=torch.tensor(float(cfg['positive_weight'])))
    results={};loss_log=[]
    for rnd in range(1,max(checkpoints)+1):
        updates=[];losses=[]
        for cid,(m,opt,rows,(tx,ty)) in enumerate(zip(models,optimizers,parts,tensors)):
            set_vector(m,theta);m.train();opt.zero_grad(set_to_none=True)
            loss=loss_fn(m(tx),ty);loss.backward();nn.utils.clip_grad_norm_(m.parameters(),5.);opt.step();losses.append(float(loss.detach()))
            delta=get_vector(m)-theta;norm=float(np.linalg.norm(delta))
            if norm>5:delta*=5/norm
            updates.append(ClientUpdate(cid,len(rows),delta))
        theta,trace=aggregate_updates(theta,updates,[str(i) for i in range(len(theta))],round_number=rnd)
        if rnd in checkpoints:
            loss_log.append(dict(round=rnd,client_pre_step_bce=losses))
            results[rnd]=dict(parameters=theta.copy(),trace=trace,loss_log=list(loss_log))
    return results
