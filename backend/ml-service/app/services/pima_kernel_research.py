"""Offline common-coordinate kernel FedAvg; no serving registry changes."""
import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin
from .pima_cv_research import PimaMomentEncoder
from .early_stage_research import four_client_partition
from .adaptive_federation import AdaptiveServer, proximal_lbfgs_update
from .aggregation_service import ClientUpdate


class PimaKernelEncoder(TransformerMixin, BaseEstimator):
    def __init__(self, gamma=0., components=256, public_seed=20261204):
        self.gamma, self.components, self.public_seed = gamma, components, public_seed

    def fit_clients(self, clients):
        if self.gamma < 0 or self.components < 1:
            raise ValueError('Invalid kernel parameters')
        self.moments_ = PimaMomentEncoder().fit_clients(clients)
        rng = np.random.default_rng(self.public_seed)
        self.weights_ = rng.normal(size=(16, self.components)) * np.sqrt(2*self.gamma)
        self.phase_ = rng.uniform(0, 2*np.pi, self.components)
        self.n_features_in_ = 8
        return self

    def fit(self, X, y=None):
        return self.fit_clients([X])

    def transform(self, X):
        z = self.moments_.transform(X)
        if self.gamma == 0:
            return z
        rff = np.sqrt(2/self.components)*np.cos(z@self.weights_ + self.phase_)
        return np.column_stack([z, rff])


def fit_encoder(x, y, gamma, seed):
    parts = four_client_partition(y, seed)
    return PimaKernelEncoder(gamma).fit_clients([x[p] for p in parts])


def snapshots(x, y, l2, seed, checkpoints, federated=True):
    parts = four_client_partition(y, seed) if federated else [np.arange(len(y))]
    theta = np.zeros(x.shape[1]+1)
    server = AdaptiveServer(len(theta))
    results, trace_history, solver_history = {}, [], []
    for rnd in range(1, max(checkpoints)+1):
        updates, solves = [], []
        for cid, rows in enumerate(parts):
            delta, info = proximal_lbfgs_update(theta, x[rows], y[rows],
                proximal_mu=0., l2=l2, max_iterations=5, clip_norm=5.)
            updates.append(ClientUpdate(cid, len(rows), delta)); solves.append(info)
        theta, trace = server.step(theta, updates)
        trace_history.append(trace); solver_history.append(solves)
        if rnd in checkpoints:
            results[rnd] = dict(parameters=theta.copy(), traces=list(trace_history),
                solver_diagnostics=list(solver_history))
    return results


def predict(theta, x):
    return 1/(1+np.exp(-np.clip(x@theta[:-1]+theta[-1], -30, 30)))
