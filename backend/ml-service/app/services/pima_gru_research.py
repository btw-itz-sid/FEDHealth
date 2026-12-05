"""Research-only GRU and training-only federated feature elimination.

The input sequence follows column order, not patient time. This is an explicitly
specified interpretation of an incompletely specified reference, not its code.
PyTorch is an optional offline dependency, not an application dependency.
"""
import numpy as np
import torch
from torch import nn
from torch.nn.utils import parameters_to_vector, vector_to_parameters
from sklearn.base import BaseEstimator, TransformerMixin

from .aggregation_service import ClientUpdate, aggregate_updates
from .early_stage_research import EarlyStageFederatedClassifier, four_client_partition


class GRUEncoder(TransformerMixin, BaseEstimator):
    def __init__(self, features='all8', scaling='standard', indicators=True):
        self.features, self.scaling, self.indicators = features, scaling, indicators

    @staticmethod
    def clean(X):
        x = np.asarray(X, dtype=float).copy()
        if x.ndim != 2 or x.shape[1] != 8 or np.isinf(x).any() or np.any(x < 0):
            raise ValueError('Expected eight nonnegative PIMA inputs or NaN')
        for col in (1, 2, 3, 4, 5): x[x[:, col] == 0, col] = np.nan
        return x

    def fit_clients(self, clients, labels, seed=42):
        xs = [self.clean(x) for x in clients]
        if len(xs) != len(labels) or not xs or any(len(x) == 0 or len(x) != len(y) for x,y in zip(xs,labels)):
            raise ValueError('Nonempty aligned clients required')
        if self.features not in ('all8','paper4','federated_rfe4') or self.scaling not in ('standard','minmax'):
            raise ValueError('Unknown preprocessing configuration')
        counts = sum(np.sum(~np.isnan(x),axis=0) for x in xs)
        sums = sum(np.nansum(x,axis=0) for x in xs)
        squares = sum(np.nansum(x*x,axis=0) for x in xs)
        self.means_ = np.divide(sums, counts, out=np.zeros(8), where=counts>0)
        variance = np.divide(squares, counts, out=np.zeros(8), where=counts>0)-self.means_**2
        # Client extrema are also disclosed for the min-max interpretation.
        minima = np.min([np.min(np.where(np.isnan(x),np.inf,x),axis=0) for x in xs],axis=0)
        maxima = np.max([np.max(np.where(np.isnan(x),-np.inf,x),axis=0) for x in xs],axis=0)
        minima=np.where(np.isfinite(minima),minima,0.);maxima=np.where(np.isfinite(maxima),maxima,0.)
        self.offset_ = self.means_.copy() if self.scaling=='standard' else minima
        self.scale_ = np.sqrt(np.maximum(variance,0)) if self.scaling=='standard' else maxima-minima
        self.scale_[self.scale_<1e-8]=1.
        self.selected_ = list(range(8)) if self.features!='paper4' else [1,2,4,5]
        self.elimination_trace_=[]
        if self.features=='federated_rfe4':
            # Fit federated logistic weights on the actual client partitions.
            from .adaptive_federation import proximal_lbfgs_update, AdaptiveServer
            z=[(np.where(np.isnan(x),self.means_,x)-self.offset_)/self.scale_ for x in xs]
            while len(self.selected_)>4:
                theta=np.zeros(len(self.selected_)+1);server=AdaptiveServer(len(theta))
                for _ in range(5):
                    updates=[]
                    for cid,(x,y) in enumerate(zip(z,labels)):
                        delta,_=proximal_lbfgs_update(theta,x[:,self.selected_],y,proximal_mu=0.,l2=.01,max_iterations=40,clip_norm=5.)
                        updates.append(ClientUpdate(cid,len(y),delta))
                    theta,_=server.step(theta,updates)
                drop=int(np.argmin(np.abs(theta[:-1])))
                self.elimination_trace_.append(dict(remaining=self.selected_.copy(),weights=theta[:-1].tolist(),dropped=self.selected_[drop]))
                del self.selected_[drop]
        self.n_features_in_=8
        return self

    def fit(self,X,y=None):
        if y is None: y=np.zeros(len(X),dtype=int)
        parts=four_client_partition(np.asarray(y,dtype=int),42)
        return self.fit_clients([np.asarray(X)[p] for p in parts],[np.asarray(y)[p] for p in parts])

    def transform(self,X):
        x=self.clean(X);missing=np.isnan(x)
        z=(np.where(missing,self.means_,x)-self.offset_)/self.scale_
        channels=[z[:,self.selected_]]
        if self.indicators:channels.append(missing[:,self.selected_].astype(float))
        return np.stack(channels,axis=2).astype(np.float32)


class TabularGRU(nn.Module):
    def __init__(self, channels, hidden):
        super().__init__()
        self.gru=nn.GRU(channels,hidden,batch_first=True)
        self.norm=nn.LayerNorm(hidden)
        self.head=nn.Linear(hidden,1)

    def forward(self,x):
        _,h=self.gru(x)
        return self.head(self.norm(h[-1])).ravel()


def set_vector(model,theta):
    theta=np.asarray(theta,dtype=np.float64)
    if theta.ndim!=1 or len(theta)!=sum(p.numel() for p in model.parameters()) or not np.isfinite(theta).all():
        raise ValueError('Invalid model vector')
    vector_to_parameters(torch.tensor(theta,dtype=torch.float32),model.parameters())


def get_vector(model):
    return parameters_to_vector(model.parameters()).detach().cpu().numpy().astype(np.float64).copy()


def probabilities(theta,x,cfg):
    model=TabularGRU(x.shape[2],cfg['hidden']);set_vector(model,theta);model.eval()
    with torch.no_grad():return torch.sigmoid(model(torch.tensor(x,dtype=torch.float32))).numpy().astype(float)


def train_snapshots(x,y,cfg,seed,checkpoints,federated=True):
    x=np.asarray(x,dtype=np.float32);y=np.asarray(y,dtype=np.float32)
    if x.ndim!=3 or y.shape!=(len(x),) or not np.isfinite(x).all() or not np.isin(y,[0,1]).all():
        raise ValueError('Finite aligned GRU inputs and binary targets required')
    torch.set_num_threads(1);torch.manual_seed(seed);torch.use_deterministic_algorithms(True)
    model=TabularGRU(x.shape[2],cfg['hidden']);theta=get_vector(model)
    parts=four_client_partition(y.astype(int),seed) if federated else [np.arange(len(y))]
    tx=torch.tensor(x);ty=torch.tensor(y);snapshots={}
    names=[str(i) for i in range(len(theta))]
    loss_fn=nn.BCEWithLogitsLoss(pos_weight=torch.tensor(float(cfg['positive_weight'])))
    for rnd in range(1,max(checkpoints)+1):
        updates=[]
        for cid,rows in enumerate(parts):
            set_vector(model,theta);model.train()
            optimizer=torch.optim.Adam(model.parameters(),lr=cfg['lr'],weight_decay=cfg['l2'])
            rng=np.random.default_rng([seed,cid,rnd,61204])
            for _ in range(2):
                order=rng.permutation(rows)
                for offset in range(0,len(order),32):
                    batch=order[offset:offset+32]
                    optimizer.zero_grad(set_to_none=True)
                    loss=loss_fn(model(tx[batch]),ty[batch]);loss.backward()
                    torch.nn.utils.clip_grad_norm_(model.parameters(),5.)
                    optimizer.step()
            delta=get_vector(model)-theta
            norm=np.linalg.norm(delta)
            if norm>5:delta*=5/norm
            updates.append(ClientUpdate(cid,len(rows),delta))
        # Aggregate float64 deltas; next local solve uses a declared float32 cast.
        theta,trace=aggregate_updates(theta,updates,names,round_number=rnd,initialization='seeded_GRU')
        if rnd in checkpoints:
            snapshots[rnd]=dict(parameters=theta.copy(),trace=trace,client_counts=[len(p) for p in parts])
    return snapshots
