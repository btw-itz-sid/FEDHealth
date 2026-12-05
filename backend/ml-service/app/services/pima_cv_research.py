"""Offline PIMA transforms and neural FedAvg; no serving protocol changes."""
import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin

from .adaptive_federation import AdaptiveServer
from .aggregation_service import ClientUpdate
from .deep_fedavg_research import initialize, local_adam_delta, probability
from .early_stage_research import four_client_partition


class PimaMomentEncoder(TransformerMixin, BaseEstimator):
    """Shared coordinates from training-only observed counts/sums/squared sums.

    Stats are deliberately disclosed in this simulation, not secure aggregation
    or DP. They contain no held-out rows. Mean-imputed values encode to zero.
    """
    @staticmethod
    def prepare(X):
        x = np.asarray(X, dtype=float).copy()
        if x.ndim != 2 or x.shape[1] != 8 or np.isinf(x).any() or np.any(x < 0):
            raise ValueError('Expected eight nonnegative PIMA inputs or NaN')
        for col in (1, 2, 3, 4, 5):
            x[x[:, col] == 0, col] = np.nan
        # Fixed, label-independent skew transforms; preserve missing values.
        x[:, [4, 6]] = np.log1p(x[:, [4, 6]])
        return x

    def fit_clients(self, clients):
        arrays = [self.prepare(x) for x in clients]
        if not arrays or any(len(x) == 0 for x in arrays):
            raise ValueError('Nonempty training clients required')
        counts = sum((np.sum(~np.isnan(x), axis=0) for x in arrays))
        sums = sum((np.nansum(x, axis=0) for x in arrays))
        squares = sum((np.nansum(x * x, axis=0) for x in arrays))
        self.mean_ = np.divide(sums, counts, out=np.zeros(8), where=counts > 0)
        variance = np.divide(squares, counts, out=np.zeros(8), where=counts > 0) - self.mean_ ** 2
        self.scale_ = np.sqrt(np.maximum(variance, 0))
        self.scale_[self.scale_ < 1e-8] = 1.0
        self.observed_counts_ = counts
        self.n_features_in_ = 8
        return self

    def fit(self, X, y=None):
        return self.fit_clients([X])

    def transform(self, X):
        x = self.prepare(X)
        missing = np.isnan(x)
        # Eight numeric coordinates plus eight fixed indicators, even if a
        # particular training fold has no missing values in some coordinates.
        z = (np.where(missing, self.mean_, x) - self.mean_) / self.scale_
        return np.column_stack([z, missing.astype(float)])


def neural_snapshots(X, y, config, seed, checkpoints):
    x, y = np.asarray(X, dtype=float), np.asarray(y, dtype=int)
    parts = four_client_partition(y, seed)
    hidden = tuple(config['hidden'])
    theta = initialize(x.shape[1], hidden, seed)
    server = AdaptiveServer(len(theta))
    snapshots = {}
    for rnd in range(1, max(checkpoints) + 1):
        updates = []
        for cid, rows in enumerate(parts):
            delta, _ = local_adam_delta(theta, x[rows], y[rows], hidden=hidden,
                epochs=2, learning_rate=.001 if rnd <= 40 else .0003,
                batch_size=32, l2=config['l2'], seed=[seed, cid, rnd, 61203])
            updates.append(ClientUpdate(cid, len(rows), delta))
        theta, trace = server.step(theta, updates)
        if rnd in checkpoints:
            snapshots[rnd] = dict(parameters=theta.copy(), trace=trace,
                client_counts=[len(rows) for rows in parts])
    return snapshots


def neural_probability(snapshot, X, hidden):
    return probability(snapshot['parameters'], X, tuple(hidden))
