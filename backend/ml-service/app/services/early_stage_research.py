"""Separate, research-only UCI 529 symptom profile; not an app clinical model.

The fixed encoding is safe to share between logical clients. No patient-derived
normalization, feature selection, or cross-site statistics are fitted here.
"""
from itertools import combinations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, ClassifierMixin, TransformerMixin

from .adaptive_federation import AdaptiveServer, proximal_lbfgs_update
from .aggregation_service import ClientUpdate

FEATURES = [
    'Age', 'Gender', 'Polyuria', 'Polydipsia', 'sudden weight loss',
    'weakness', 'Polyphagia', 'Genital thrush', 'visual blurring', 'Itching',
    'Irritability', 'delayed healing', 'partial paresis', 'muscle stiffness',
    'Alopecia', 'Obesity',
]
TARGET = 'class'
PROFILE = 'uci-529-symptoms-research-v1'


class EarlyStageEncoder(TransformerMixin, BaseEstimator):
    def __init__(self, interactions=False):
        self.interactions = interactions

    def fit(self, X=None, y=None):
        self.n_features_in_ = len(FEATURES)
        return self

    def transform(self, X):
        if isinstance(X, pd.DataFrame):
            if list(X.columns) != FEATURES:
                raise ValueError('Expected the ordered 16 UCI symptom features, without the target')
            raw = X.to_numpy(dtype=object)
        else:
            raw = np.asarray(X, dtype=object)
        if raw.ndim != 2 or raw.shape[1] != len(FEATURES):
            raise ValueError('Expected 16 UCI symptom features')
        try:
            age = raw[:, 0].astype(float)
        except (ValueError, TypeError) as exc:
            raise ValueError('Age must be a finite number') from exc
        if not np.isfinite(age).all() or (age < 1).any() or (age > 120).any():
            raise ValueError('Age must be finite and between 1 and 120')
        values = np.empty(raw.shape, dtype=float)
        values[:, 0] = (age - 50) / 40
        for column in range(1, len(FEATURES)):
            mapping = {'Male': .5, 'Female': -.5} if column == 1 else {'Yes': .5, 'No': -.5}
            if not set(raw[:, column]).issubset(mapping):
                raise ValueError(f'Unexpected or missing category in {FEATURES[column]}')
            values[:, column] = [mapping[v] for v in raw[:, column]]
        if self.interactions:
            # All pairwise products are predefined, never selected from labels.
            values = np.column_stack([values, *[values[:, a] * values[:, b]
                for a, b in combinations(range(len(FEATURES)), 2)]])
        return values


def audit_and_deduplicate(frame):
    if list(frame.columns) != FEATURES + [TARGET] or frame.isna().any().any():
        raise ValueError('Unexpected schema or missing UCI symptom values')
    if set(frame[TARGET]) != {'Positive', 'Negative'}:
        raise ValueError('Expected the documented binary target')
    EarlyStageEncoder().transform(frame[FEATURES])
    groups = frame.groupby(FEATURES, dropna=False)[TARGET].nunique()
    if (groups > 1).any():
        raise ValueError('Conflicting feature-identical labels require a new declared protocol')
    clean = frame.drop_duplicates(subset=FEATURES, keep='first').reset_index(drop=True)
    audit = dict(raw_rows=len(frame), exact_duplicate_rows=int(frame.duplicated().sum()),
        unique_feature_groups=len(groups), conflicting_feature_groups=int((groups > 1).sum()),
        evaluated_unique_rows=len(clean), missing_cells=int(frame.isna().sum().sum()),
        raw_classes={str(k): int(v) for k, v in frame[TARGET].value_counts().items()},
        unique_classes={str(k): int(v) for k, v in clean[TARGET].value_counts().items()},
        policy='One row per identical feature vector; multiplicity is not evidence of independent patients.')
    return clean, audit


def four_client_partition(y, seed):
    """Stratified IID logical sites, fixed from training labels only."""
    y = np.asarray(y)
    if set(np.unique(y)) != {0, 1} or min(np.bincount(y)) < 4:
        raise ValueError('Four clients require at least four examples of each class')
    rng = np.random.default_rng(seed)
    parts = [[] for _ in range(4)]
    for label in (0, 1):
        for cid, values in enumerate(np.array_split(rng.permutation(np.where(y == label)[0]), 4)):
            parts[cid].extend(values.tolist())
    return [np.asarray(p, dtype=int) for p in parts]


class EarlyStageFederatedClassifier(ClassifierMixin, BaseEstimator):
    """Clipped local L-BFGS updates and actual sample-weighted FedAvg.

    Fits encoded coordinates; wrap in a Pipeline with EarlyStageEncoder. Sites
    are simulated in one process. This is neither secure aggregation nor a new
    clinically validated network protocol.
    """
    def __init__(self, l2=.01, rounds=15, proximal_mu=0., random_state=42):
        self.l2, self.rounds = l2, rounds
        self.proximal_mu, self.random_state = proximal_mu, random_state

    def fit(self, X, y):
        X, y = np.asarray(X, dtype=float), np.asarray(y, dtype=int)
        if X.ndim != 2 or y.shape != (len(X),) or not np.isfinite(X).all():
            raise ValueError('Expected aligned finite features and labels')
        parts = four_client_partition(y, self.random_state)
        theta = np.zeros(X.shape[1] + 1)
        server = AdaptiveServer(len(theta))
        self.nonconverged_local_solves_ = 0
        for _ in range(self.rounds):
            updates = []
            for cid, rows in enumerate(parts):
                delta, info = proximal_lbfgs_update(theta, X[rows], y[rows],
                    proximal_mu=self.proximal_mu, l2=self.l2, max_iterations=40, clip_norm=5.)
                self.nonconverged_local_solves_ += int(not info['converged'])
                updates.append(ClientUpdate(cid, len(rows), delta))
            theta, trace = server.step(theta, updates)
        self.parameters_, self.last_round_ = theta, trace
        self.client_counts_ = [len(p) for p in parts]
        self.client_positive_counts_ = [int(y[p].sum()) for p in parts]
        self.n_features_in_, self.classes_ = X.shape[1], np.array([0, 1])
        return self

    def predict_proba(self, X):
        X = np.asarray(X, dtype=float)
        if X.ndim != 2 or X.shape[1] != self.n_features_in_ or not np.isfinite(X).all():
            raise ValueError('Unexpected encoded feature shape or nonfinite value')
        z = X @ self.parameters_[:-1] + self.parameters_[-1]
        p = 1 / (1 + np.exp(-np.clip(z, -30, 30)))
        return np.column_stack([1 - p, p])

    def predict(self, X):
        return (self.predict_proba(X)[:, 1] >= .5).astype(int)
