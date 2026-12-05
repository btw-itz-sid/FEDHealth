"""Isolated eight/ten-input research schemas; never interchangeable app labels."""
from itertools import combinations
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin

SYMPTOM10 = ['Age', 'Gender', 'Polyuria', 'Polydipsia', 'sudden weight loss',
    'weakness', 'Polyphagia', 'visual blurring', 'partial paresis', 'Obesity']


class ResearchFrame(TransformerMixin, BaseEstimator):
    def __init__(self, columns, categorical):
        self.columns, self.categorical = columns, categorical

    def fit(self, X=None, y=None):
        self.n_features_in_ = len(self.columns)
        return self

    def transform(self, X):
        frame = X.copy() if isinstance(X, pd.DataFrame) else pd.DataFrame(X, columns=self.columns)
        if list(frame.columns) != list(self.columns):
            raise ValueError('Research-profile columns or order differ')
        for column in self.columns:
            if column in self.categorical:
                frame[column] = frame[column].astype(object).where(frame[column].notna(), '__missing__').astype(str)
            else:
                frame[column] = pd.to_numeric(frame[column], errors='raise')
                if np.isinf(frame[column].to_numpy(dtype=float)).any():
                    raise ValueError('Infinite numeric research input')
        return frame


class Symptom10Encoder(TransformerMixin, BaseEstimator):
    def __init__(self, interactions=True):
        self.interactions = interactions

    def fit(self, X=None, y=None):
        self.n_features_in_ = 10
        return self

    def transform(self, X):
        frame = ResearchFrame(SYMPTOM10, SYMPTOM10[1:]).transform(X)
        age = frame['Age'].to_numpy(dtype=float)
        if not np.isfinite(age).all() or np.any((age<1) | (age>120)):
            raise ValueError('Invalid symptom age')
        values = [(age-50)/40]
        for column in SYMPTOM10[1:]:
            mapping = {'Male': .5, 'Female': -.5} if column=='Gender' else {'Yes': .5, 'No': -.5}
            if not frame[column].isin(mapping).all():
                raise ValueError('Unexpected symptom category')
            values.append(frame[column].map(mapping).to_numpy(dtype=float))
        base = np.column_stack(values)
        if self.interactions:
            return np.column_stack([base, *[base[:,a]*base[:,b] for a,b in combinations(range(10), 2)]])
        return base


SYNTHETIC8 = ['normalized_age', 'sex_male', 'physically_active', 'no_alcohol',
    'sleep_disorder', 'bmi_gt25', 'hypertension', 'high_cholesterol']


class SyntheticEightEncoder(TransformerMixin, BaseEstimator):
    """Verified Kaggle positions/units, distinct from eight clinical lab fields."""
    def __init__(self, interactions=True):
        self.interactions = interactions

    def fit(self, X=None, y=None):
        self.n_features_in_ = 8
        return self

    def transform(self, X):
        frame = ResearchFrame(SYNTHETIC8, []).transform(X)
        raw = frame.to_numpy(dtype=float)
        if (not np.isfinite(raw).all() or np.any((raw[:,0]<.01)|(raw[:,0]>1.2))
                or not np.isin(raw[:,1:], [0,1]).all()):
            raise ValueError('Expected normalized age and seven binary synthetic factors')
        base = raw.copy();base[:,0] = (base[:,0]-.6)/.3;base[:,1:] -= .5
        if self.interactions:
            return np.column_stack([base,*[base[:,a]*base[:,b] for a,b in combinations(range(8),2)]])
        return base
