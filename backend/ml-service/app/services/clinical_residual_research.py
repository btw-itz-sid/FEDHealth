"""Frozen neural FedAvg backbone plus a trainable sparse logit correction.

Only the correction coefficients receive FedAvg updates. The backbone and input
contract stay fixed. This is not probability averaging, retraining the entire
network or a privacy enhancement. All raw inputs are the existing clinical8.
"""
import numpy as np
from scipy import sparse
from scipy.optimize import minimize
from scipy.special import expit,logit
from sklearn.base import BaseEstimator,ClassifierMixin


def backbone_logit(base,X):
    raw=X.to_numpy(dtype=object) if hasattr(X,'to_numpy') else np.asarray(X,dtype=object)
    return logit(np.clip(base.predict_proba(raw)[:,1],1e-12,1-1e-12))


def objective(theta,x,y,offset,l2):
    z=np.asarray(x@theta[:-1]).ravel()+theta[-1]+offset
    d=(expit(z)-y)/len(y)
    return float(np.mean(np.logaddexp(0.,z)-y*z)+.5*l2*np.dot(theta[:-1],theta[:-1])),np.r_[np.asarray(x.T@d).ravel()+l2*theta[:-1],d.sum()]


def local_delta(theta,x,y,offset,*,l2=.001,max_iterations=60,clip_norm=5.):
    x=sparse.csr_matrix(x,dtype=float);y=np.asarray(y,dtype=float);offset=np.asarray(offset,dtype=float)
    start=np.asarray(theta,dtype=float)
    if (not len(y) or y.shape!=offset.shape or y.shape!=(x.shape[0],) or not np.isin(y,[0,1]).all()
            or not np.isfinite(offset).all() or start.shape!=(x.shape[1]+1,) or not np.isfinite(start).all()
            or not np.isfinite(x.data).all() or not np.isfinite(l2) or l2<=0
            or not isinstance(max_iterations,int) or not 1<=max_iterations<=1000
            or not np.isfinite(clip_norm) or clip_norm<=0):raise ValueError('Invalid residual training inputs')
    r=minimize(lambda t:objective(t,x,y,offset,l2),start.copy(),jac=True,method='L-BFGS-B',
        options=dict(maxiter=max_iterations,ftol=1e-11,gtol=1e-7,maxls=30))
    delta=r.x-start;norm=float(np.linalg.norm(delta))
    if norm>clip_norm:delta*=clip_norm/norm
    if not np.isfinite(delta).all():raise FloatingPointError('Non-finite residual update')
    return delta,dict(converged=bool(r.success),iterations=int(r.nit),message=str(r.message),unclipped_delta_norm=norm)


class ClinicalResidualClassifier(ClassifierMixin,BaseEstimator):
    def __init__(self,base,encoder,parameters):
        self.base,self.encoder,self.parameters=base,encoder,parameters
        self.classes_=np.array([0,1]);self.n_features_in_=8

    def predict_proba(self,X):
        x=self.encoder.transform(X);theta=np.asarray(self.parameters,dtype=float)
        if theta.shape!=(x.shape[1]+1,) or not np.isfinite(theta).all():raise ValueError('Invalid residual parameters')
        p=expit(backbone_logit(self.base,X)+np.asarray(x@theta[:-1]).ravel()+theta[-1])
        return np.column_stack([1-p,p])

    def predict(self,X):return (self.predict_proba(X)[:,1]>=.5).astype(int)
