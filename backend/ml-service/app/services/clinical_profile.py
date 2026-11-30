"""Fixed, shared feature coordinates for the separate Kaggle research profile.

HbA1c/glucose are contemporaneous measurements: this is current-status
classification, not prediction of future diabetes or a clinical diagnosis.
"""
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin

FEATURES = ['gender', 'age', 'hypertension', 'heart_disease', 'smoking_history', 'bmi', 'HbA1c_level', 'blood_glucose_level']
TARGET = 'diabetes'
CATEGORIES = {'gender': ['Female', 'Male', 'Other'],
              'smoking_history': ['No Info', 'never', 'former', 'current', 'not current', 'ever']}
NUMERIC = ['age', 'hypertension', 'heart_disease', 'bmi', 'HbA1c_level', 'blood_glucose_level']
CENTERS = np.array([40, 0, 0, 28, 5.5, 150], dtype=float)
SCALES = np.array([30, 1, 1, 15, 2, 100], dtype=float)
BOUNDS = {'age': (.01, 120), 'hypertension': (0, 1), 'heart_disease': (0, 1),
          'bmi': (10, 100), 'HbA1c_level': (2, 20), 'blood_glucose_level': (20, 500)}
PARAMETERS = NUMERIC + [f'{field}={category}' for field, values in CATEGORIES.items() for category in values] + ['HbA1c_squared', 'glucose_squared', 'HbA1c_x_glucose', 'bias']
PROTOCOL = {'id': 'clinical-poly-logreg-v1', 'features': FEATURES, 'parameterNames': PARAMETERS,
            'numericFeatures': NUMERIC, 'centers': CENTERS.tolist(), 'scales': SCALES.tolist(), 'categories': CATEGORIES,
            'encoder': 'fixed_clinical_polynomial_v1', 'localEpochs': 5, 'learningRate': .05, 'batchSize': 256,
            'seed': 42, 'testFraction': .2, 'validationFraction': .2, 'balanceClasses': False,
            'clipNorm': 5, 'l2Penalty': .0001, 'decisionThreshold': .35}


def validate_features(frame: pd.DataFrame) -> None:
    if set(frame.columns) != set(FEATURES) or frame.empty:
        raise ValueError('Expected exactly the eight clinical-demographic research features')
    if frame.isna().any().any():
        raise ValueError('Every clinical-demographic feature is required')
    for column, values in CATEGORIES.items():
        if not frame[column].isin(values).all():
            raise ValueError(f'Unsupported category in {column}')
    for column, (low, high) in BOUNDS.items():
        if not pd.api.types.is_numeric_dtype(frame[column]):
            raise ValueError(f'{column} must be numeric')
        values = frame[column].to_numpy(dtype=float)
        if not np.isfinite(values).all() or np.any((values < low) | (values > high)):
            raise ValueError(f'{column} must be finite and in [{low}, {high}]')
    for column in ('hypertension', 'heart_disease'):
        if not frame[column].isin([0, 1]).all():
            raise ValueError(f'{column} must be 0 or 1')


def validate_labeled(frame: pd.DataFrame) -> None:
    if set(frame.columns) != set(FEATURES + [TARGET]) or len(frame) > 100000:
        raise ValueError('Expected eight clinical-demographic features and diabetes, at most 100,000 rows')
    validate_features(frame[FEATURES])
    if set(frame[TARGET].unique()) != {0, 1} or frame[TARGET].value_counts().min() < 20:
        raise ValueError('Both diabetes classes need at least 20 labeled records')
    if frame.duplicated(subset=FEATURES).any():
        raise ValueError('Remove duplicate or conflicting feature records before splitting')


class ClinicalEncoder(TransformerMixin, BaseEstimator):
    """No fitted population statistics or patient landmarks are shared.

    Squared laboratory terms and their interaction are a fixed polynomial
    basis, not medical decision thresholds. Column order is part of protocol.
    """
    def fit(self, X, y=None):
        self.n_features_in_ = len(FEATURES)
        return self

    def transform(self, X):
        frame = X.copy() if isinstance(X, pd.DataFrame) else pd.DataFrame(X, columns=FEATURES)
        for column in NUMERIC:
            frame[column] = pd.to_numeric(frame[column], errors='raise')
        validate_features(frame[FEATURES])
        numeric = (frame[NUMERIC].to_numpy(dtype=float) - CENTERS) / SCALES
        categories = [frame[column].eq(value).to_numpy(dtype=float) for column, values in CATEGORIES.items() for value in values]
        return np.column_stack([numeric, *categories, numeric[:, 4] ** 2, numeric[:, 5] ** 2, numeric[:, 4] * numeric[:, 5]])


def local_delta(parameters, x, y, train, round_number, client_id, *, learning_rate=.05, balanced=True, local_epochs=5, batch_size=256, proximal_mu=0.):
    """One client's clipped update. proximal_mu > 0 adds the FedProx term; 0 is the FedAvg protocol."""
    current = np.array(parameters, dtype=float)
    start = current.copy()
    local_x, local_y = x[train], y[train]
    frequency = np.bincount(local_y, minlength=2)
    weights = len(train) / (2 * frequency[local_y]) if balanced else np.ones(len(train))
    rng = np.random.default_rng(42 + client_id * 1000 + round_number)
    for _ in range(local_epochs):
        order = rng.permutation(len(train))
        for offset in range(0, len(train), batch_size):
            batch = order[offset:offset + batch_size]
            probability = 1 / (1 + np.exp(-np.clip(local_x[batch] @ current[:-1] + current[-1], -35, 35)))
            error = (probability - local_y[batch]) * weights[batch]
            pull = proximal_mu * (current - start) if proximal_mu else None
            current[:-1] -= learning_rate * ((local_x[batch].T @ error) / len(batch) + .0001 * current[:-1])
            current[-1] -= learning_rate * error.mean()
            if pull is not None:
                current -= learning_rate * pull
    delta = current - start
    norm = np.linalg.norm(delta)
    if norm > 5:
        delta *= 5 / norm
    if not np.isfinite(delta).all():
        raise ValueError('Nonfinite clinical client update')
    return delta.tolist()
