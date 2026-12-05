"""Versioned Iraqi public-data profile and NumPy inference/training for network FedAvg."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, ClassifierMixin, TransformerMixin

FEATURES = ['Gender', 'AGE', 'Urea', 'Cr', 'HbA1c', 'Chol', 'TG', 'HDL', 'LDL', 'VLDL', 'BMI']
TARGET = 'CLASS'
PROFILE_ID = 'iraqi-mlp-fedavg-v1'
PROTOCOL = {
    'id': PROFILE_ID, 'featureProfile': 'iraqi-clinical-v1', 'features': FEATURES,
    'target': TARGET, 'positiveLabel': 'Y', 'negativeLabels': ['N', 'P'],
    'excludedColumns': ['ID', 'No_Pation'], 'encoder': 'fixed_iraqi_coordinates_v1',
    'centers': [0.5, 50, 10, 70, 7, 5, 2, 1.5, 3, 1, 27],
    'scales': [0.5, 30, 20, 100, 5, 3, 3, 1.5, 4, 2, 15],
    'architecture': [11, 32, 16, 1], 'activation': 'relu',
    'optimizer': 'adam', 'learningRate': 0.001, 'batchSize': 32,
    'localEpochs': 2, 'rounds': 30, 'seed': 20261205,
    'classWeights': {'negative': 1.5, 'positive': 1.0},
    'clipNorm': 5.0, 'decisionThreshold': 0.5,
    'parameterCount': 929,
    'parameterLayout': ['W1[32x11],b1[32]', 'W2[16x32],b2[16]', 'W3[1x16],b3[1]'],
    'testFraction': 0.2, 'validationFraction': 0.2,
}

CENTERS = np.asarray(PROTOCOL['centers'], dtype=np.float64)
SCALES = np.asarray(PROTOCOL['scales'], dtype=np.float64)
DIMS = (11, 32, 16, 1)
PARAMETER_COUNT = sum(DIMS[i] * DIMS[i+1] + DIMS[i+1] for i in range(len(DIMS)-1))
assert PARAMETER_COUNT == PROTOCOL['parameterCount']


def validate_frame(frame: pd.DataFrame, labeled: bool = False, minimum_rows: int = 20, minimum_per_class: int = 2) -> None:
    expected = set(FEATURES + ([TARGET] if labeled else []))
    if set(frame.columns) != expected or not minimum_rows <= len(frame) <= 100_000:
        raise ValueError(f'Expected {minimum_rows}–100,000 Iraqi-profile records with the exact shared schema')
    gender = frame['Gender'].astype(str).str.strip().str.upper()
    if not gender.isin(['F', 'M']).all(): raise ValueError('Gender values must be F or M')
    x = frame[FEATURES[1:]].apply(pd.to_numeric, errors='raise').to_numpy(float)
    if not np.isfinite(x).all(): raise ValueError('Clinical predictors must be finite numeric values')
    if labeled:
        labels = frame[TARGET].astype(str).str.strip().str.upper()
        if not labels.isin(['Y', 'N', 'P']).all() or labels.eq('Y').sum() < minimum_per_class or (~labels.eq('Y')).sum() < minimum_per_class:
            raise ValueError(f'CLASS must contain Y and N/P labels (at least {minimum_per_class} records per binary class)')


class IraqiEncoder(TransformerMixin, BaseEstimator):
    def __init__(self, centers=None, scales=None, knots=None):
        self.centers = centers; self.scales = scales; self.knots = knots

    def fit(self, X=None, y=None):
        self.centers_ = np.asarray(self.centers if self.centers is not None else CENTERS, dtype=np.float64)
        self.scales_ = np.asarray(self.scales if self.scales is not None else SCALES, dtype=np.float64)
        self.knots_ = None if self.knots is None else np.asarray(self.knots, dtype=np.float64)
        if self.centers_.shape != (11,) or self.scales_.shape != (11,) or np.any(self.scales_ <= 0):
            raise ValueError('Invalid saved Iraqi feature coordinates')
        if self.knots_ is not None and self.knots_.shape != (5, 10): raise ValueError('Invalid saved Iraqi hinge coordinates')
        self.n_features_in_ = len(FEATURES)
        return self

    def transform(self, X):
        frame = X.copy() if isinstance(X, pd.DataFrame) else pd.DataFrame(X, columns=FEATURES)
        if set(frame.columns) != set(FEATURES): raise ValueError('Iraqi model requires the exact 11-column feature schema')
        gender = frame['Gender'].astype(str).str.strip().str.upper()
        if not gender.isin(['F','M']).all(): raise ValueError('Gender values must be F or M')
        x = frame[FEATURES].copy()
        x['Gender'] = gender.eq('M').astype(float)
        values = x.to_numpy(dtype=np.float64)
        if not np.isfinite(values).all(): raise ValueError('Predictors must be finite')
        z = (values - self.centers_) / self.scales_
        if self.knots_ is not None:
            hinges = [np.maximum(values[:, 1:] - knot, 0) / self.scales_[1:] for knot in self.knots_]
            z = np.column_stack([z, *hinges])
        return z.astype(np.float32)


def _unpack(theta, protocol=PROTOCOL):
    theta = np.asarray(theta, dtype=np.float64)
    if theta.shape != (protocol['parameterCount'],) or not np.isfinite(theta).all(): raise ValueError('Invalid Iraqi MLP parameter vector')
    pos = 0; layers = []
    dims = protocol['architecture']
    for fan_in, fan_out in zip(dims[:-1], dims[1:]):
        size = fan_in * fan_out
        w = theta[pos:pos+size].reshape(fan_out, fan_in); pos += size
        b = theta[pos:pos+fan_out]; pos += fan_out
        layers.append((w,b))
    return layers


def initialize(seed=20261205, protocol=PROTOCOL):
    state=int(seed)&0xffffffff
    def random():
        nonlocal state
        state ^= (state << 13)&0xffffffff;state ^= state >> 17;state ^= (state << 5)&0xffffffff;state &= 0xffffffff
        return state/4294967296.0
    pieces=[]
    dims = protocol['architecture']
    for fan_in, fan_out in zip(dims[:-1], dims[1:]):
        limit = np.sqrt(6.0 / (fan_in + fan_out))
        pieces.extend([np.asarray([(2*random()-1)*limit for _ in range(fan_in*fan_out)]), np.zeros(fan_out)])
    return np.concatenate(pieces)


def positive_probability(theta, X, protocol=PROTOCOL):
    a = np.asarray(X, dtype=np.float64)
    if a.ndim != 2 or a.shape[1] != protocol['architecture'][0] or not np.isfinite(a).all(): raise ValueError('Invalid encoded Iraqi feature matrix')
    layers = _unpack(theta, protocol)
    for i,(w,b) in enumerate(layers):
        a = a @ w.T + b
        if i < len(layers)-1: a = np.maximum(a,0)
    return 1/(1+np.exp(-np.clip(a[:,0],-40,40)))


def train_delta(theta, X, y, round_number, client_id, protocol=PROTOCOL):
    """Actual local Adam/backprop; returns clipped parameter delta only."""
    _unpack(theta, protocol)
    current=np.asarray(theta,dtype=np.float64).copy(); start=current.copy(); n=len(y)
    if n < 2 or np.asarray(X).shape != (n, protocol['architecture'][0]) or not np.isfinite(X).all() or not np.isin(y,[0,1]).all():
        raise ValueError('Invalid Iraqi client training partition')
    m=np.zeros_like(current); v=np.zeros_like(current); step=0
    rng=np.random.default_rng(protocol['seed']+int(round_number)*1000+int(client_id))
    # Balanced class weighting is fixed by this protocol and is applied locally.
    sample_weights=np.where(np.asarray(y)==0,protocol['classWeights']['negative'],1.0)
    for _ in range(protocol['localEpochs']):
        for start_idx in range(0,n,protocol['batchSize']):
            order=rng.permutation(n) if start_idx==0 else order
            batch=order[start_idx:start_idx+protocol['batchSize']]
            activations=[np.asarray(X[batch],dtype=np.float64)]; zs=[]; layers=_unpack(current, protocol)
            for w,b in layers[:-1]:
                z=activations[-1]@w.T+b;zs.append(z);activations.append(np.maximum(z,0))
            w,b=layers[-1]; logits=activations[-1]@w.T+b; p=1/(1+np.exp(-np.clip(logits[:,0],-40,40)))
            error=(p-np.asarray(y)[batch])*sample_weights[batch]
            grads=[None]*len(layers); grads[-1]=(error[:,None].T@activations[-1]/len(batch),np.asarray([error.mean()]))
            back=error[:,None]@w
            for li in range(len(layers)-2,-1,-1):
                back=back*(zs[li]>0)
                prev=activations[li]
                grads[li]=(back.T@prev/len(batch),back.mean(axis=0))
                if li: back=back@layers[li][0]
            grad=np.concatenate([part.ravel() for pair in grads for part in pair])
            grad += protocol.get('weightDecay', 0.0) * current
            step+=1;m=.9*m+.1*grad;v=.999*v+.001*grad*grad
            current-=protocol['learningRate']*(m/(1-.9**step))/(np.sqrt(v/(1-.999**step))+1e-8)
    delta=current-start; norm=np.linalg.norm(delta)
    if norm>protocol['clipNorm']:delta*=protocol['clipNorm']/norm
    if not np.isfinite(delta).all():raise ValueError('Iraqi local training produced nonfinite update')
    return delta


class IraqiMLPClassifier(ClassifierMixin, BaseEstimator):
    def __init__(self, parameters=None, protocol=None): self.parameters=parameters;self.protocol=protocol
    def set_parameters(self, parameters):
        protocol = self.protocol or PROTOCOL
        _unpack(parameters, protocol);self.parameters_=np.asarray(parameters,dtype=np.float64).copy();self.classes_=np.array([0,1]);self.n_features_in_=protocol['architecture'][0];return self
    def fit(self,X,y=None):raise NotImplementedError('Train through four-client federation')
    def predict_proba(self,X):
        p=positive_probability(self.parameters_,np.asarray(X,dtype=float),self.protocol or PROTOCOL);return np.column_stack([1-p,p])
    def predict(self,X):return (self.predict_proba(X)[:,1]>=.5).astype(int)


class PortableIraqiMLP(ClassifierMixin, BaseEstimator):
    def __init__(self, weights=None, biases=None): self.weights=weights;self.biases=biases
    def set_layers(self, weights, biases):
        self.weights_=[np.asarray(w,dtype=np.float64).copy() for w in weights]
        self.biases_=[np.asarray(b,dtype=np.float64).copy() for b in biases]
        if len(self.weights_)<2 or len(self.weights_)!=len(self.biases_): raise ValueError('Invalid portable MLP layers')
        for i,(w,b) in enumerate(zip(self.weights_,self.biases_)):
            if w.ndim!=2 or b.shape!=(w.shape[0],) or (i and w.shape[1]!=self.weights_[i-1].shape[0]) or not np.isfinite(w).all() or not np.isfinite(b).all():
                raise ValueError('Incompatible portable MLP layer')
        self.n_features_in_=self.weights_[0].shape[1];self.classes_=np.array([0,1]);return self
    def predict_proba(self, X):
        a=np.asarray(X,dtype=np.float64)
        if a.ndim!=2 or a.shape[1]!=self.n_features_in_ or not np.isfinite(a).all(): raise ValueError('Invalid encoded Iraqi inputs')
        for i,(w,b) in enumerate(zip(self.weights_,self.biases_)):
            a=a@w.T+b
            if i<len(self.weights_)-1:a=np.maximum(a,0)
        p=1/(1+np.exp(-np.clip(a[:,0],-40,40)));return np.column_stack([1-p,p])
    def predict(self,X):return (self.predict_proba(X)[:,1]>=.5).astype(int)


class IraqiResearchPipeline(BaseEstimator):
    """Raw-schema predictor wrapper for either Iraqi offline or network MLP artifacts."""
    def __init__(self, encoder=None, classifier=None): self.encoder=encoder;self.classifier=classifier
    @property
    def classes_(self): return self.classifier.classes_
    def predict_proba(self, X): return self.classifier.predict_proba(self.encoder.transform(X))
    def predict(self, X): return self.classifier.predict(self.encoder.transform(X))
