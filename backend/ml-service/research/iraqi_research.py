"""Iraqi dataset research utilities. No serving profile or clinical rules."""
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import classification_report, roc_auc_score, average_precision_score, log_loss
from app.services.clinical_optimization import PortableClinicalMLP

FEATURES = ['Gender', 'AGE', 'Urea', 'Cr', 'HbA1c', 'Chol', 'TG', 'HDL', 'LDL', 'VLDL', 'BMI']
TARGETS = dict(accuracy=.97, precision=.95, recall=.95, f1=.95, roc_auc=.97)


def load_data(path):
    frame = pd.read_csv(path)
    if set(frame.columns) != set(FEATURES + ['ID', 'No_Pation', 'CLASS']):
        raise ValueError('Unexpected Iraqi dataset schema')
    frame['CLASS'] = frame.CLASS.astype(str).str.strip().str.upper()
    frame['Gender'] = frame.Gender.astype(str).str.strip().str.upper()
    if not frame.CLASS.isin(['N', 'P', 'Y']).all() or not frame.Gender.isin(['F', 'M']).all():
        raise ValueError('Unknown class or gender; do not silently drop or map records')
    if frame.isna().any().any(): raise ValueError('Missing data requires explicit audit')
    for c in FEATURES[1:]:
        frame[c] = pd.to_numeric(frame[c], errors='raise')
        if not np.isfinite(frame[c]).all(): raise ValueError('Nonfinite clinical feature')
    y = frame.CLASS.eq('Y').to_numpy(dtype=int)
    # Transitive closure: repeated patient identifiers OR equal predictors.
    # Excluding HbA1c here also prevents duplicate profiles crossing ablation folds.
    parent = np.arange(len(frame))
    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i
    for keys in ([str(v).strip() for v in frame.No_Pation],
                 list(frame[[c for c in FEATURES if c != 'HbA1c']].itertuples(index=False, name=None))):
        seen = {}
        for i, key in enumerate(keys):
            if key in seen:
                a, b = root(i), root(seen[key]); parent[max(a,b)] = min(a,b)
            else: seen[key] = i
    groups = np.array([root(i) for i in range(len(frame))], dtype=np.int64)
    audit = dict(records=len(frame), classes=frame.CLASS.value_counts().to_dict(),
        binary_classes={'not_currently_classified_diabetic_N_or_P': int((y==0).sum()), 'diabetic_Y': int(y.sum())},
        missing_values=int(frame.isna().sum().sum()), repeated_patient_entries=int(frame.No_Pation.duplicated().sum()),
        identical_full_feature_entries=int(frame.duplicated(FEATURES).sum()),
        identical_without_hba1c_entries=int(frame.duplicated([c for c in FEATURES if c != 'HbA1c']).sum()),
        evaluation_groups=int(len(np.unique(groups))), largest_group=int(pd.Series(groups).value_counts().max()),
        mixed_label_groups=int(pd.DataFrame({'g':groups,'y':y}).groupby('g').y.nunique().gt(1).sum()),
        all_records_preserved=True, excluded_predictors=['ID', 'No_Pation'],
        grouping='Transitive patient number OR identical non-HbA1c predictor profile; same groups for both ablations',
        suspicious_but_retained={'Chol_zero': int(frame.Chol.eq(0).sum()), 'HbA1c_below_2': int(frame.HbA1c.lt(2).sum())})
    return frame, y, groups, audit


class IraqiResearchEncoder:
    def __init__(self, include_hba1c=True, hinges=False):
        self.include_hba1c, self.hinges = include_hba1c, hinges
        self.features = [c for c in FEATURES if include_hba1c or c != 'HbA1c']

    def raw(self, frame):
        missing = set(self.features) - set(frame.columns)
        if missing: raise ValueError(f'Missing features: {sorted(missing)}')
        gender = frame.Gender.astype(str).str.strip().str.upper()
        if not gender.isin(['F', 'M']).all(): raise ValueError('Invalid Gender')
        x = frame[self.features].copy(); x['Gender'] = gender.eq('M').astype(float)
        x = x.to_numpy(dtype=float)
        if not np.isfinite(x).all(): raise ValueError('Nonfinite feature')
        return x

    def fit(self, frame):
        x = self.raw(frame)
        self.scaler = StandardScaler().fit(x)
        self.knots = np.quantile(x[:, 1:], [.1, .25, .5, .75, .9], axis=0)
        return self

    def transform(self, frame):
        x = self.raw(frame); z = self.scaler.transform(x)
        if self.hinges:
            h = [np.maximum(x[:, 1:] - knot, 0) / self.scaler.scale_[1:] for knot in self.knots]
            z = np.column_stack([z, *h])
        return z.astype(np.float32)


def metrics(y, p, threshold=.5, pred=None):
    y, p = np.asarray(y, int), np.asarray(p, float)
    if not np.isfinite(p).all() or ((p<0)|(p>1)).any(): raise ValueError('Invalid scores')
    pred = (p >= threshold).astype(int) if pred is None else np.asarray(pred, int)
    tn, fp, fn, tp = np.bincount(2*y + pred, minlength=4).tolist()
    accuracy = (tn+tp)/len(y); recall = tp/max(tp+fn,1); specificity = tn/max(tn+fp,1)
    return dict(accuracy=accuracy, precision=tp/max(tp+fp,1), recall=recall,
        f1=2*tp/max(2*tp+fp+fn,1), specificity=specificity, balanced_accuracy=(recall+specificity)/2,
        roc_auc=float(roc_auc_score(y,p)), average_precision=float(average_precision_score(y,p)),
        log_loss=float(log_loss(y,p,labels=[0,1])), confusion_matrix=[[tn,fp],[fn,tp]],
        per_class=classification_report(y,pred,labels=[0,1],target_names=['N_or_P','Y'],output_dict=True,zero_division=0),
        samples=len(y), threshold=float(threshold) if np.isscalar(threshold) else None)


def achieved(m):
    return all(m[k] >= v for k,v in TARGETS.items())


def rank(m):
    # Minority specificity matters; retain positive precision/recall where feasible.
    return (achieved(m), m['recall'] >= .95 and m['precision'] >= .95,
            m['accuracy'], m['specificity'], m['balanced_accuracy'], m['f1'], m['roc_auc'], -m['log_loss'])


def cutoff(y, p):
    # Small validation cohorts: exhaustive unique-score sweep, exact ties retained.
    choices = np.unique(np.r_[.5, p])
    return max((metrics(y,p,float(t)) for t in choices), key=lambda m: (rank(m), -abs(m['threshold']-.5)))


def portable(model, hidden):
    import torch
    layers = [m for m in model if isinstance(m, torch.nn.Linear)]
    return PortableClinicalMLP(tuple(hidden)).set_layers(
        [l.weight.detach().numpy() for l in layers], [l.bias.detach().numpy() for l in layers])
