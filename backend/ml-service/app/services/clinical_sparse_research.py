"""Offline lab-aware sparse FedAvg candidates for the SAME clinical8 task.

Only unlabeled TRAIN lab vocabularies establish shared coordinates. Vocabulary
sharing is disclosed; this in-process simulation supplies no formal privacy.
Public fixed spline coordinates are not extra patient measurements.
"""
import numpy as np
import pandas as pd
from scipy import sparse
from scipy.optimize import minimize
from scipy.special import expit
from sklearn.base import BaseEstimator, ClassifierMixin, TransformerMixin
from sklearn.preprocessing import OneHotEncoder, SplineTransformer
from .clinical_profile import FEATURES, ClinicalEncoder
from .research_interactions import ClinicalRawFrame


class ClinicalSparseEncoder(TransformerMixin, BaseEstimator):
    def __init__(self, variant='context'):
        self.variant=variant

    def keys(self, frame):
        lab=np.char.mod('%.12g',frame['HbA1c_level'].to_numpy(float))
        glucose=np.char.mod('%.12g',frame['blood_glucose_level'].to_numpy(float))
        columns=[lab,glucose]
        if self.variant!='levels':
            columns.append(np.char.add(np.char.add(lab,'|'),glucose))
        return np.column_stack(columns)

    def fit_clients(self, clients):
        if self.variant not in ('levels','pairs','context') or not clients:
            raise ValueError('Expected supported sparse variant and training clients')
        frames=[ClinicalRawFrame().transform(f) for f in clients]
        frame=pd.concat(frames,ignore_index=True)
        self.categories_=OneHotEncoder(handle_unknown='ignore',sparse_output=True,dtype=np.float64).fit(self.keys(frame))
        knots=np.column_stack([np.linspace(10,90,9),np.linspace(15,55,9)])
        self.splines_=SplineTransformer(degree=3,knots=knots,include_bias=False,extrapolation='constant').fit(np.array([[10.,15.],[90.,55.]]))
        self.single_width_=sum(len(c) for c in self.categories_.categories_[:2])
        self.training_samples_=len(frame)
        self.training_vocabulary_counts_=[len(c) for c in self.categories_.categories_]
        self.n_features_in_=8
        return self

    def fit(self,X,y=None):
        return self.fit_clients([X])

    def transform(self,X):
        frame=ClinicalRawFrame().transform(X)
        base=ClinicalEncoder().fit(None).transform(frame)
        age_bmi=frame[['age','bmi']].to_numpy(float)
        levels=self.categories_.transform(self.keys(frame)).tocsr()
        blocks=[sparse.csr_matrix(base),sparse.csr_matrix(self.splines_.transform(age_bmi)),levels]
        if self.variant=='context':
            singles=levels[:,:self.single_width_]
            blocks.extend([singles.multiply(base[:,0,None]),singles.multiply(base[:,3,None])])
        return sparse.hstack(blocks,format='csr')


def objective(theta,x,y,l2):
    theta=np.asarray(theta,dtype=float)
    logits=np.asarray(x@theta[:-1]).ravel()+theta[-1]
    error=(expit(logits)-y)/len(y)
    gradient=np.r_[np.asarray(x.T@error).ravel()+l2*theta[:-1],error.sum()]
    loss=np.mean(np.logaddexp(0.,logits)-y*logits)+.5*l2*np.dot(theta[:-1],theta[:-1])
    return float(loss),gradient


def local_delta(theta,x,y,*,l2=.0001,max_iterations=60,clip_norm=5.):
    x=sparse.csr_matrix(x,dtype=float);y=np.asarray(y,dtype=float);start=np.asarray(theta,dtype=float)
    if (not len(y) or y.shape!=(x.shape[0],) or not np.isin(y,[0,1]).all()
            or start.shape!=(x.shape[1]+1,) or not np.isfinite(start).all() or not np.isfinite(x.data).all()
            or not np.isfinite(l2) or l2<=0 or not isinstance(max_iterations,int) or not 1<=max_iterations<=300
            or not np.isfinite(clip_norm) or clip_norm<=0):
        raise ValueError('Invalid sparse local training inputs/settings')
    solved=minimize(lambda t:objective(t,x,y,l2),start.copy(),jac=True,method='L-BFGS-B',
        options=dict(maxiter=max_iterations,ftol=1e-11,gtol=1e-7,maxls=30))
    delta=solved.x-start;norm=float(np.linalg.norm(delta))
    if norm>clip_norm:
        delta*=clip_norm/norm
    if not np.isfinite(delta).all():
        raise FloatingPointError('Non-finite sparse local update')
    return delta,dict(converged=bool(solved.success),message=str(solved.message),iterations=int(solved.nit),
        objective=float(solved.fun),gradient_infinity_norm=float(np.max(np.abs(solved.jac))),unclipped_delta_norm=norm)


class SparseClinicalClassifier(ClassifierMixin, BaseEstimator):
    def set_parameters(self,theta,features):
        theta=np.asarray(theta,dtype=float)
        if theta.shape!=(features+1,) or not np.isfinite(theta).all():
            raise ValueError('Invalid sparse classifier parameter vector')
        self.parameters_=theta.copy();self.n_features_in_=features;self.classes_=np.array([0,1])
        return self

    def fit(self,X,y=None):
        raise NotImplementedError('Train through the sample-weighted FedAvg loop')

    def predict_proba(self,X):
        x=sparse.csr_matrix(X,dtype=float)
        if x.shape[1]!=self.n_features_in_ or not np.isfinite(x.data).all():
            raise ValueError('Invalid sparse classifier features')
        p=expit(np.asarray(x@self.parameters_[:-1]).ravel()+self.parameters_[-1])
        return np.column_stack([1-p,p])

    def predict(self,X):
        return (self.predict_proba(X)[:,1]>=.5).astype(int)
