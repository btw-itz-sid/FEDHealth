"""Research-only adaptive server optimization and fixed nonlinear coordinates.

FedAdam follows Reddi et al. (ICLR 2021), Algorithm 2, with sample weighting
instead of uniform client weighting. No bias correction; v starts at tau**2.
Existing network protocols and their sample-weighted FedAvg remain unchanged.
"""
import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin
from .aggregation_service import ClientUpdate, aggregate_updates
from .clinical_profile import ClinicalEncoder


class AdaptiveServer:
    def __init__(self, width: int, *, algorithm='fedavg', learning_rate=.1,
                 beta1=.9, beta2=.99, tau=.001):
        if not isinstance(width, int) or isinstance(width, bool) or width < 1:
            raise ValueError('Expected a positive parameter count')
        if algorithm not in ('fedavg', 'fedadam'):
            raise ValueError('Unsupported server optimizer')
        if (not all(np.isfinite(v) for v in (learning_rate, beta1, beta2, tau))
                or not 0 < learning_rate <= 10 or not 0 <= beta1 < 1
                or not 0 <= beta2 < 1 or not 0 < tau <= 1):
            raise ValueError('Invalid adaptive server settings')
        self.width, self.algorithm = width, algorithm
        self.learning_rate, self.beta1, self.beta2, self.tau = learning_rate, beta1, beta2, tau
        self.first = np.zeros(width)
        self.second = np.full(width, tau*tau)
        self.round = 0

    def step(self, parameters: np.ndarray, updates: list[ClientUpdate]):
        parameters = np.asarray(parameters, dtype=float)
        if parameters.shape != (self.width,):
            raise ValueError('Parameter width changed')
        # Reuse the validated, raw-record-free aggregation boundary.
        averaged, trace = aggregate_updates(parameters, updates, [str(i) for i in range(self.width)],
            round_number=self.round+1)
        if self.algorithm == 'fedavg':
            result = averaged
        else:
            delta = np.array(trace['weighted_delta'])
            with np.errstate(over='ignore', invalid='ignore'):
                first = self.beta1*self.first + (1-self.beta1)*delta
                second = self.beta2*self.second + (1-self.beta2)*delta**2
                result = parameters + self.learning_rate*first/(np.sqrt(second)+self.tau)
            if not all(np.isfinite(value).all() for value in (first,second,result)):
                raise ValueError('Adaptive optimization produced nonfinite parameters')
            self.first, self.second = first, second
            trace.update(algorithm='sample_weighted_fedadam', global_after=result.tolist(),
                server_learning_rate=self.learning_rate, beta1=self.beta1, beta2=self.beta2,
                tau=self.tau, bias_correction=False, server_step=(result-parameters).tolist())
        self.round += 1
        return result, trace


class FixedResearchEncoder(TransformerMixin, BaseEstimator):
    """Shared hinge features from a fixed grid, without fitted patient statistics.

Spline here means a linear truncated-power/hinge basis, not a fitted clinical
cutoff or a medical rule. Extrapolation and clinical generalization are unverified.
"""
    def __init__(self, profile='clinical', representation='base'):
        self.profile, self.representation = profile, representation

    def fit(self, X=None, y=None):
        if self.profile not in ('clinical','pima') or self.representation not in ('base','spline','binned'):
            raise ValueError('Unsupported feature representation')
        self.n_features_in_ = 8
        return self

    def transform(self, X):
        self.fit()
        if self.profile == 'clinical':
            values = ClinicalEncoder().fit(None).transform(X)
            columns, knots = (0,3,4,5), np.arange(-2,2.01,.5)
        else:
            raw = np.asarray(X, dtype=float).copy()
            if raw.ndim != 2 or raw.shape[1] != 8 or np.isinf(raw).any():
                raise ValueError('Expected eight finite PIMA measurements or missing values')
            for col in (1,2,3,4,5):
                raw[raw[:,col]==0,col]=np.nan
            centers=np.array([0,100,70,20,100,25,.5,40])
            scales=np.array([5,50,30,20,100,15,.5,20])
            values=(np.where(np.isnan(raw),centers,raw)-centers)/scales
            columns, knots = range(8), np.arange(-2,2.01,1.)
        if self.representation == 'base':
            return values
        if self.representation == 'binned':
            # Uniform public grids, not label-fitted thresholds or medical rules.
            if self.profile == 'clinical':
                from .clinical_profile import CENTERS,SCALES
                grids={0:np.arange(10,111,10),3:np.arange(15,66,5),
                       4:np.arange(2.5,10.01,.25),5:np.arange(30,321,10)}
                steps=[(values[:,col]>(raw_knot-CENTERS[col])/SCALES[col]).astype(float)
                       for col,grid in grids.items() for raw_knot in grid]
            else:
                steps=[(values[:,col]>k).astype(float) for col in range(8) for k in np.arange(-2,2.01,.5)]
            return np.column_stack([values,*steps])
        return np.column_stack([values,*[np.maximum(values[:,col]-k,0) for col in columns for k in knots]])


def proximal_lbfgs_update(parameters, x, y, *, proximal_mu=.1, l2=.0001, max_iterations=25, clip_norm=5.):
    """A local-only convex logistic solve; the coordinator receives just its delta.

    Different compute budget from mini-batch SGD. This is a FedProx-style local
    objective solved by L-BFGS, not a new original optimizer or a privacy guarantee.
    """
    from scipy.optimize import minimize
    start=np.asarray(parameters,dtype=float)
    x,y=np.asarray(x,dtype=float),np.asarray(y,dtype=float)
    if (x.ndim!=2 or not len(x) or y.shape!=(len(x),) or start.shape!=(x.shape[1]+1,)
        or not all(np.isfinite(v).all() for v in (start,x,y)) or not set(np.unique(y))<={0,1}
        or not np.isfinite(proximal_mu) or proximal_mu<0 or not np.isfinite(l2) or l2<0
        or not isinstance(max_iterations,int) or isinstance(max_iterations,bool) or not 1<=max_iterations<=100
        or not np.isfinite(clip_norm) or clip_norm<=0):
        raise ValueError('Invalid local proximal solve')
    def objective(theta):
        z=x@theta[:-1]+theta[-1]
        p=1/(1+np.exp(-np.clip(z,-700,700)))
        pull=theta-start
        loss=np.mean(np.logaddexp(0,z)-y*z)+l2/2*np.dot(theta[:-1],theta[:-1])+proximal_mu/2*np.dot(pull,pull)
        gradient=np.r_[x.T@(p-y)/len(y)+l2*theta[:-1],np.mean(p-y)]+proximal_mu*pull
        return float(loss),gradient
    solved=minimize(objective,start.copy(),method='L-BFGS-B',jac=True,
        options=dict(maxiter=max_iterations,ftol=1e-10,gtol=1e-6,maxls=20))
    delta=solved.x-start
    if not np.isfinite(delta).all():raise ValueError('Nonfinite local proximal update')
    norm=float(np.linalg.norm(delta))
    if norm>clip_norm:delta*=clip_norm/norm
    return delta,dict(iterations=int(solved.nit),function_evaluations=int(solved.nfev),
        converged=bool(solved.success),pre_clip_norm=norm)
