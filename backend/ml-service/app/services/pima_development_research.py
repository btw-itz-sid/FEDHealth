"""Offline development screening: federated imputation, splines and residual MLP.

Only training-client sufficient statistics establish the imputation model. Those
statistics are disclosed in this simulation; there is no secure aggregation/DP.
The disease label is never an imputation feature or fitting input.
"""
import numpy as np
import torch
from torch import nn
from torch.nn.utils import parameters_to_vector, vector_to_parameters
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.preprocessing import SplineTransformer
from .pima_cv_research import PimaMomentEncoder
from .early_stage_research import four_client_partition
from .aggregation_service import ClientUpdate, aggregate_updates


class DevelopmentEncoder(TransformerMixin, BaseEstimator):
    def __init__(self, imputation='mean', representation='base', ridge=1., iterations=10):
        self.imputation, self.representation = imputation, representation
        self.ridge, self.iterations = ridge, iterations

    def fit_clients(self, clients):
        if (self.imputation not in ('mean','ridge')
                or self.representation not in ('base','spline','spline_interactions')
                or not np.isfinite(self.ridge) or self.ridge<=0
                or not isinstance(self.iterations,int) or not 1<=self.iterations<=20):
            raise ValueError('Invalid development encoder settings')
        raw=[PimaMomentEncoder.prepare(x) for x in clients]
        if not raw or any(not len(x) for x in raw):raise ValueError('Nonempty training clients required')
        self.moments_=PimaMomentEncoder().fit_clients(clients)
        self.observed_min_=np.min([np.min(np.where(np.isnan(x),np.inf,x),axis=0) for x in raw],axis=0)
        self.observed_max_=np.max([np.max(np.where(np.isnan(x),-np.inf,x),axis=0) for x in raw],axis=0)
        self.low_=np.clip((self.observed_min_-self.moments_.mean_)/self.moments_.scale_,-4,4)
        self.high_=np.clip((self.observed_max_-self.moments_.mean_)/self.moments_.scale_,-4,4)
        self.low_=np.where(np.isfinite(self.low_),self.low_,0.)
        self.high_=np.where(np.isfinite(self.high_),self.high_,0.)
        masks=[np.isnan(a) for a in raw]
        zs=[np.where(m,0.,(a-self.moments_.mean_)/self.moments_.scale_) for a,m in zip(raw,masks)]
        self.steps_=[]
        if self.imputation=='ridge':
            for iteration in range(self.iterations):
                for col in range(8):
                    others=[i for i in range(8) if i!=col]
                    gram=np.zeros((8,8));response=np.zeros(8);count=0
                    for z,missing in zip(zs,masks):
                        observed=~missing[:,col]
                        design=np.column_stack([np.clip(z[observed][:,others],-4,4),np.ones(observed.sum())])
                        target=np.clip(z[observed,col],-4,4)
                        gram+=design.T@design;response+=design.T@target;count+=int(observed.sum())
                    if count<2:continue
                    penalty=np.eye(8)*self.ridge;penalty[-1,-1]=0.
                    coefficients=np.linalg.solve(gram+penalty,response)
                    self.steps_.append(dict(iteration=iteration,column=col,coefficients=coefficients,
                        observed_count=count))
                    for z,missing in zip(zs,masks):
                        rows=missing[:,col]
                        design=np.column_stack([np.clip(z[rows][:,others],-4,4),np.ones(rows.sum())])
                        z[rows,col]=np.clip(design@coefficients,self.low_[col],self.high_[col])
        # Explicit public knots: no sample-derived quantiles, labels or landmarks.
        self.spline_=SplineTransformer(degree=2,knots=np.tile(np.linspace(-3,3,5)[:,None],(1,8)),
            include_bias=False,extrapolation='constant').fit(np.zeros((2,8)))
        self.n_features_in_=8
        return self

    def fit(self,X,y=None):
        return self.fit_clients([X])

    def transform(self,X):
        raw=PimaMomentEncoder.prepare(X);missing=np.isnan(raw)
        z=np.where(missing,0.,(raw-self.moments_.mean_)/self.moments_.scale_)
        for step in self.steps_:
            col=step['column'];others=[i for i in range(8) if i!=col];rows=missing[:,col]
            design=np.column_stack([np.clip(z[rows][:,others],-4,4),np.ones(rows.sum())])
            z[rows,col]=np.clip(design@step['coefficients'],self.low_[col],self.high_[col])
        z=np.clip(z,-4,4);features=[z,missing.astype(float)]
        if self.representation!='base':features.append(self.spline_.transform(z))
        if self.representation=='spline_interactions':
            # All 28 pairwise numeric products, fixed without label selection.
            features.append(np.column_stack([z[:,a]*z[:,b]/4 for a in range(8) for b in range(a+1,8)]))
        return np.column_stack(features).astype(np.float32)


def fit_encoder(x,y,cfg,seed):
    parts=four_client_partition(y,seed)
    return DevelopmentEncoder(cfg['imputation'],cfg['representation']).fit_clients([x[p] for p in parts])


class ResidualBlock(nn.Module):
    def __init__(self,width,dropout):
        super().__init__()
        self.branch=nn.Sequential(nn.LayerNorm(width),nn.Linear(width,2*width),
            nn.SiLU(),nn.Dropout(dropout),nn.Linear(2*width,width))
    def forward(self,x):return x+self.branch(x)


class ResidualClassifier(nn.Module):
    def __init__(self,features,width=32,dropout=.1):
        super().__init__()
        self.network=nn.Sequential(nn.Linear(features,width),ResidualBlock(width,dropout),
            ResidualBlock(width,dropout),nn.LayerNorm(width),nn.SiLU(),nn.Linear(width,1))
    def forward(self,x):return self.network(x).ravel()


def get_vector(model):
    return parameters_to_vector(model.parameters()).detach().cpu().numpy().astype(np.float64).copy()


def set_vector(model,theta):
    theta=np.asarray(theta,dtype=float)
    if theta.ndim!=1 or len(theta)!=sum(p.numel() for p in model.parameters()) or not np.isfinite(theta).all():
        raise ValueError('Incompatible residual parameter vector')
    vector_to_parameters(torch.tensor(theta,dtype=torch.float32),model.parameters())


def residual_probabilities(theta,x,cfg):
    model=ResidualClassifier(x.shape[1],cfg['width'],cfg['dropout']);set_vector(model,theta);model.eval()
    with torch.no_grad():return torch.sigmoid(model(torch.tensor(x,dtype=torch.float32))).numpy().astype(float)


def residual_snapshots(x,y,cfg,seed,checkpoints):
    x=np.asarray(x,dtype=np.float32);y=np.asarray(y,dtype=np.float32)
    if (x.ndim!=2 or not np.isfinite(x).all() or y.shape!=(len(x),)
            or not np.isin(y,[0,1]).all()):raise ValueError('Expected finite aligned binary training data')
    torch.set_num_threads(1);torch.manual_seed(seed);torch.use_deterministic_algorithms(True)
    initial=ResidualClassifier(x.shape[1],cfg['width'],cfg['dropout']);theta=get_vector(initial)
    parts=four_client_partition(y.astype(int),seed)
    models=[ResidualClassifier(x.shape[1],cfg['width'],cfg['dropout']) for _ in parts]
    optimizers=[torch.optim.AdamW(m.parameters(),lr=cfg['lr'],weight_decay=cfg['decay']) for m in models]
    tensors=[(torch.tensor(x[p]),torch.tensor(y[p])) for p in parts]
    rngs=[np.random.default_rng([seed,cid,61206]) for cid in range(4)]
    criterion=nn.BCEWithLogitsLoss(pos_weight=torch.tensor(float(cfg['positive_weight'])))
    snapshots={}
    for rnd in range(1,max(checkpoints)+1):
        updates=[]
        for cid,(model,optimizer,rows,(tx,ty),rng) in enumerate(zip(models,optimizers,parts,tensors,rngs)):
            set_vector(model,theta);model.train()
            order=rng.permutation(len(rows))
            for offset in range(0,len(rows),32):
                batch=order[offset:offset+32];optimizer.zero_grad(set_to_none=True)
                loss=criterion(model(tx[batch]),ty[batch]);loss.backward()
                nn.utils.clip_grad_norm_(model.parameters(),5.);optimizer.step()
            delta=get_vector(model)-theta;norm=float(np.linalg.norm(delta))
            if norm>5.:delta*=5./norm
            updates.append(ClientUpdate(cid,len(rows),delta))
        theta,trace=aggregate_updates(theta,updates,[str(i) for i in range(len(theta))],round_number=rnd)
        if rnd in checkpoints:snapshots[rnd]=dict(parameters=theta.copy(),final_round_trace=trace)
    return snapshots
