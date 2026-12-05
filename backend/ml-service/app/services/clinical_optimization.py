"""Portable training-only clinical preprocessing and NumPy MLP inference.

Torch is deliberately a research-training dependency, not a serving dependency.
All metrics here are positive (diabetic) class metrics.
"""
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin, ClassifierMixin
from sklearn.metrics import (roc_auc_score, average_precision_score,
                             precision_recall_curve, auc)
from .clinical_profile import FEATURES, NUMERIC, CATEGORIES, validate_features


def clinical_frame(values):
    frame = values.copy() if isinstance(values, pd.DataFrame) else pd.DataFrame(values, columns=FEATURES)
    if set(frame.columns) != set(FEATURES):
        raise ValueError('Expected exactly eight clinical features')
    for column in NUMERIC:
        frame[column] = pd.to_numeric(frame[column], errors='raise')
    validate_features(frame)
    return frame[FEATURES]


class TrainClinicalEncoder(TransformerMixin, BaseEstimator):
    def __init__(self, variant='standard'):
        self.variant = variant

    @staticmethod
    def summary(values):
        numeric = clinical_frame(values)[NUMERIC].to_numpy(dtype=float)
        return len(numeric), numeric.sum(axis=0), (numeric * numeric).sum(axis=0)

    def fit_summaries(self, summaries):
        if self.variant not in ('standard', 'lab_hinges') or not summaries:
            raise ValueError('Invalid encoder variant or empty summaries')
        count = sum(n for n, _, _ in summaries)
        if count < 1 or any(n < 1 for n, _, _ in summaries):
            raise ValueError('Training summaries require positive sample counts')
        self.mean_ = sum(np.asarray(s, float) for _, s, _ in summaries) / count
        variance = sum(np.asarray(q, float) for _, _, q in summaries) / count - self.mean_**2
        self.scale_ = np.sqrt(np.maximum(variance, 0))
        self.scale_[self.scale_ < 1e-8] = 1.
        if self.mean_.shape != (6,) or not np.isfinite(self.mean_).all() or not np.isfinite(self.scale_).all():
            raise ValueError('Invalid numeric summaries')
        self.train_samples_ = count
        self.n_features_in_ = len(FEATURES)
        return self

    def fit(self, values, y=None):
        return self.fit_summaries([self.summary(values)])

    def transform(self, values):
        frame = clinical_frame(values)
        numeric = frame[NUMERIC].to_numpy(dtype=float)
        z = (numeric - self.mean_) / self.scale_
        cats = [frame[c].eq(v).to_numpy(dtype=float) for c, vs in CATEGORIES.items() for v in vs]
        columns = [z, np.column_stack(cats)]
        if self.variant == 'lab_hinges':
            # Fixed raw-unit knots; population centering/scaling still train-only.
            knots = [(4, v) for v in (4.5, 5., 5.5, 6., 6.5, 7., 8.)]
            knots += [(5, v) for v in (100., 125., 150., 175., 200., 250., 300.)]
            columns.append(np.column_stack([np.maximum(numeric[:, c]-v, 0)/self.scale_[c] for c,v in knots]))
        return np.column_stack(columns).astype(np.float32)


class PortableClinicalMLP(ClassifierMixin, BaseEstimator):
    def __init__(self, hidden=(128,64,32)):
        self.hidden = hidden

    def set_layers(self, weights, biases):
        if len(weights) != len(self.hidden)+1 or len(biases) != len(weights):
            raise ValueError('Incorrect number of layers')
        self.weights_ = [np.asarray(w, np.float32).copy() for w in weights]
        self.biases_ = [np.asarray(b, np.float32).copy() for b in biases]
        dims = (self.weights_[0].shape[1], *self.hidden, 1)
        for i, (w,b) in enumerate(zip(self.weights_, self.biases_)):
            if w.shape != (dims[i+1], dims[i]) or b.shape != (dims[i+1],) or not np.isfinite(w).all() or not np.isfinite(b).all():
                raise ValueError('Incompatible or nonfinite neural layer')
        self.n_features_in_ = dims[0]; self.classes_ = np.array([0,1])
        return self

    def fit(self, X, y=None):
        raise NotImplementedError('Train through the explicit client/server loop')

    def predict_proba(self, X):
        x = np.asarray(X, np.float32)
        if x.ndim != 2 or x.shape[1] != self.n_features_in_ or not np.isfinite(x).all():
            raise ValueError('Invalid encoded clinical matrix')
        for i, (w,b) in enumerate(zip(self.weights_, self.biases_)):
            x = x @ w.T + b
            if i < len(self.weights_)-1:x = np.maximum(x, 0)
        p = 1 / (1 + np.exp(-np.clip(x[:,0].astype(float), -40, 40)))
        return np.column_stack([1-p,p])

    def predict(self, X):
        return (self.predict_proba(X)[:,1] >= .5).astype(int)


def binary_metrics(y, probability, threshold):
    y = np.asarray(y); p = np.asarray(probability, float)
    if (y.ndim != 1 or p.shape != y.shape or not len(y) or not np.isin(y,[0,1]).all()
            or not np.isfinite(p).all() or ((p < 0)|(p > 1)).any()
            or not np.isfinite(threshold) or not 0 <= threshold <= 1):
        raise ValueError('Invalid labels, probabilities or threshold')
    pred = p >= threshold
    tn, fp, fn, tp = [int(v) for v in np.bincount(2*y+pred, minlength=4)]
    has_both = len(np.unique(y)) == 2
    pr, rec, _ = precision_recall_curve(y,p) if has_both else (None,None,None)
    safe = np.clip(p, 1e-12, 1-1e-12)
    return dict(accuracy=(tn+tp)/len(y), precision=tp/max(tp+fp,1), recall=tp/max(tp+fn,1),
        f1=2*tp/max(2*tp+fp+fn,1), specificity=tn/max(tn+fp,1),
        roc_auc=float(roc_auc_score(y,p)) if has_both else None,
        average_precision=float(average_precision_score(y,p)) if has_both else None,
        pr_auc_trapezoid=float(auc(rec,pr)) if has_both else None,
        log_loss=float(-np.mean(y*np.log(safe)+(1-y)*np.log(1-safe))),
        false_negatives=fn,false_positives=fp,confusion_matrix=[[tn,fp],[fn,tp]],
        samples=len(y),positive_samples=int(y.sum()),threshold=float(threshold))


THRESHOLDS = np.linspace(.05,.95,181).round(4)


def threshold_options(y,p):
    # Calculate expensive threshold-independent metrics once.
    common = binary_metrics(y,p,.5)
    rows=[]
    for threshold in THRESHOLDS:
        pred=p>=threshold;tn,fp,fn,tp=[int(v) for v in np.bincount(2*y+pred,minlength=4)]
        rows.append(dict(threshold=float(threshold),accuracy=(tn+tp)/len(y),precision=tp/max(tp+fp,1),
            recall=tp/max(tp+fn,1),f1=2*tp/max(2*tp+fp+fn,1),specificity=tn/max(tn+fp,1),
            false_negatives=fn,false_positives=fp))
    ranking=lambda m:(m['f1'],m['recall'],m['accuracy'],-abs(m['threshold']-.5))
    feasible=[m for m in rows if m['recall']>=.85 and m['precision']>=.8]
    precision_safe=[m for m in rows if m['precision']>=.8]
    primary=max(feasible or precision_safe or rows,key=ranking)
    return dict(primary={**primary,'recall85_precision80_feasible':bool(feasible),
            'roc_auc':common['roc_auc'],'average_precision':common['average_precision']},
        max_f1=max(rows,key=ranking),
        recall85=max([m for m in rows if m['recall']>=.85] or rows,key=ranking),
        accuracy97=max([m for m in rows if m['accuracy']>=.97] or rows,key=ranking),
        table=rows)
