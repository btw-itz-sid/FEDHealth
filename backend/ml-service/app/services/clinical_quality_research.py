"""Train-only observed-mode and marginal-histogram features for clinical FL.

The repeated BMI value is not asserted to be wrong or missing. No rows are
removed/relabelled. Shared histogram/mode summaries are disclosed; no formal DP.
"""
import numpy as np
from scipy.special import ndtri
from sklearn.base import BaseEstimator,TransformerMixin
from .adaptive_federation import FixedResearchEncoder
from .research_interactions import ClinicalRawFrame
from .clinical_profile import BOUNDS

CONTINUOUS=('age','bmi','HbA1c_level','blood_glucose_level')
STEPS=dict(age=.5,bmi=.25,HbA1c_level=.1,blood_glucose_level=5.)


class QualityAwareClinicalEncoder(TransformerMixin,BaseEstimator):
    def __init__(self,variant='mode_cdf'):
        self.variant=variant

    def fit_clients(self,clients):
        if self.variant not in ('control','mode','mode_cdf') or not clients:
            raise ValueError('Expected a quality representation and training clients')
        self.base_=FixedResearchEncoder('clinical','binned').fit(None)
        edges={c:np.linspace(BOUNDS[c][0],BOUNDS[c][1],int(np.ceil((BOUNDS[c][1]-BOUNDS[c][0])/STEPS[c]))+1) for c in CONTINUOUS}
        counts={c:np.zeros(len(edges[c])-1,dtype=np.int64) for c in CONTINUOUS}
        bmi_counts={};n=0
        for supplied in clients:
            frame=ClinicalRawFrame().transform(supplied);n+=len(frame)
            for c in CONTINUOUS:counts[c]+=np.histogram(frame[c].to_numpy(float),bins=edges[c])[0]
            for value,count in frame['bmi'].value_counts().items():
                key=float(value);bmi_counts[key]=bmi_counts.get(key,0)+int(count)
        mode=min(bmi_counts,key=lambda v:(-bmi_counts[v],v))
        self.mode_value_=mode if bmi_counts[mode]/n>=.1 else None
        self.mode_count_=int(bmi_counts[mode]);self.training_samples_=n
        self.histograms_={c:dict(edges=edges[c],counts=counts[c]) for c in CONTINUOUS}
        self.n_features_in_=8
        return self

    def fit(self,X,y=None):return self.fit_clients([X])

    def transform(self,X):
        frame=ClinicalRawFrame().transform(X);base=self.base_.transform(frame)
        if self.variant=='control':return base
        flag=np.zeros(len(frame)) if self.mode_value_ is None else (frame['bmi'].to_numpy(float)==self.mode_value_).astype(float)
        blocks=[base,flag[:,None],base[:,:18]*flag[:,None]]
        if self.variant=='mode_cdf':
            transformed=[]
            for c in CONTINUOUS:
                h=self.histograms_[c];edges=h['edges'];counts=h['counts'];centers=(edges[:-1]+edges[1:])/2
                mid_cdf=(np.cumsum(counts)-.5*counts)/self.training_samples_
                values=np.interp(frame[c].to_numpy(float),centers,mid_cdf,left=0.,right=1.)
                transformed.append(ndtri(np.clip(values,1e-4,1-1e-4)))
            q=np.column_stack(transformed);blocks.append(q)
            blocks.append(np.column_stack([q[:,i]*q[:,j] for i in range(4) for j in range(i+1,4)]))
        result=np.column_stack(blocks)
        if not np.isfinite(result).all():raise ValueError('Nonfinite quality-aware encoding')
        return result
