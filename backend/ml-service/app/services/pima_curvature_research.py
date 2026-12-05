"""Offline full-batch FedAvg with a SHARED fixed curvature preconditioner.

Not vanilla local-SGD FedAvg or a privacy enhancement. Clients disclose encoded
training Gram matrices to construct H=.25*sum(X'X)/N+L2+jitter. Each client takes
one full-batch preconditioned gradient step from common weights. Sample-weighted
averaging therefore matches a pooled step, up to floating-point arithmetic.

The logistic Hessian is bounded above by .25*X'X/N+L2. The diagonal jitter makes
the fixed matrix positive definite without adding a term to the fitted objective.
No test statistics, label-dependent imputation, clipping or server Adam are used.
"""
import numpy as np
from scipy.linalg import cho_factor, cho_solve
from scipy.special import expit
from .early_stage_research import four_client_partition
from .aggregation_service import ClientUpdate, aggregate_updates


def objective(theta, design, y, l2):
    logits = design @ theta
    loss = np.mean(np.logaddexp(0., logits)-y*logits)+.5*l2*np.dot(theta[:-1], theta[:-1])
    gradient = design.T@(expit(logits)-y)/len(y)
    gradient[:-1] += l2*theta[:-1]
    return float(loss), gradient


def snapshots(x, y, l2, seed, checkpoints):
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if (x.ndim != 2 or not len(x) or not np.isfinite(x).all()
            or y.shape != (len(x),) or not np.isin(y, [0, 1]).all()
            or np.bincount(y.astype(int), minlength=2).min() < 4
            or not np.isfinite(l2) or l2 <= 0
            or not checkpoints or any(not isinstance(r, int) or r <= 0 for r in checkpoints)):
        raise ValueError('Finite aligned binary data, four members/class, positive L2/checkpoints required')
    parts = four_client_partition(y.astype(int), seed)
    design = np.column_stack([x, np.ones(len(x))])
    matrices = [design[rows] for rows in parts]
    gram = sum(a.T@a for a in matrices)/len(y)
    penalty = np.full(design.shape[1], l2); penalty[-1] = 0.
    curvature = .25*gram+np.diag(penalty+1e-8)
    factor = cho_factor(curvature, lower=True, check_finite=True)
    theta = np.zeros(design.shape[1])
    names = [f'coefficient_{j}' for j in range(len(theta)-1)]+['bias']
    initial_loss = objective(theta, design, y, l2)[0]
    history, result = [], {}
    maximum_reference_error = 0.
    for rnd in range(1, max(checkpoints)+1):
        before = theta.copy()
        updates = []
        for cid, (rows, local) in enumerate(zip(parts, matrices)):
            gradient = local.T@(expit(local@before)-y[rows])/len(rows)+penalty*before
            delta = -cho_solve(factor, gradient, check_finite=False)
            updates.append(ClientUpdate(cid, len(rows), delta))
        theta, trace = aggregate_updates(before, updates, names, round_number=rnd)
        _, pooled_gradient = objective(before, design, y, l2)
        pooled_next = before-cho_solve(factor, pooled_gradient, check_finite=False)
        error = float(np.max(np.abs(theta-pooled_next)))
        maximum_reference_error = max(maximum_reference_error, error)
        if not np.isfinite(theta).all():
            raise FloatingPointError('Non-finite fixed-curvature parameters')
        if rnd in checkpoints:
            loss, gradient = objective(theta, design, y, l2)
            history.append(dict(round=rnd, objective=loss, gradient_infinity_norm=float(np.max(np.abs(gradient))),
                max_pooled_step_error_so_far=maximum_reference_error))
            result[rnd] = dict(parameters=theta.copy(), trace=trace, history=list(history),
                initial_objective=initial_loss, curvature=curvature.copy(),
                max_pooled_step_error=maximum_reference_error)
    return result


def predict(theta, x):
    x = np.asarray(x, dtype=float)
    return expit(x@theta[:-1]+theta[-1])
