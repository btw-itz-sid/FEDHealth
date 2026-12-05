"""Local BCE plus positive/negative pair-ranking loss; original-count FedAvg.

Pairs are formed only within local training minibatches. This is not global
AUC optimization, differential privacy, or a guaranteed clinical improvement.
"""
import numpy as np
from scipy.special import expit
from .deep_fedavg_research import forward,loss_gradient


def ranking_gradient(theta,x,y,ranking_weight=.25,hidden=(32,16),l2=.0001):
    if not np.isfinite(ranking_weight) or not 0<=ranking_weight<=5:
        raise ValueError('Invalid ranking penalty')
    loss,gradient=loss_gradient(theta,x,y,hidden,l2)
    if ranking_weight==0:return loss,gradient
    z,cache=forward(theta,x,hidden);y=np.asarray(y,float)
    pos=np.flatnonzero(y==1);neg=np.flatnonzero(y==0)
    if not len(pos) or not len(neg):return loss,gradient
    difference=z[neg][None,:]-z[pos][:,None]
    pair_loss=float(np.logaddexp(0,difference).mean());pair_derivative=expit(difference)
    dz=np.zeros(len(y));dz[pos]=-pair_derivative.mean(axis=1)/len(pos)
    dz[neg]=pair_derivative.mean(axis=0)/len(neg);d=dz[:,None]
    x,z1,a1,z2,a2,w1,w2,w3=cache
    gw3,gb3=a2.T@d,d.sum(axis=0)
    d2=(d@w3.T)*(z2>0);gw2,gb2=a1.T@d2,d2.sum(axis=0)
    d1=(d2@w2.T)*(z1>0);gw1,gb1=x.T@d1,d1.sum(axis=0)
    extra=np.concatenate([v.ravel() for v in (gw1,gb1,gw2,gb2,gw3,gb3)])
    return loss+ranking_weight*pair_loss,gradient+ranking_weight*extra


def local_delta(theta,x,y,*,ranking_weight=.25,hidden=(32,16),l2=.0001,epochs=2,
                learning_rate=.0003,batch_size=256,seed=42,gradient_clip=5.,delta_clip=5.):
    if (not isinstance(epochs,int) or isinstance(epochs,bool) or not 1<=epochs<=10
        or not isinstance(batch_size,int) or isinstance(batch_size,bool) or batch_size<1
        or not np.isfinite(learning_rate) or not 0<learning_rate<=.1
        or not np.isfinite(gradient_clip) or gradient_clip<=0
        or not np.isfinite(delta_clip) or delta_clip<=0):raise ValueError('Invalid optimizer settings')
    start=np.asarray(theta,float);x=np.asarray(x,float);y=np.asarray(y,float)
    # Validate the full frame without constructing a quadratic full-frame pair matrix.
    loss_gradient(start,x,y,hidden,l2)
    if not np.isfinite(ranking_weight) or not 0<=ranking_weight<=5:raise ValueError('Invalid ranking penalty')
    current=start.copy();m=np.zeros_like(current);v=np.zeros_like(current);step=0
    rng=np.random.default_rng(seed)
    for _ in range(epochs):
        order=rng.permutation(len(y))
        for offset in range(0,len(y),batch_size):
            rows=order[offset:offset+batch_size]
            _,g=ranking_gradient(current,x[rows],y[rows],ranking_weight,hidden,l2)
            norm=float(np.linalg.norm(g))
            if norm>gradient_clip:g*=gradient_clip/norm
            step+=1;m=.9*m+.1*g;v=.999*v+.001*g*g
            current-=learning_rate*(m/(1-.9**step))/(np.sqrt(v/(1-.999**step))+1e-8)
    delta=current-start;norm=float(np.linalg.norm(delta))
    if norm>delta_clip:delta*=delta_clip/norm
    if not np.isfinite(delta).all():raise FloatingPointError('Nonfinite ranking update')
    return delta,dict(steps=step,pre_clip_delta_norm=norm,adam_state_reset_each_round=True,ranking_weight=ranking_weight)
