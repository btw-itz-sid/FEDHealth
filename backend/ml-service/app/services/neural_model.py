"""One-hidden-layer network whose weights travel as a single flat vector.

Every client starts each round from the same global vector, runs mini-batch
SGD locally and returns a delta of the same shape. The server therefore
averages this model exactly as it averages logistic regression.

The starting weights come from a public seed, never from patient records.
A zero start is not usable here: identical hidden units would stay identical.
"""

import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin

MODEL_TYPE = "federated_mlp"


def parameter_count(num_features: int, hidden_units: int) -> int:
    return hidden_units * num_features + 2 * hidden_units + 1


def parameter_names(feature_names: list[str], hidden_units: int) -> list[str]:
    names = [f"h{unit + 1}<-{feature}" for unit in range(hidden_units) for feature in feature_names]
    names += [f"h{unit + 1} bias" for unit in range(hidden_units)]
    names += [f"output<-h{unit + 1}" for unit in range(hidden_units)]
    return [*names, "bias"]


def init_parameters(num_features: int, hidden_units: int, seed: int) -> np.ndarray:
    if num_features < 1 or hidden_units < 1:
        raise ValueError("The network needs at least one input and one hidden unit")
    rng = np.random.default_rng([seed, num_features, hidden_units])
    hidden = rng.normal(0.0, np.sqrt(1.0 / num_features), size=(hidden_units, num_features))
    output = rng.normal(0.0, np.sqrt(1.0 / hidden_units), size=hidden_units)
    return np.concatenate([hidden.ravel(), np.zeros(hidden_units), output, [0.0]])


def _unpack(theta: np.ndarray, num_features: int, hidden_units: int):
    split = hidden_units * num_features
    return (theta[:split].reshape(hidden_units, num_features), theta[split:split + hidden_units],
            theta[split + hidden_units:split + 2 * hidden_units], theta[-1])


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def predict_proba(theta: np.ndarray, X: np.ndarray, hidden_units: int) -> np.ndarray:
    X = np.asarray(X, dtype=np.float64)
    if theta.shape != (parameter_count(X.shape[1], hidden_units),):
        raise ValueError("Parameter vector does not match the network shape")
    hidden_w, hidden_b, output_w, output_b = _unpack(theta, X.shape[1], hidden_units)
    return _sigmoid(np.tanh(X @ hidden_w.T + hidden_b) @ output_w + output_b)


def local_sgd(
    theta: np.ndarray,
    X: np.ndarray,
    y: np.ndarray,
    epochs: int,
    learning_rate: float,
    batch_size: int,
    rng: np.random.Generator,
    hidden_units: int,
    sample_weight: np.ndarray | None = None,
    l2_penalty: float = 1e-4,
    proximal_mu: float = 0.0,
) -> np.ndarray:
    """Mini-batch SGD on weighted log loss. FedProx adds mu/2 * ||theta - start||^2."""
    start = theta.copy()
    theta = theta.copy()
    num_features = X.shape[1]
    split = hidden_units * num_features
    n = len(y)
    for _ in range(epochs):
        order = rng.permutation(n)
        for offset in range(0, n, batch_size):
            batch = order[offset:offset + batch_size]
            Xb, yb = X[batch], y[batch]
            hidden_w, hidden_b, output_w, output_b = _unpack(theta, num_features, hidden_units)
            activation = np.tanh(Xb @ hidden_w.T + hidden_b)
            error = _sigmoid(activation @ output_w + output_b) - yb
            if sample_weight is not None:
                error = error * sample_weight[batch]
            back = np.outer(error, output_w) * (1.0 - activation ** 2)
            gradient = np.empty_like(theta)
            gradient[:split] = (back.T @ Xb / len(batch) + l2_penalty * hidden_w).ravel()
            gradient[split:split + hidden_units] = back.mean(axis=0)
            gradient[split + hidden_units:-1] = activation.T @ error / len(batch) + l2_penalty * output_w
            gradient[-1] = error.mean()
            if proximal_mu:
                gradient += proximal_mu * (theta - start)
            theta -= learning_rate * gradient
    if not np.isfinite(theta).all():
        raise ValueError("Network training diverged; lower the learning rate")
    return theta


class FederatedMLPClassifier(ClassifierMixin, BaseEstimator):
    """Inference wrapper so a federated network is served like any saved pipeline."""

    def __init__(self, hidden_units: int = 16):
        self.hidden_units = hidden_units

    def set_parameters(self, theta, num_features: int) -> "FederatedMLPClassifier":
        theta = np.asarray(theta, dtype=np.float64)
        if theta.shape != (parameter_count(num_features, self.hidden_units),) or not np.isfinite(theta).all():
            raise ValueError("Parameter vector does not match the network shape")
        self.parameters_ = theta
        self.n_features_in_ = num_features
        self.classes_ = np.array([0, 1])
        return self

    def fit(self, X, y=None):
        raise NotImplementedError("Federated networks are trained by the federation loop, not fit()")

    def predict_proba(self, X) -> np.ndarray:
        positive = predict_proba(self.parameters_, np.asarray(X, dtype=np.float64), self.hidden_units)
        return np.column_stack([1.0 - positive, positive])

    def predict(self, X) -> np.ndarray:
        return (self.predict_proba(X)[:, 1] >= 0.5).astype(int)
