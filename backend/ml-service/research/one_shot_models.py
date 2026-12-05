"""Bounded research helpers; these are not clinical diagnostic rules."""
import numpy as np
from sklearn.tree import DecisionTreeClassifier
from app.services.clinical_optimization import TrainClinicalEncoder, binary_metrics
from app.services.deep_fedavg_research import probability

LABS = ['HbA1c_level', 'blood_glucose_level']
HIDDEN = (128, 64)


def laboratory_histogram(frame, y):
    values = np.column_stack([frame[LABS].to_numpy(float), y])
    cells, counts = np.unique(values, axis=0, return_counts=True)
    return cells, counts


def fit_router(histograms):
    cells = np.concatenate([v[0] for v in histograms])
    counts = np.concatenate([v[1] for v in histograms])
    # Weighted histogram fitting permits client aggregate summaries, not raw rows.
    router = DecisionTreeClassifier(max_depth=3, min_weight_fraction_leaf=.008,
                                    random_state=42)
    router.fit(cells[:, :2], cells[:, 2].astype(int), sample_weight=counts)
    return router


def route(router, frame):
    leaf = router.apply(frame[LABS].to_numpy(float))
    p = router.predict_proba(frame[LABS].to_numpy(float))[:, 1]
    count = router.tree_.weighted_n_node_samples[leaf]
    p = (p * count + 1) / (count + 2)
    return p, (p > .005) & (p < .995)


def transform(encoder, frame):
    z = encoder.transform(frame)
    pairs = [(4, 5), (0, 3), (0, 4), (0, 5), (3, 4), (3, 5)]
    return np.column_stack([z] + [z[:, a] * z[:, b] for a, b in pairs])


def predict(bundle, frame):
    if bundle['kind'] == 'ensemble':
        return np.mean([predict(b, frame) for b in bundle['members']], axis=0)
    p, overlap = route(bundle['router'], frame)
    x = transform(bundle['encoder'], frame.loc[overlap])
    if overlap.any():
        if bundle['kind'] == 'mlp':
            p[overlap] = probability(bundle['theta'], x, HIDDEN)
        else:
            p[overlap] = bundle['model'].predict_proba(x)[:, 1]
    return p


def frontier(y, p):
    """O(n log n) exact unique-score sweep, respecting tied predictions."""
    y, p = np.asarray(y, int), np.asarray(p, float)
    assert y.ndim == 1 and y.shape == p.shape and np.isfinite(p).all()
    order = np.argsort(-p, kind='stable')
    scores, labels = p[order], y[order]
    ends = np.r_[np.flatnonzero(np.diff(scores)), len(y) - 1]
    tp = np.cumsum(labels)[ends]
    fp = ends + 1 - tp
    fn, tn = y.sum() - tp, len(y) - y.sum() - fp
    pr = tp / (tp + fp)
    re = tp / y.sum()
    f1 = 2 * tp / np.maximum(2 * tp + fp + fn, 1)
    acc = (tp + tn) / len(y)
    common = binary_metrics(y, p, .5)
    feasible = (acc >= .97) & (pr >= .8) & (re >= .85) & (f1 >= .82) & (common['roc_auc'] >= .97)
    eligible = np.flatnonzero(feasible if feasible.any() else pr >= .8)
    if not len(eligible):
        eligible = np.arange(len(ends))
    i = max(eligible, key=lambda j: (f1[j], re[j], acc[j], scores[ends[j]]))
    return dict(selected=binary_metrics(y, p, float(scores[ends[i]])),
                joint_feasible=bool(feasible.any()), precision_floor_feasible=bool((pr >= .8).any()),
                max_f1=float(f1.max()), precision_at_recall85=float(pr[re >= .85].max()),
                recall_at_precision80=float(re[pr >= .8].max()) if (pr >= .8).any() else 0.,
                unique_cutoffs=len(ends))
