"""Fixed extra interaction coordinates; eight clinical inputs remain unchanged."""
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from .adaptive_federation import FixedResearchEncoder
from .clinical_profile import FEATURES, validate_features


class ClinicalRawFrame(TransformerMixin, BaseEstimator):
    """Keep the native eight-feature schema for a research boosting pipeline."""
    def fit(self, X=None, y=None):
        self.n_features_in_ = 8
        return self

    def transform(self, X):
        frame = X.copy() if isinstance(X, pd.DataFrame) else pd.DataFrame(X, columns=FEATURES)
        if list(frame.columns) != FEATURES:
            raise ValueError('Expected the ordered eight clinical fields')
        from .clinical_profile import NUMERIC
        for column in NUMERIC:
            frame[column] = pd.to_numeric(frame[column], errors='raise')
        validate_features(frame)
        return frame


class ClinicalInteractionEncoder(TransformerMixin, BaseEstimator):
    """Public grids, no fitted knots, pooled statistics or target dependence.

    These are representation ablations, not validated medical decision rules.
    Encoded-coordinate count is distinct from the eight raw input fields.
    """
    def __init__(self, variant='lab_grid'):
        self.variant = variant

    def fit(self, X=None, y=None):
        if self.variant not in ('lab_grid', 'lab_age_bmi_grid'):
            raise ValueError('Unknown fixed interaction grid')
        self.n_features_in_ = 8
        return self

    def transform(self, X):
        self.fit()
        frame = ClinicalRawFrame().transform(X)
        base = FixedResearchEncoder('clinical', 'binned').fit_transform(frame)
        lab = frame['HbA1c_level'].to_numpy(dtype=float)
        glucose = frame['blood_glucose_level'].to_numpy(dtype=float)
        terms = [(lab > a) & (glucose > b)
            for a in (4., 5., 5.5, 6., 6.5, 7., 8.)
            for b in (90., 110., 130., 150., 170., 190., 210., 230., 250.)]
        if self.variant == 'lab_age_bmi_grid':
            age, bmi = frame['age'].to_numpy(dtype=float), frame['bmi'].to_numpy(dtype=float)
            terms.extend((age > a) & (bmi > b)
                for a in (20., 40., 60., 80.) for b in (20., 25., 30., 35., 40.))
        return np.column_stack([base, *terms]).astype(float)
