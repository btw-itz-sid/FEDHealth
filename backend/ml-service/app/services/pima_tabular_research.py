"""Offline feature-token attention and differentiable trees with exact FedAvg.

These are explicitly specified research variants, not exact reproductions of
FT-Transformer, NODE or the soft-tree distillation paper. No serving imports.
"""
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from .pima_development_research import get_vector,set_vector
from .early_stage_research import four_client_partition
from .aggregation_service import ClientUpdate,aggregate_updates


class AttentionBlock(nn.Module):
    def __init__(self,width,heads,dropout):
        super().__init__()
        self.norm1=nn.LayerNorm(width)
        self.attention=nn.MultiheadAttention(width,heads,dropout=dropout,batch_first=True)
        self.norm2=nn.LayerNorm(width)
        self.ff=nn.Sequential(nn.Linear(width,2*width),nn.GELU(),nn.Dropout(dropout),nn.Linear(2*width,width))
        self.drop=nn.Dropout(dropout)

    def forward(self,x):
        normalized=self.norm1(x)
        x=x+self.drop(self.attention(normalized,normalized,normalized,need_weights=False)[0])
        return x+self.drop(self.ff(self.norm2(x)))


class FeatureTokenClassifier(nn.Module):
    def __init__(self,features,width,heads,dropout):
        super().__init__()
        self.feature_weight=nn.Parameter(torch.randn(features,width)/np.sqrt(width))
        self.feature_bias=nn.Parameter(torch.randn(features,width)*.02)
        self.cls=nn.Parameter(torch.randn(1,1,width)*.02)
        self.block=AttentionBlock(width,heads,dropout)
        self.head=nn.Sequential(nn.LayerNorm(width),nn.ReLU(),nn.Linear(width,1))

    def forward(self,x):
        tokens=x[:,:,None]*self.feature_weight[None,:,:]+self.feature_bias[None,:,:]
        tokens=torch.cat([self.cls.expand(len(x),-1,-1),tokens],dim=1)
        return self.head(self.block(tokens)[:,0]).ravel()


class SoftTreeClassifier(nn.Module):
    """Oblivious-depth oblique soft splits, expected leaf logits, mean over trees."""
    def __init__(self,features,trees,depth):
        super().__init__()
        if trees<1 or not 1<=depth<=6:raise ValueError('Invalid soft tree shape')
        weights=torch.randn(trees,depth,features)*.02
        selected=torch.randint(features,(trees,depth))
        weights.scatter_(2,selected[:,:,None],1.)
        self.weights=nn.Parameter(weights)
        self.threshold=nn.Parameter(torch.randn(trees,depth)*.5)
        self.log_temperature=nn.Parameter(torch.zeros(trees,depth))
        self.leaves=nn.Parameter(torch.randn(trees,2**depth)*.1)
        self.bias=nn.Parameter(torch.zeros(1))
        bits=((torch.arange(2**depth)[:,None]>>torch.arange(depth))&1).float()
        self.register_buffer('bits',bits)

    def routing(self,x):
        logits=torch.einsum('nf,tdf->ntd',x,self.weights)-self.threshold
        gates=torch.sigmoid(logits*(F.softplus(self.log_temperature)+.001))
        choices=torch.where(self.bits[None,None,:,:]>0,gates[:,:,None,:],1-gates[:,:,None,:])
        return choices.prod(dim=-1)

    def forward(self,x):
        return (self.routing(x)*self.leaves[None,:,:]).sum(dim=-1).mean(dim=-1)+self.bias


def make_model(features,cfg):
    if cfg['kind']=='tokens':return FeatureTokenClassifier(features,cfg['width'],cfg['heads'],cfg['dropout'])
    if cfg['kind']=='trees':return SoftTreeClassifier(features,cfg['trees'],cfg['depth'])
    raise ValueError('Unknown tabular architecture')


def probabilities(theta,x,cfg):
    m=make_model(x.shape[1],cfg);set_vector(m,theta);m.eval()
    with torch.no_grad():return torch.sigmoid(m(torch.tensor(x,dtype=torch.float32))).numpy().astype(float)


def train(x,y,cfg,seed,checkpoints,federated=True):
    x=np.asarray(x,dtype=np.float32);y=np.asarray(y,dtype=np.float32)
    if x.ndim!=2 or not np.isfinite(x).all() or y.shape!=(len(x),) or not np.isin(y,[0,1]).all():
        raise ValueError('Expected finite tabular data with aligned binary labels')
    torch.set_num_threads(1);torch.manual_seed(seed);torch.use_deterministic_algorithms(True)
    model=make_model(x.shape[1],cfg)
    prior=float(np.clip(y.mean(),1e-5,1-1e-5));log_odds=float(np.log(prior/(1-prior)))
    with torch.no_grad():
        if cfg['kind']=='trees':model.bias.fill_(log_odds)
        else:model.head[-1].bias.fill_(log_odds)
    theta=get_vector(model)
    parts=four_client_partition(y.astype(int),seed) if federated else [np.arange(len(y))]
    models=[make_model(x.shape[1],cfg) for _ in parts]
    optimizers=[torch.optim.AdamW(m.parameters(),lr=cfg['lr'],weight_decay=cfg['decay']) for m in models]
    tensors=[(torch.tensor(x[p]),torch.tensor(y[p])) for p in parts]
    loss_fn=nn.BCEWithLogitsLoss(pos_weight=torch.tensor(float(cfg['positive_weight'])))
    results={};loss_log=[]
    for rnd in range(1,max(checkpoints)+1):
        updates=[];local_losses=[]
        for cid,(m,opt,rows,(tx,ty)) in enumerate(zip(models,optimizers,parts,tensors)):
            set_vector(m,theta);m.train();opt.zero_grad(set_to_none=True)
            loss=loss_fn(m(tx),ty);loss.backward();nn.utils.clip_grad_norm_(m.parameters(),5.);opt.step()
            local_losses.append(float(loss.detach()))
            delta=get_vector(m)-theta;norm=float(np.linalg.norm(delta))
            if norm>5.:delta*=5./norm
            updates.append(ClientUpdate(cid,len(rows),delta))
        theta,trace=aggregate_updates(theta,updates,[str(i) for i in range(len(theta))],round_number=rnd)
        if rnd in checkpoints:
            loss_log.append(dict(round=rnd,client_pre_step_bce=local_losses))
            results[rnd]=dict(parameters=theta.copy(),trace=trace,loss_log=list(loss_log))
    return results
