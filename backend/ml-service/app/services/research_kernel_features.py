"""Shared data-independent RFF coordinates for a research FedAvg ablation.

Rahimi and Recht (2007) random Fourier features, not a novel algorithm. Public
seed/frequencies are identical on all clients. No patient-derived landmarks.
"""
import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin
from .adaptive_federation import FixedResearchEncoder
from .clinical_profile import ClinicalEncoder


class ClinicalKernelEncoder(TransformerMixin, BaseEstimator):
    def __init__(self, representation='kernel', gamma=.1, components=256, public_seed=20261203):
        self.representation = representation
        self.gamma, self.components, self.public_seed = gamma, components, public_seed

    def fit(self, X=None, y=None):
        if (self.representation not in ('base', 'binned', 'kernel')
                or not np.isfinite(self.gamma) or not 0 < self.gamma <= 10
                or not isinstance(self.components, int) or isinstance(self.components, bool)
                or not 1 <= self.components <= 2048
                or not isinstance(self.public_seed, int) or isinstance(self.public_seed, bool)
                or not 0 <= self.public_seed < 2**32):
            raise ValueError('Invalid fixed kernel-feature protocol')
        self.n_features_in_ = 8
        # The draw never depends on X/y. Base ClinicalEncoder has 18 coordinates.
        rng = np.random.default_rng(self.public_seed)
        self.frequencies_ = rng.normal(0, np.sqrt(2 * self.gamma), size=(18, self.components))
        self.phases_ = rng.uniform(0, 2 * np.pi, self.components)
        return self

    def transform(self, X):
        self.fit()
        base = ClinicalEncoder().fit(None).transform(X)
        if self.representation == 'base':
            return base
        binned = FixedResearchEncoder('clinical', 'binned').fit(None).transform(X)
        if self.representation == 'binned':
            return binned
        rff = np.sqrt(2 / self.components) * np.cos(base @ self.frequencies_ + self.phases_)
        return np.column_stack([binned, rff])
