"""Binary focal-loss local solve; unmodified sample-weighted FedAvg server.

Focal loss is from Lin et al. (ICCV 2017); its effectiveness for this clinical
task is an experiment, not an established benefit or a novel algorithm claim.
"""
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit


def focal_loss_gradient(theta, x, y, *, gamma=2., alpha=.75, l2=.0001):
    theta, x, y = [np.asarray(v, dtype=float) for v in (theta, x, y)]
    if (x.ndim != 2 or not len(x) or theta.shape != (x.shape[1] + 1,) or y.shape != (len(x),)
            or not all(np.isfinite(v).all() for v in (theta, x, y)) or not np.isin(y, [0, 1]).all()
            or not np.isfinite(gamma) or not 0 <= gamma <= 5
            or not np.isfinite(alpha) or not 0 < alpha < 1
            or not np.isfinite(l2) or l2 < 0):
        raise ValueError('Invalid focal-loss features, labels or settings')
    return _loss_gradient_checked_inputs(theta, x, y, gamma, alpha, l2)


def _loss_gradient_checked_inputs(theta, x, y, gamma, alpha, l2):
    """Inputs are validated once at the local solver boundary."""
    z = x @ theta[:-1] + theta[-1]
    signed = 2 * y - 1
    margin = signed * z
    pt, wrong = expit(margin), expit(-margin)
    ce = np.logaddexp(0, -margin)
    weights = np.where(y == 1, alpha, 1 - alpha)
    weights /= weights.sum()
    focus = wrong ** gamma
    loss = np.dot(weights, focus * ce) + l2 / 2 * np.dot(theta[:-1], theta[:-1])
    dz = -signed * weights * focus * (wrong + gamma * pt * ce)
    gradient = np.r_[x.T @ dz + l2 * theta[:-1], dz.sum()]
    return float(loss), gradient


def focal_local_delta(parameters, x, y, *, gamma=2., alpha=.75, l2=.0001,
        max_iterations=40, clip_norm=5.):
    if (not isinstance(max_iterations, int) or isinstance(max_iterations, bool)
            or not 1 <= max_iterations <= 100 or not np.isfinite(clip_norm) or clip_norm <= 0):
        raise ValueError('Invalid local solver settings')
    start = np.asarray(parameters, dtype=float)
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    focal_loss_gradient(start, x, y, gamma=gamma, alpha=alpha, l2=l2)
    solved = minimize(lambda t: _loss_gradient_checked_inputs(t, x, y, gamma, alpha, l2),
        start.copy(), method='L-BFGS-B', jac=True,
        options=dict(maxiter=max_iterations, ftol=1e-10, gtol=1e-6, maxls=20))
    delta = solved.x - start
    if not np.isfinite(delta).all():
        raise ValueError('Nonfinite focal client update')
    norm = float(np.linalg.norm(delta))
    if norm > clip_norm:
        delta *= clip_norm / norm
    return delta, dict(iterations=int(solved.nit), converged=bool(solved.success),
        function_evaluations=int(solved.nfev), pre_clip_norm=norm, gamma=gamma, alpha=alpha)
