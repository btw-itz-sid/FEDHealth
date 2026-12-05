"""Two-hidden-layer research network, local Adam, unchanged FedAvg server.

Adam is the local optimizer (Kingma & Ba, 2015), not server-side FedAdam.
All clients start each round from the same ordered global parameter vector.
No fitted batch-normalization statistics or patient-derived knots are shared.
"""
import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin


def layout(features, hidden):
    if (not isinstance(features,int) or isinstance(features,bool) or features<1
            or len(hidden)!=2 or any(not isinstance(v,int) or isinstance(v,bool) or not 1<=v<=256 for v in hidden)):
        raise ValueError('Expected a positive feature count and two hidden widths')
    dims=(features,*hidden,1); result=[];offset=0
    for a,b in zip(dims[:-1],dims[1:]):
        result.append((slice(offset,offset+a*b),(a,b)));offset+=a*b
        result.append((slice(offset,offset+b),(b,)));offset+=b
    return result,offset


def initialize(features, hidden=(32,16), seed=42):
    slices,size=layout(features,hidden);theta=np.zeros(size)
    rng=np.random.default_rng([seed,features,*hidden])
    for index,(where,shape) in enumerate(slices):
        if index%2==0:
            theta[where]=rng.normal(0,np.sqrt((2. if index<4 else 1.)/shape[0]),size=shape).ravel()
    return theta


def unpack(theta, features, hidden):
    slices,size=layout(features,hidden);theta=np.asarray(theta,dtype=float)
    if theta.shape!=(size,) or not np.isfinite(theta).all():
        raise ValueError('Parameter vector does not match finite network layout')
    return [theta[where].reshape(shape) for where,shape in slices]


def forward(theta,x,hidden):
    x=np.asarray(x,dtype=float)
    if x.ndim!=2 or not np.isfinite(x).all():raise ValueError('Expected finite encoded feature matrix')
    w1,b1,w2,b2,w3,b3=unpack(theta,x.shape[1],hidden)
    z1=x@w1+b1;a1=np.maximum(z1,0)
    z2=a1@w2+b2;a2=np.maximum(z2,0)
    z=(a2@w3+b3).ravel()
    return z,(x,z1,a1,z2,a2,w1,w2,w3)


def probability(theta,x,hidden=(32,16)):
    z,_=forward(theta,x,hidden)
    return 1/(1+np.exp(-np.clip(z,-40,40)))


def loss_gradient(theta,x,y,hidden=(32,16),l2=.0001):
    z,cache=forward(theta,x,hidden);y=np.asarray(y,dtype=float)
    if (y.shape!=z.shape or not len(y) or not np.isin(y,[0,1]).all()
            or not np.isfinite(l2) or l2<0):raise ValueError('Invalid binary labels or penalty')
    x,z1,a1,z2,a2,w1,w2,w3=cache
    d=((1/(1+np.exp(-np.clip(z,-40,40)))-y)/len(y))[:,None]
    gw3=a2.T@d+l2*w3;gb3=d.sum(axis=0)
    d2=(d@w3.T)*(z2>0);gw2=a1.T@d2+l2*w2;gb2=d2.sum(axis=0)
    d1=(d2@w2.T)*(z1>0);gw1=x.T@d1+l2*w1;gb1=d1.sum(axis=0)
    loss=np.mean(np.logaddexp(0,z)-y*z)+l2/2*sum(float(np.sum(w*w)) for w in (w1,w2,w3))
    gradient=np.concatenate([v.ravel() for v in (gw1,gb1,gw2,gb2,gw3,gb3)])
    return float(loss),gradient


def local_adam_delta(theta,x,y,*,hidden=(32,16),epochs=2,learning_rate=.001,batch_size=256,
        l2=.0001,seed=42,gradient_clip=5.,delta_clip=5.):
    if (not isinstance(epochs,int) or isinstance(epochs,bool) or not 1<=epochs<=10
            or not isinstance(batch_size,int) or isinstance(batch_size,bool) or batch_size<1
            or not np.isfinite(learning_rate) or not 0<learning_rate<=.1
            or not np.isfinite(gradient_clip) or gradient_clip<=0
            or not np.isfinite(delta_clip) or delta_clip<=0):raise ValueError('Invalid local Adam settings')
    start=np.asarray(theta,dtype=float);x=np.asarray(x,dtype=float);y=np.asarray(y,dtype=float)
    loss_gradient(start,x,y,hidden,l2)  # Validate before mutating any state.
    current=start.copy();m=np.zeros_like(current);v=np.zeros_like(current);step=0
    rng=np.random.default_rng(seed)
    for _ in range(epochs):
        order=rng.permutation(len(y))
        for offset in range(0,len(y),batch_size):
            rows=order[offset:offset+batch_size]
            _,gradient=loss_gradient(current,x[rows],y[rows],hidden,l2)
            norm=np.linalg.norm(gradient)
            if norm>gradient_clip:gradient*=gradient_clip/norm
            step+=1;m=.9*m+.1*gradient;v=.999*v+.001*gradient*gradient
            current-=learning_rate*(m/(1-.9**step))/(np.sqrt(v/(1-.999**step))+1e-8)
    delta=current-start;norm=float(np.linalg.norm(delta))
    if norm>delta_clip:delta*=delta_clip/norm
    if not np.isfinite(delta).all():raise ValueError('Nonfinite neural client update')
    return delta,dict(optimizer='local_adam',steps=step,unclipped_delta_norm=norm,
        adam_state_reset_each_round=True,gradient_clip=gradient_clip,delta_clip=delta_clip)


class DeepFedAvgClassifier(ClassifierMixin,BaseEstimator):
    def __init__(self,hidden=(32,16)):
        self.hidden=hidden

    def set_parameters(self,theta,features):
        unpack(theta,features,self.hidden)
        self.parameters_=np.asarray(theta,dtype=float).copy()
        self.n_features_in_=features;self.classes_=np.array([0,1])
        return self

    def fit(self,X,y=None):
        raise NotImplementedError('Train through the four-client federation loop')

    def predict_proba(self,X):
        p=probability(self.parameters_,X,self.hidden)
        return np.column_stack([1-p,p])

    def predict(self,X):
        return (self.predict_proba(X)[:,1]>=.5).astype(int)
