"""Train-only frozen-error weighting for warm-start neural FedAvg research.

Weights are supplied only for training rows. The server still averages compatible
parameter deltas using original sample counts, never the loss-weight sums.
"""
import numpy as np
from scipy.special import expit
from .deep_fedavg_research import forward


def error_weights(y, anchor_score, cutoff, positive_multiplier=3., negative_multiplier=2.):
    y, p = np.asarray(y, float), np.asarray(anchor_score, float)
    if (y.ndim != 1 or not len(y) or p.shape != y.shape or not np.isin(y, [0, 1]).all()
            or not np.isfinite(p).all() or ((p < 0) | (p > 1)).any()
            or not np.isfinite(cutoff) or not 0 < cutoff < 1
            or not all(np.isfinite(v) and 1 <= v <= 100 for v in (positive_multiplier, negative_multiplier))):
        raise ValueError('Invalid training anchor scores, labels or multipliers')
    pred = p >= cutoff
    return np.where((y == 1) & ~pred, positive_multiplier,
                    np.where((y == 0) & pred, negative_multiplier, 1.)).astype(float)


def weighted_gradient(theta, x, y, weights, hidden=(32, 16), l2=.0001):
    z, cache = forward(theta, x, hidden)
    y, weights = np.asarray(y, float), np.asarray(weights, float)
    if (not len(y) or y.shape != z.shape or weights.shape != y.shape or not np.isin(y, [0, 1]).all()
            or not np.isfinite(weights).all() or ((weights <= 0) | (weights > 100)).any()
            or not np.isfinite(l2) or l2 < 0):
        raise ValueError('Invalid training labels, row weights or penalty')
    x, z1, a1, z2, a2, w1, w2, w3 = cache
    normalized = weights / weights.sum()
    d = (normalized * (expit(z) - y))[:, None]
    gw3, gb3 = a2.T @ d + l2 * w3, d.sum(axis=0)
    d2 = (d @ w3.T) * (z2 > 0)
    gw2, gb2 = a1.T @ d2 + l2 * w2, d2.sum(axis=0)
    d1 = (d2 @ w2.T) * (z1 > 0)
    gw1, gb1 = x.T @ d1 + l2 * w1, d1.sum(axis=0)
    loss = np.dot(normalized, np.logaddexp(0, z) - y * z)
    loss += l2 / 2 * sum(float(np.sum(w * w)) for w in (w1, w2, w3))
    return float(loss), np.concatenate([v.ravel() for v in (gw1, gb1, gw2, gb2, gw3, gb3)])


def local_delta(theta, x, y, weights, *, hidden=(32, 16), l2=.0001, epochs=2,
                learning_rate=.0003, batch_size=256, seed=42, gradient_clip=5., delta_clip=5.):
    if (not isinstance(epochs, int) or isinstance(epochs, bool) or not 1 <= epochs <= 10
            or not isinstance(batch_size, int) or isinstance(batch_size, bool) or batch_size < 1
            or not np.isfinite(learning_rate) or not 0 < learning_rate <= .1
            or not np.isfinite(gradient_clip) or gradient_clip <= 0
            or not np.isfinite(delta_clip) or delta_clip <= 0):
        raise ValueError('Invalid local optimizer settings')
    start = np.asarray(theta, float)
    x, y, weights = np.asarray(x, float), np.asarray(y, float), np.asarray(weights, float)
    weighted_gradient(start, x, y, weights, hidden, l2)
    current = start.copy(); m = np.zeros_like(current); v = np.zeros_like(current); step = 0
    rng = np.random.default_rng(seed)
    for _ in range(epochs):
        order = rng.permutation(len(y))
        for offset in range(0, len(y), batch_size):
            rows = order[offset:offset + batch_size]
            _, g = weighted_gradient(current, x[rows], y[rows], weights[rows], hidden, l2)
            norm = float(np.linalg.norm(g))
            if norm > gradient_clip:
                g *= gradient_clip / norm
            step += 1
            m, v = .9 * m + .1 * g, .999 * v + .001 * g ** 2
            current -= learning_rate * (m / (1 - .9 ** step)) / (np.sqrt(v / (1 - .999 ** step)) + 1e-8)
    delta = current - start; norm = float(np.linalg.norm(delta))
    if norm > delta_clip:
        delta *= delta_clip / norm
    if not np.isfinite(delta).all():
        raise FloatingPointError('Nonfinite hard-example update')
    return delta, dict(steps=step, pre_clip_delta_norm=norm, adam_state_reset_each_round=True)
