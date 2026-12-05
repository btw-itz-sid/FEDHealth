"""Offline focal-loss neural clients; the server remains exact FedAvg.

Separate from frozen BCE studies. This module has no serving registration.
"""
import numpy as np
from scipy.special import expit
from .deep_fedavg_research import forward


def focal_gradient(theta, x, y, hidden=(32, 16), l2=.0001, positive_weight=4., gamma=1.):
    z, cache = forward(theta, x, hidden)
    y = np.asarray(y, dtype=float)
    if (y.shape != z.shape or not len(y) or not np.isin(y, [0, 1]).all()
            or not np.isfinite(l2) or l2 < 0
            or not np.isfinite(positive_weight) or not 0 < positive_weight <= 100
            or not np.isfinite(gamma) or not 0 <= gamma <= 5):
        raise ValueError('Invalid labels, regularization or focal settings')
    x, z1, a1, z2, a2, w1, w2, w3 = cache
    signed = 2 * y - 1
    margin = signed * z
    pt, wrong = expit(margin), expit(-margin)
    ce = np.logaddexp(0, -margin)
    weights = np.where(y == 1, positive_weight, 1.)
    weights /= weights.sum()
    focus = wrong ** gamma
    loss = np.dot(weights, focus * ce)
    loss += l2 / 2 * sum(float(np.sum(w * w)) for w in (w1, w2, w3))
    d = (-signed * weights * focus * (wrong + gamma * pt * ce))[:, None]
    gw3, gb3 = a2.T @ d + l2 * w3, d.sum(axis=0)
    d2 = (d @ w3.T) * (z2 > 0)
    gw2, gb2 = a1.T @ d2 + l2 * w2, d2.sum(axis=0)
    d1 = (d2 @ w2.T) * (z1 > 0)
    gw1, gb1 = x.T @ d1 + l2 * w1, d1.sum(axis=0)
    return float(loss), np.concatenate([a.ravel() for a in (gw1, gb1, gw2, gb2, gw3, gb3)])


def focal_adam_delta(theta, x, y, *, hidden=(32, 16), l2=.0001, positive_weight=4.,
                     gamma=1., epochs=2, learning_rate=.001, batch_size=256,
                     seed=42, gradient_clip=5., delta_clip=5.):
    if (not isinstance(epochs, int) or isinstance(epochs, bool) or not 1 <= epochs <= 10
            or not isinstance(batch_size, int) or isinstance(batch_size, bool) or batch_size < 1
            or not np.isfinite(learning_rate) or not 0 < learning_rate <= .1
            or not np.isfinite(gradient_clip) or gradient_clip <= 0
            or not np.isfinite(delta_clip) or delta_clip <= 0):
        raise ValueError('Invalid local optimizer settings')
    start = np.asarray(theta, dtype=float)
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    focal_gradient(start, x, y, hidden, l2, positive_weight, gamma)
    current = start.copy()
    m, v, step = np.zeros_like(current), np.zeros_like(current), 0
    rng = np.random.default_rng(seed)
    for _ in range(epochs):
        order = rng.permutation(len(y))
        for offset in range(0, len(y), batch_size):
            rows = order[offset:offset + batch_size]
            _, gradient = focal_gradient(current, x[rows], y[rows], hidden, l2, positive_weight, gamma)
            norm = float(np.linalg.norm(gradient))
            if norm > gradient_clip:
                gradient *= gradient_clip / norm
            step += 1
            m, v = .9 * m + .1 * gradient, .999 * v + .001 * gradient ** 2
            current -= learning_rate * (m / (1 - .9 ** step)) / (np.sqrt(v / (1 - .999 ** step)) + 1e-8)
    delta = current - start
    norm = float(np.linalg.norm(delta))
    if norm > delta_clip:
        delta *= delta_clip / norm
    if not np.isfinite(delta).all():
        raise ValueError('Nonfinite client update')
    return delta, dict(optimizer='local_focal_adam', gamma=gamma, positive_weight=positive_weight,
                       steps=step, pre_clip_delta_norm=norm, adam_state_reset_each_round=True)
