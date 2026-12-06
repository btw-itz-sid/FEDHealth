"""Assemble verified evidence; never fits a model, alters a dataset or deploys."""
from pathlib import Path
import os,sys,json,hashlib,shutil,zipfile,subprocess,csv,textwrap
ROOT=Path(__file__).resolve().parents[1]
os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'tmp/matplotlib-final-package'))
sys.path.insert(0,str(ROOT/'backend/ml-service/research'))
import numpy as np,pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch,FancyArrowPatch
from matplotlib.backends.backend_pdf import PdfPages
from PIL import Image
# PDF-only utilities from bundled runtime; do not replace project NumPy/Pandas.
sys.path.append(str(Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/python/Lib/site-packages'))
from pypdf import PdfReader,PdfWriter

OUT=ROOT/'output/FedHealth-Final-Publication-Package'
RUN=ROOT/'backend/ml-service/research/runs'
NETWORK=ROOT/'tmp/iraqi-real-stack-EPO6ti'
OLD=ROOT/'output/iraqi-publication-20261206-v2'
def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,v):Path(p).write_text(json.dumps(v,indent=2,allow_nan=False),encoding='utf8')
def doc(name,text): (OUT/name).write_text(text.strip()+'\n',encoding='utf8')
def table(headers,rows):
    return '| '+' | '.join(headers)+' |\n| '+' | '.join(['---']*len(headers))+' |\n'+'\n'.join('| '+' | '.join(str(v) for v in row)+' |' for row in rows)
def pct(v):return f'{v*100:.2f}%'

def main():
    if OUT.exists():raise SystemExit('Refusing to overwrite the final publication package')
    OUT.mkdir(parents=True);(OUT/'figures').mkdir();(OUT/'evidence').mkdir();(OUT/'screenshots').mkdir()
    matched=read(RUN/'iraqi-matched-v1-20261206/results.json');protocol=read(RUN/'iraqi-matched-v1-20261206/protocol.json')
    dp=read(RUN/'iraqi-dp-v1-20261206/results.json');dp_protocol=read(RUN/'iraqi-dp-v1-20261206/protocol.json')
    historical=read(ROOT/'docs/benchmarks/iraqi-bounded-v1.json');fold=read(RUN/'iraqi-final-v1/metrics.json')
    xai=read(RUN/'iraqi-shap-v1-20261206/results.json');integration=read(NETWORK/'combined-final-result.json')
    completion=read(NETWORK/'completion-20261206-result.json');browser=read(NETWORK/'xai-browser-20261206-result.json')
    verification=read(ROOT/'docs/benchmarks/final-completion-20261206.json')
    verification['release']['prepared_local_commit']=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    selected=next(r for r in matched['results'] if r['method']=='selected_http')
    primary=[r for r in matched['results'] if r['seed']==20261205]
    rows=[]
    def row(method,scope,m,**extra):
        m=dict(m);m.setdefault('positive_f1',m['f1']);m.setdefault('minority_f1',m['per_class']['N_or_P']['f1-score']);m.setdefault('macro_f1',m['per_class']['macro avg']['f1-score'])
        cm=m['confusion_matrix']
        return dict(method=method,evaluation_scope=scope,metrics=m,**extra)
    for r in matched['results']:
        rows.append(row(r['method'],'frozen_outer_fold0_199_public_records',r['metrics'],seed=r['seed'],training_seconds=r['training_seconds'],communication=r['communication'],same_checkpoint_as='selected_http' if r['method']=='iid_fedavg' and r['seed']==20261205 else None))
    for r in dp['results']:
        rows.append(row(r['method'],'same_fold0_conditional_DP_mechanism_not_matched_encoder',r['metrics'],training_seconds=r['training_seconds'],communication=r['communication'],epsilon=r['epsilon'],delta=r['delta']))
    for profile,v in historical['profiles'].items():
        for method in ('baseline','centralized','selected_nested_oof'):
            rows.append(row(profile+'__'+method,'historical_5fold_grouped_OOF_1000_distinct_scope',v[method],architecture='HistGradientBoosting' if method=='centralized' else 'historical_fold_specific_MLP_procedure'))
    rows.append(row('exported_fold0_checkpoint','single_export_of_outer_fold0_not_full_development_refit',fold))
    complete=dict(created='2026-12-06',metrics_units='fractions [0,1]; durations seconds; payload bytes; null means not recorded',results=rows,
        matched_grouped_95ci=matched['grouped_bootstrap_95ci'],paired_grouped_difference_95ci=matched['paired_difference_vs_selected_http_95ci'],
        seed_sensitivity=matched['three_seed_stability'],hospital_results=matched['hospital_results'],train_distributions=matched['train_distributions'],
        dp=dp,dp_accountant_interpretation='Reference Opacus accounting for fixed sampling schedules; no verified end-to-end add/remove or replace-one bound for published counts/routing, historical models and SHAP releases. See DIFFERENTIAL_PRIVACY_RESULTS.md.',dataset=historical['dataset'],dataset_sha256=historical['source_sha256'],
        shap=dict(model_id=xai['model_id'],model_sha256=xai['model_sha256'],method=xai['method'],global_importance=xai['global_importance']),
        scopes={'fivefold':'1000 OOF predictions from fold-specific selected procedures','fold0_export':'801 development /199 test; not full-development final refit',
            'selected_http':'4 independent processes,13 rounds,6081 parameters; same checkpoint as primary IID comparison',
            'dp':'3 offline simulations, four distinct client models/engines each; not HTTP DP support; public routing and non-private historical releases outside accountant'})
    save(OUT/'COMPLETE_RESULTS.json',complete)
    metrics_keys=['accuracy','precision','recall','positive_f1','minority_f1','macro_f1','specificity','balanced_accuracy','roc_auc','average_precision','pr_auc_trapezoid']
    flat=[]
    for r in rows:
        m=r['metrics'];cm=m['confusion_matrix']
        flat.append({k:r.get(k) for k in ['method','evaluation_scope','seed','training_seconds','epsilon','delta','same_checkpoint_as']}|{k:m.get(k) for k in metrics_keys}|dict(samples=m['samples'],tn=cm[0][0],fp=cm[0][1],fn=cm[1][0],tp=cm[1][1],logical_training_parameter_bytes=r.get('communication',{}).get('training_parameter_bytes')))
    pd.DataFrame(flat).to_csv(OUT/'COMPLETE_RESULTS.csv',index=False)
    pd.DataFrame([dict(method=r['method'],seed=r['seed'],hospital=r['hospital'],**{k:v for k,v in r['metrics'].items() if np.isscalar(v)}) for r in matched['hospital_results']]).to_csv(OUT/'evidence/HOSPITAL_RESULTS.csv',index=False)
    for source,dest in [(RUN/'iraqi-matched-v1-20261206/convergence.csv','MATCHED_CONVERGENCE.csv'),(RUN/'iraqi-dp-v1-20261206/convergence.json','DP_CONVERGENCE.json'),(RUN/'iraqi-matched-v1-20261206/predictions.csv','MATCHED_TEST_SCORES.csv'),(RUN/'iraqi-dp-v1-20261206/predictions.csv','DP_TEST_SCORES.csv')]:shutil.copy2(source,OUT/'evidence'/dest)
    # Evidence is selected explicitly: no raw clinical records, secrets or tensors.
    for source,dest in [(ROOT/'docs/benchmarks/iraqi-bounded-v1.json','HISTORICAL_HBA1C_ABLATION.json'),(RUN/'iraqi-final-v1/provenance.json','EXPORTED_FOLD0_PROVENANCE.json')]:shutil.copy2(source,OUT/'evidence'/dest)
    save(OUT/'evidence/VERIFICATION.json',verification)
    save(OUT/'evidence/INTEGRATION_CHECKS.json',dict(status=integration['status'],checks=integration['checks'],model_id=integration['model_id'],network_metrics=integration['network_metrics']))
    save(OUT/'evidence/COMPLETION_CHECKS.json',completion)
    save(OUT/'evidence/SHAP_BROWSER_CHECKS.json',browser)
    # Protocols contain indices/coordinates, no raw patient rows.
    save(OUT/'evidence/MATCHED_PROTOCOL.json',protocol);save(OUT/'evidence/DP_PROTOCOL.json',dp_protocol)
    dp_table=table(['Noise sigma','Accuracy','Recall','Positive F1','Minority F1','Specificity','ROC-AUC','Accountant epsilon (reference)','Seconds'],[[r['noise_multiplier'],*[pct(r['metrics'][k]) for k in ['accuracy','recall','positive_f1','minority_f1','specificity','roc_auc']],f"{r['epsilon']:.4f}",f"{r['training_seconds']:.2f}"] for r in dp['results']])
    performance=table(['Method','Accuracy','Precision','Recall','Positive F1','N/P F1','Balanced acc.','ROC-AUC'],[[r['method'],*[pct(r['metrics'][k]) for k in ['accuracy','precision','recall','positive_f1','minority_f1','balanced_accuracy','roc_auc']]] for r in primary])
    doc('FINAL_RESEARCH_EVIDENCE.md',f'''# Verified FedHealth research evidence - 6 December 2026

This is evidence for a research prototype, not the paper itself or a claim of clinical validity. The selected network remains 61 ->64 ->32 ->1 (6,081 parameters), four independent Python hospital clients and13 sample-weighted communication rounds. No accuracy search or new dataset was used in this phase.

## Primary matched comparison

{performance}

All rows above use the same frozen public outer fold0 (199 records). IID seed20261205 and selected_http refer to the SAME checkpoint, not two independent successes. Centralized and local-only use the fixed same neural update kernel and26 epochs; they are not optimized state-of-the-art centralized baselines. Non-IID improves positive recall but reduces specificity (77.42% versus87.10% IID). No universal superiority conclusion is supported.

## Distinct evidence scopes

- Historical five-fold grouped selected procedure: {pct(historical['profiles']['with_hba1c']['selected_nested_oof']['accuracy'])} accuracy; {pct(historical['profiles']['with_hba1c']['selected_nested_oof']['f1'])} positive F1. This is not a single checkpoint.
- Exported fold0 checkpoint: {pct(fold['accuracy'])} accuracy; {pct(fold['f1'])} positive F1;801 development/199 test. Not a full-development refit.
- Actual HTTP network: {pct(selected['metrics']['accuracy'])} accuracy;{pct(selected['metrics']['positive_f1'])} F1;confusion matrix {selected['metrics']['confusion_matrix']}. A separately trained network checkpoint.
- This final phase added three DP noise-utility experiments. All predicted every held-out record positive at the frozen0.5 cutoff. They are negative utility results and are not assessment replacements.

Machine-readable tables include all13 matched method/seed rows, three DP rows, six historical ablation rows and the exported checkpoint. Metrics are fractions, not percentages. Blank CSV cells/null JSON values mean unavailable, not zero. PR-AUC uses average precision; separately named trapezoidal area is included where calculated. Do not pool different scopes into a single ranked leaderboard.

Start with MODEL_METHODOLOGY.md, DATASET_AND_PREPROCESSING.md, COMPLETE_RESULTS.csv, DIFFERENTIAL_PRIVACY_RESULTS.md and LIMITATIONS.md. Figures1-14 are the previously checked publication figures, unchanged. Additional pages show DP, architecture and actual local application screenshots. Historical PIMA/Kaggle artifacts remain local and are indexed separately rather than mixed into Iraqi comparisons.
''')
    doc('MODEL_METHODOLOGY.md',f'''# Frozen neural methodology

Protocol: iraqi-research-mlp-fedavg-v2. Encoder:11 clinical features plus50 positive-part hinge coordinates, five knots for each of10 numeric predictors. Gender is F=0/M=1. Each hinge uses max(x-knot,0)/scale. The frozen reference encoder's means, scales and knots were fitted on the original801 outer-fold0 development records; these coordinates are reused unchanged for matched methods. This restricts the independent evaluation scope to that held-out fold.

Network: Linear61x64+b64 ->ReLU ->Linear64x32+b32 ->ReLU ->Linear32x1+b1. Parameter counts:3,968+2,080+33=6,081. Sigmoid converts the last logit to positive probability. Stored order is W1 row-major,b1,W2 row-major,b2,W3,b3. Shared initialization is data-independent Xavier using public seed20261205. The NumPy/TypeScript initialization parity test checks all6,081 coordinates.

Loss: weighted binary cross-entropy; fixed weight1.5 for N/P,1.0 for Y; no label-derived weighting in the matched procedure. Adam learning rate0.003; batch32; two local epochs per round; L2 coefficient0.0001;13 rounds. Adam moments reset at each round. Local parameter changes are norm-clipped to5 before aggregation. This UPDATE clipping is not per-example DP clipping.

FedAvg: w_(t+1)=w_t + SUM_k[(n_k/SUM_j n_j)*Delta_k,t]. All four clients receive w_t, perform their own forward/backward passes, and submit their parameter delta and sample count. The actual coordinator persists every accepted update and weighted global result in PostgreSQL. Raw CSV rows are not part of the independent-client protocol. Browser uploads/simulations have a different, centralized data flow.

Cutoff0.5 is frozen from the selected development procedure. The final matched experiments and DP experiments do not select thresholds on the199 test records. Original bounded model selection used grouped development-only validation and retained fold-specific selected procedures; see preserved historical report. No new optimization in this phase.

Matched seeds:20261205,20261206,20261207; split/partition seed42; Non-IID label-skew Dirichlet alpha0.3 with fixed feasibility seeds71031+attempt. Bootstrap seed81821,1,000 whole-group draws. Three seeds quantify sensitivity, not three independently sampled populations. All three configurations/results are retained rather than choosing the best seed.

DP uses the same61/64/32/1 dimensions and13x2 schedule, but a separate data-independent hinge encoder, Opacus1.5.4, PyTorch2.9.1 float32, Poisson sampling and per-example gradient clipping1.0. Adam acts on DP-SGD gradients (DP-Adam); this is not ordinary unmodified SGD. See its complete fixed protocol and scope below. It is not a strictly matched isolation of noise alone.

SHAP: KernelExplainer of the ACTUAL saved HTTP checkpoint; identity probability link;16 training-only reference groups;512 sampled coalitions;l1_reg=0. The11 original clinical features define coalitions; all derived hinges move together. All199 test records are explained after fitting. Exact checkpoint binding, assessment ownership, version, saved probability/rounding and numerical additivity are verified. The public training references are carried in private model metadata for deployment rather than clinical rows in Git.
''')
    dist=historical['dataset'];train_labels=pd.read_csv(RUN/'iraqi-matched-v1-20261206/predictions.csv').known_label
    features=[['Gender','Recorded gender; F/M encoding','source categorical'],['AGE','Age','years assumed; source dictionary incomplete'],['Urea','Urea measurement','source units not verified'],['Cr','Creatinine measurement','source units not verified'],['HbA1c','Glycated haemoglobin measurement','source units not independently verified'],['Chol','Cholesterol','source units not verified'],['TG','Triglycerides','source units not verified'],['HDL','High-density lipoprotein','source units not verified'],['LDL','Low-density lipoprotein','source units not verified'],['VLDL','Very-low-density lipoprotein','source units not verified'],['BMI','Body mass index','usual kg/m2; source dictionary incomplete']]
    doc('DATASET_AND_PREPROCESSING.md',f'''# Iraqi dataset and preprocessing

Source: Ahlam Rashid (2020), Diabetes Dataset, Mendeley Data, version1; DOI[10.17632/wj9rwkp9c2.1](https://doi.org/10.17632/wj9rwkp9c2.1), CC BY4.0. The source describes records extracted from Medical City Hospital and Al-Kindy Teaching Hospital in Iraq. Our Hospital A-D labels are SIMULATED partitions, not those institutions. No hospital provenance is inferred for individual CSV rows.

Local source: Datasets/Dataset of Diabetes .csv. SHA-256: `{historical['source_sha256']}`. All1,000 records retained; Y844,N103,P53. Binary Y=844 positive; N/P=156 not currently classified diabetic. P is not asserted healthy. This is contemporaneous classification, not future-onset forecasting. No new dataset cleaning/change was performed in the final phase.

Whitespace and label case normalized; Gender normalized F/M. ID and No_Pation excluded from predictors. Repeated patient numbers OR identical non-HbA1c feature profiles are connected transitively into the SAME evaluation group. {dist['evaluation_groups']} groups; largest{dist['largest_group']} records;{dist['repeated_patient_entries']} repeated patient entries;{dist['identical_full_feature_entries']} identical full-feature entries;{dist['mixed_label_groups']} mixed-label groups. Zero missing entries. Suspicious values were audited and retained ({json.dumps(dist['suspicious_but_retained'])}); no test-driven row deletion.

Five frozen stratified GROUP folds are preserved. Matched study uses only outerfold0:801 development records (676Y/125N/P),199 test records (168Y/31N/P),151 held-out groups. No group overlap. No new tuning validation split is needed for the fixed matched runs. For the historical nested procedure, grouped inner development splits are in the original manifests; the199 test rows were not used to tune that procedure. They have since been repeatedly inspected, so this is reused evaluation, not untouched new external confirmation.

{table(['Feature','Meaning','Units / documentation'],features)}

The primary source does not specify a complete units dictionary or an independently audited label adjudication protocol. Do not silently convert these columns into PIMA/Kaggle units or combine the schemas. The original dataset lists a sugar measurement concept, but the actual CSV's11 model predictors are those listed here; do not invent a glucose column.

HbA1c-inclusive and HbA1c-excluded models are separate historical ablations using the same grouping. Selected OOF without HbA1c:accuracy{pct(historical['profiles']['without_hba1c']['selected_nested_oof']['accuracy'])},F1{pct(historical['profiles']['without_hba1c']['selected_nested_oof']['f1'])}. Neither ablation alone establishes freedom from label leakage; laboratory values may have contributed to the diabetes label. Exact ablation/class-wise results are preserved in evidence/HISTORICAL_HBA1C_ABLATION.json.

IID assignment uses four stratified grouped partitions of the development cohort; held-out hospital assignment is fixed independently by grouped stratification. Non-IID assignment uses whole training groups and label-skew Dirichlet alpha0.3, minimum20 records per hospital (fixed feasibility procedure, no score selection). The exact row assignments and their distributions are in evidence/MATCHED_PROTOCOL.json and COMPLETE_RESULTS.json. For DP, this public routing is fixed side information, not a privacy-protected grouping algorithm.
''')
    doc('DIFFERENTIAL_PRIVACY_RESULTS.md',f'''# Separate Opacus experiments: exact privacy scope

{dp_table}

delta=0.00001 for each conditional mechanism bound. All three runs use13 communication rounds x2 local epochs. C=1.0 clips each record's entire parameter-gradient norm; Gaussian standard deviation is sigma*C BEFORE expected-batch normalization. Fixed negative class weight1.5 is inside the per-record loss. Adam receives clipped/noised gradients; L2 optimizer postprocessing and final delta norm clipping5 do not expose unnoised per-example gradients. Models start from public Xavier initialization, NEVER the fitted non-private checkpoint.

Each client uses an Opacus Poisson loader: q=1/ceil(n_k/32); each epoch has ceil(n_k/32) steps; expected batch size is the framework's n_k*q normalization, not necessarily32. Empty batches still take a noise-only step. Each client's RDPAccountant persists across all13 rounds (optimizer moments reset, accountant does not). Exact q,steps and histories are in COMPLETE_RESULTS.json. Sequential local-step composition and conversion to epsilon use the framework's RDP orders; four fixed disjoint client populations allow a conditional parallel bound=max(client epsilon).

Releasing ALL THREE runs on the same training cohort requires sequential composition. Their histories are merged in RDP space before converting at the same delta; the resulting worst-client conditional epsilon is **{dp['combined_three_runs']['epsilon']:.6f}**, not three unrelated budget claims. Independent randomness seeds for noise/sampling use OS entropy and are not saved. Public initialization is reproducible; realized DP weights/probabilities are preserved and reload exactly; stochastic training cannot be replayed bit-for-bit from published initialization alone.

## Why these are not end-to-end formal privacy claims

Privacy unit is one training RECORD, not a patient. The accountant uses the subsampled Gaussian add/remove-record convention CONDITIONAL on a fixed, publicly known split/hospital routing and public sample-count weights. Cohort construction, label-stratified routing, transitive profile grouping and sample counts were not privatized. Do not claim membership/count privacy or privacy for a new private grouping operation. Patient numbers repeat, so one person's records may affect more than one clipped example; record-level bounds do not equal patient-level bounds.

Important qualification:the actual dataset loader derives its sample rate,number of steps and aggregation weights from published client counts. A standard add/remove neighbor changes those counts;conditioning them as fixed public metadata is not a proof of an end-to-end add/remove-record guarantee, nor a proof for replace-one adjacency. The numeric epsilons are therefore REFERENCE accountant outputs for the stated fixed sampling schedules,not a verified DP bound for the full executed pipeline. Establishing such a bound requires a separately reviewed fixed-capacity/null-record mechanism or private count/routing/preprocessing accounting,with the correct adjacency analysis. No such extension was retroactively assumed for these three runs. Reporting as noise-utility analysis is required.

Data-dependent mean/scale/quantile fitting of the non-private encoder is excluded. The DP experiments instead use pre-existing fixed v1 engineering centers/scales and data-independent offsets[-1,-0.5,0,0.5,1] for each numeric hinge grid. These are not refitted. No balancing/SMOTE, test-selected thresholds, private warm start, private training loss output or private SHAP background is used. Reported convergence uses PUBLIC held-out loss evaluated on DP weights (postprocessing); it never tunes a configuration.

The public evaluation cohort is outside the protected training unit. This is NOT a DP release of confidential held-out labels. Existing raw public SHAP backgrounds, historical models and other non-private releases are outside these accountants. If those releases on the same protected cohort are considered jointly, there is NO finite end-to-end epsilon established by this work.

secure_mode=False uses PyTorch pseudo-random noise; the cryptographically hardened Opacus/torchcsprng path was not verified here. Numerical/RNG implementation attacks are outside the experimental accountant. Coordinator sees local noised updates; clients must implement clipping/noise honestly. No secure aggregation, client-level DP, patient-level DP or malicious-client guarantees. Therefore use the paper wording **'Opacus-accounted conditional training mechanism and noise-utility study'**, not 'the application guarantees differential privacy'. Historical 'DP-configured' results remain historical unverified configurations.

## Utility outcome and comparability

All three froze cutoff0.5 and produced confusion matrix[[0,31],[0,168]]:100% diabetic recall but0% specificity,0% minority F1 and50% balanced accuracy. High positive F1 in this imbalanced cohort must not be presented as successful clinical discrimination. These candidates are inactive and do not replace the non-private model.

The baseline uses the same architecture/cohort/schedule/loss/learning rate, but a DIFFERENT data-fitted encoder, non-Poisson batches and NumPy float64. DP candidates use data-independent hinges, PyTorch float32, per-example clipping and stochastic Gaussian noise. Thus the utility drop cannot be attributed to Gaussian noise alone. Only these three predetermined configurations were run; no post-test threshold adjustment or tuning was performed. One noise realization per configuration; grouped CIs are conditional on those realizations, not uncertainty across private-training randomness.

Opacus1.5.4 /Torch2.9.1 versions and candidate hashes are included. The DP experiment is offline orchestration of four separate client model/engine instances, not DP support in the actual HTTP hospital coordinator. Per-example clipping arithmetic, accountant continuation/composition, parameter ordering and checkpoint reload were tested. Source:[PrivacyEngine](https://opacus.ai/api/privacy_engine.html),[RDPAccountant](https://opacus.ai/api/accounting/rdp.html).
''')
    ci=matched['grouped_bootstrap_95ci']['selected_http'];diff=matched['paired_difference_vs_selected_http_95ci']['centralized']['accuracy']
    doc('STATISTICAL_ANALYSIS.md',f'''# Conditional uncertainty and comparisons

Primary test:199 records in151 dependent patient/profile groups,31 minority records. All1,000 paired bootstrap replicates resample whole held-out groups with replacement using seed81821; all methods use the SAME bootstrap draws. Report95% percentile intervals. Rows per replicate may differ because groups vary in size. Samples without both classes are rejected for AUC computation.

{table(['HTTP metric','95% lower','95% upper'],[[k,pct(v['lower']),pct(v['upper'])] for k,v in ci.items()])}

HTTP minus centralized accuracy difference95% CI is[{diff['lower']*100:.3f},{diff['upper']*100:.3f}] percentage points. It crosses zero; do not claim a statistically established accuracy advantage. See COMPLETE_RESULTS.json for paired differences for every metric and other comparators. Group bootstrap accounts for dependent test records but not the full uncertainty of model selection, historical test reuse, hospital transport or external populations. No confirmatory p-value or multiplicity-adjusted superiority test is claimed.

Three fixed seeds are summarized separately as means/sample SD in COMPLETE_RESULTS.json and figure12. Rankings can change with seed. The single selected HTTP checkpoint is not repeatedly retrained or counted as three seeds; primary IID reuses it. The other two IID seeds are separately trained simulations. Central/local/Non-IID have three fixed fits each. No best-seed selection.

DP intervals use the same whole-group resampling protocol, conditional on ONE noise realization per configuration. No uncertainty over private noise was estimated. The accuracy target97% remains unmet by the selected network. Historical five-fold OOF results combine out-of-fold predictions, while mean/SD across folds describes split sensitivity; neither is the same as a checkpoint's independent test score.

Definitions: sensitivity/recall=TP/(TP+FN); specificity=TN/(TN+FP);positive F1=2TP/(2TP+FP+FN);minority F1=2TN/(2TN+FP+FN);macro F1=mean of both F1s;balanced accuracy=(recall+specificity)/2. ROC-AUC uses continuous probability; PR-AUC is average precision, with separately labeled trapezoidal area where present. Undefined quantities are null where the serving interface lacks a valid denominator.
''')
    doc('SYSTEM_ARCHITECTURE.md','''# Implemented system and data boundaries

React/Vite/TypeScript web app ->NestJS /api/v1 ->Neon-compatible PostgreSQL and internal authenticated FastAPI ML service. JWT HttpOnly cookies authenticate people; hospital membership scopes research resources; administrator review controls model release/activation. Environment secrets never enter the publication package. PostgreSQL stores users, datasets/CSV bytes (browser simulations), history, model artifacts/metadata and federation rounds. Model metadata and artifact hashes bind predictions/explanations to a version.

Independent-client path:four Python processes each read their own local CSV and validate its selected profile. Each receives the same versioned encoder/architecture and global initialization. Forward propagation/backpropagation happens inside each process. Authenticated session-specific credentials protect coordinator routes. Each POST contains model delta,training count,round and base hash, not raw rows. Coordinator checks shape/finiteness/identity/round/base-hash, serializes concurrent updates, persists sample-weighted aggregation and redistributes global weights. Each client evaluates its own held-out records and submits confusion counts; a final candidate is registered inactive. Counts alone cannot yield pooled ROC/PR curves; reported research curves come from separately saved, public held-out local evaluation evidence.

The61->64->32->1 MLP profile is distinct from historical929-parameter Iraqi v1 and the existing PIMA/Kaggle logistic protocols. Parameter shapes and encoder version cannot be mixed. A standalone static frontend needs the API proxy; Vite5173 proxies all /api routes; direct local coordinator default is127.0.0.1:3001. Authentication/session secrets are environment or masked-input values, not command arguments or logs.

Browser training simulations are a DIFFERENT path:CSV uploads reach the server, which stores them and centrally simulates clients. Dataset library upload remains PIMA-format by design. Clinical/Iraqi independent-client CSVs stay local; their assessment and CSV/ZIP batch routes use schema-specific validation. Batch assessment uploads send input records to the server for inference and are not the hospital-local training privacy workflow.

Serving uses reviewed/released registry artifacts. Individual/CSV/ZIP predictions select a compatible model schema. KernelSHAP operates on an owned stored Iraqi assessment, verifies artifact/version/probability and uses a training-only reference. Private model metadata can carry that reference through database restoration without raw clinical rows in Git. Global importance is a frozen cohort summary, not a fresh population causal effect.

DP is an OFFLINE experimental extension with four independent client model/PrivacyEngine objects in one orchestrator, not implemented in the HTTP coordinator/client protocol. The actual HTTP path remains non-private beyond retaining raw rows locally. Neither path implements secure aggregation. Logical payload5,059,392 training bytes is not measured wire traffic.
''')
    limitations=['Four logical hospitals are simulated partitions of one public dataset; the network processes are independent, the institutions are not.',
        'The Iraqi source has only1,000 records,156 N/P minority records and31 minority test records; confidence intervals are wide.',
        'HbA1c and other diagnostic measurements may overlap the original labeling criteria; label provenance/adjudication is incomplete. Ablation does not eliminate this risk.',
        'Task is current-status classification, not future diabetes onset, treatment selection or clinical diagnosis.',
        'The same public outer-fold0 cohort has been inspected repeatedly. It is not fresh external validation or a new confirmatory test.',
        'No prospective, external hospital or clinical validation is available. No all-datasets/general-world superiority claim is supported.',
        'Minority F1 and specificity remain limitations; Non-IID recall improves at the expense of specificity. All three DP candidates fail minority classification at the frozen cutoff.',
        'Conditional group intervals and three seeds do not capture all selection/noise/transport uncertainty. No universally superior ranking is established.',
        'DP budgets cover a conditional training mechanism with public routing/counts only; no end-to-end, membership/count, patient, client, secure aggregation or cryptographic production guarantee.',
        'Historical non-private models, grouping/statistics and SHAP releases are not retrospectively made private by the new DP experiments.',
        'Communication numbers describe logical tensor serialization budgets. Actual HTTP/TLS/JSON bytes, retries and historical network training wall time were not measured.',
        'KernelSHAP is approximate and background-dependent. Correlated features affect attributions; explanations are not causal medical conclusions.',
        'Selected HTTP accuracy94.47% remains below the aspirational97% target. Centralized HGB results are separate architectures/scopes, not federated scores.',
        'Free Render is a staging demonstration with cold starts, ephemeral files and limited resources; authenticated public Iraqi/SHAP release remains unverified until separately approved deployment.']
    doc('LIMITATIONS.md','# Limitations to carry into the paper\n\n'+'\n\n'.join(f'{i+1}. {t}' for i,t in enumerate(limitations)))
    mem=browser.get('windows_service_memory',[]);peak=sum(r['PeakWorkingSet64'] for r in mem if r['ProcessName'] in ['node','python'])/1048576
    doc('DEPLOYMENT_VERIFICATION.md',f'''# Release preparation and exact public status

Read-only Render inspection:service srv-dc63cd2jnfac73dhu3g0;Docker Free;Oregon;main branch;Dockerfile ./Dockerfile.staging;context .;auto-deploy OFF;health path /api/v1/health/ready. Last successful deployed commit **67af64910f878a16a6b3772a3dc17e49ae0b8593** (deploy dep-dc77ee49v7es73akhqsg). This is older than the local Iraqi/SHAP implementation. No settings or environment values were changed/revealed.

Public checks:{json.dumps(verification['public_health'])}. Models returned401 unauthenticated, as expected. Current active public model IDs and current production migration table are **not verified**:no authenticated application session/database inspection was performed. An anonymous200 readiness response is not a migration inventory. Do not infer current model accuracy from the local candidate.

Local final tests:{verification['tests']['python_passed']} targeted Python tests;{verification['tests']['api_passed']} API tests across{verification['tests']['api_suites']} suites;both builds passed. Initial full API test run hit sandbox rename errors in temporary directories; the same persistence tests passed using workspace-local TEMP/TMP. The new real upload check found a genuine hidden-column CSV byte-loss bug in the outdated local checkout;metadata-only partial updates fixed it and the real test passed afterward. The current upstream main already contained the same fix plus restoration improvements;those12 upstream files were incorporated and retested before this release.

The final full API invocation passed97 tests and hit one5-second cold PGlite startup timeout. The affected six-test suite then passed with an explicit30-second allowance on only that database regression test. All98 unique tests were covered across those invocations. An additional broad core-Python suite did not complete within this bounded session and was interrupted;no passing result is claimed for it. The51 targeted research/serving tests passed separately. Full Linux CI remains a release gate.

Actual retained PostgreSQL test cluster:6 migrations applied. Backup created with pg_dump custom format, restored using pg_restore into a NEW isolated database, and counts for users/datasets/models/federation sessions/predictions/migrations and stored CSV bytes/round JSON compared. Details in evidence/COMPLETION_CHECKS.json. This is a verified TEST backup, **not a verified current production backup**. The dump stays private and is excluded from this ZIP.

Memory:observed Windows API+Python process-tree sum of individual peak working sets {peak:.1f}MiB (not simultaneous Linux cgroup peak, and not a load test). Render dashboard shows512MB RAM/0.1CPU. The measured research inference fits locally under that nominal limit, but Linux Docker build/runtime and concurrent workloads remain a release gate. Docker is unavailable locally. SHAP-only serving dependencies were added to Dockerfile.staging; Torch/Opacus/plotting are excluded from the serving requirements. SHAP is lazy-imported and serialized. Do not assume free-plan clinical/production readiness.

Prepared private candidate:output/private-release/iraqi-20261206/. Original pipeline hash is unchanged. Metadata embeds the bound training-only SHAP reference so database restoration can restore explanations without clinical rows in Git. Candidate prediction/explanation reload passed. Candidate remains inactive and unregistered in production. No private candidate files are included here.

## Release steps requiring explicit owner approval

1. Securely provision database access outside chat/logs. Inventory applied production migrations and released/active model IDs with a read-only admin/database session.
2. Create a timestamped current-production pg_dump custom backup via private environment credentials, record SHA256, restore it into a NEW isolated database and verify counts, model artifact hashes, round JSON and CSV bytes. Freeze the backup manifest and record the previous active model/commit. Do not overwrite/drop a production database for a restore rehearsal.
3. Run Linux CI/Docker image build and a512MB-cgroup inference+SHAP+batch check. Review migration diff; this phase adds no migration files. The startup script automatically runs pending migrations, so a deployment itself is a database-change boundary and requires approval.
4. Only after explicit approval:push the prepared local commit, deploy that exact commit manually in Render, and verify /login,/api/v1/health,/api/v1/health/ready and authenticated ordinary-user/admin flows. Retain all existing environment variables/users/datasets/artifacts.
5. After separate review/approval, import the private Iraqi candidate as INACTIVE with original model/version/hash and exact fold0 evaluation provenance; validate prediction/SHAP parity after a restart. Review and release/activate only through the existing administrator registry controls. Do not copy OOF scores into its checkpoint metrics.
6. Verify four-client federation, CSV/ZIP and SHAP on the public release. If failing, stop activation and use Render's previous successful release; retain data and candidate inactive. Do not run destructive migration reversions or restore over new user data without a separately reviewed recovery plan.

## Commands (instructions only; no public action executed)

```powershell
# Local preparation/build (already executed)
npm --prefix backend/api run build
npm --prefix frontend run build
backend/ml-service/.venv/Scripts/python.exe scripts/prepare_iraqi_release.py
# Requires installed Docker, uses a separate release tag
docker build -f Dockerfile.staging -t fedhealth:iraqi-release .
# AFTER explicit owner approval and the backup/CI gates above
git push origin HEAD
# Render Dashboard -> Manual Deploy -> Deploy a specific commit -> prepared SHA
```

Set PGHOST/PGPORT/PGDATABASE/PGUSER/PGPASSWORD privately in the process environment;never paste a connection URI/password into history or documentation. Use `pg_dump -Fc --no-owner --no-acl -f <private-new-backup.dump>` and `pg_restore --list <private-new-backup.dump>`;the list check alone is NOT a restore verification. Run pg_restore only into a new disposable isolated database with its own environment. Production backup/migration/active-model verification remains an explicit blocker, not a completed task.

[Render free service limitations](https://render.com/docs/free). No upgrades/purchases,Git push,production migrations,deployment or public activation occurred in this session.
''')
    doc('REPRODUCIBILITY_GUIDE.md',r'''# Reproduce without overwriting evidence

The publication ZIP excludes raw CSVs, trusted checkpoints and database dumps. Obtain the public source from its cited DOI and verify SHA256 first. Obtain preserved trusted model artifacts through the project owner; never load untrusted joblib/pickle files. PRESERVED_MODEL_MANIFEST.json maps local artifact paths to hashes. The frozen split/protocol and evidence files are included, but original full training artifacts remain local. Do not rerun an existing study output directory:research scripts intentionally refuse to overwrite it.

Install core ML requirements from backend/ml-service/requirements.lock.txt; optional SHAP from requirements-serving-explainability.txt,plotting from requirements-explainability.txt;optional DP from requirements-dp.txt. Torch can be installed in a separate environment;the local run used tmp/torch-research-deps. No noise seeds are distributed;exact saved prediction/checkpoint replay is possible, exact stochastic private refitting is intentionally not promised.

Commands from repository root:

```powershell
# Tests; requires locally preserved evidence fixtures for research replay tests
backend/ml-service/.venv/Scripts/python.exe -m pytest backend/ml-service/tests/test_iraqi_explainability.py backend/ml-service/tests/test_iraqi_dp.py backend/ml-service/tests/test_iraqi_research_network.py backend/ml-service/tests/test_iraqi_network_mlp.py backend/ml-service/tests/test_iraqi_serving.py backend/ml-service/tests/test_batch_evaluation.py backend/ml-service/tests/test_prediction_service.py -q
npm --prefix backend/api test -- --runInBand
npm --prefix backend/api run build
npm --prefix frontend run build
# Frozen matched study, SHAP and DP research sources (already completed; do not overwrite runs)
backend/ml-service/.venv/Scripts/python.exe backend/ml-service/research/run_iraqi_matched.py
backend/ml-service/.venv/Scripts/python.exe backend/ml-service/research/explain_iraqi_network.py
backend/ml-service/.venv/Scripts/python.exe backend/ml-service/research/run_iraqi_dp.py
```

The three DP noise multipliers0.8/1.2/2.0,threshold0.5,13 rounds,2 local epochs and data-independent encoder are predeclared in DP_PROTOCOL.json. Their exact per-client accountants/checkpoint hashes and test scores are in COMPLETE_RESULTS.json. To replay statistics/curves, use the published score tables and whole-group bootstrap seed81821. Refit into a new versioned study only with a new declared protocol, not by deleting these outputs.

Four independent actual-client demonstration:

1. Start configured local PostgreSQL/Nest/FastAPI and the frontend. Use a LOCAL test database, not production .env credentials. Existing scripts/start-backend.ps1 starts the backends;Vite is frontend npm run dev. Use API origin127.0.0.1:3001, or Vite5173 only while its /api proxy is running.
2. Admin creates four assigned hospital research accounts and an Iraqi research-MLP session in Hospital federation. Profile must be iraqi-research-mlp-fedavg-v2,13 rounds. Download each hospital's separate session credential via the masked operator flow. Do not put keys in argv.
3. Each operator opens its own terminal/process, selects its own local labeled Iraqi CSV and uses FEDHEALTH_CLIENT_KEY as a private process environment variable. Repeat for A-D:

```powershell
$sessionKey = Read-Host 'Hospital session key' -AsSecureString
$env:FEDHEALTH_CLIENT_KEY = [Net.NetworkCredential]::new('', $sessionKey).Password
try {
  backend/ml-service/.venv/Scripts/python.exe backend/hospital-client/agent.py --server http://127.0.0.1:3001 --session <session-id> --csv C:\hospital\hospital-A.csv
} finally { Remove-Item Env:FEDHEALTH_CLIENT_KEY }
```

4. Watch rounds and the aggregation inspector;register final candidate inactive. Ordinary client data uses its local group-aware train/validation/test splitting and MUST receive its own evaluation. Do not paste the frozen199-record study metrics onto arbitrary new CSVs.
5. For the exact frozen real-stack integration, from backend/api run `node -r ts-node/register/transpile-only test/run-iraqi-stack.ts`. It creates a NEW isolated PostgreSQL cluster and four client processes, using preserved fixture preparation;it is a test harness, not a production deployment. PostgreSQL binaries default tmp/tools/pgsql/bin. The accepted existing run is tmp/iraqi-real-stack-EPO6ti,which should be preserved.
6. Scoped retained-cluster checks:`node -r ts-node/register/transpile-only test/verify-iraqi-frontend.ts ../../tmp/iraqi-real-stack-EPO6ti --completion-only` or `--xai-only`. These create only local test records and stop services afterward. Completion checks create a new isolated restore database;do not confuse its backup with production backup.

The hospital kit and full masked-credential operator procedure are in docs/HOSPITAL_OPERATOR_QUICKSTART.md. Independent-client credentials expire and are bound to a session/participant;never share one key among all hospitals. Raw rows stay local only during this training path;assessment/batch uploads are server-side inference.
''')
    doc('REFERENCES_AND_DATASET_SOURCES.md','''# Verified sources (checked6 December2026)

1. Rashid,A.(2020). Diabetes Dataset. Mendeley Data,v1. DOI10.17632/wj9rwkp9c2.1. https://data.mendeley.com/datasets/wj9rwkp9c2/1 . CC BY4.0. Primary source for local Iraqi CSV provenance. The complete label adjudication and units dictionary are not supplied there;do not invent them.
2. McMahan,H.B.et al. Communication-Efficient Learning of Deep Networks from Decentralized Data. AISTATS2017,PMLR54. https://arxiv.org/abs/1602.05629 . DOI10.48550/arXiv.1602.05629(arXiv record). Source of sample-weighted model averaging,not evidence of superiority of this application.
3. Lundberg,S.M.and Lee,S.-I.(2017). A Unified Approach to Interpreting Model Predictions. https://arxiv.org/abs/1705.07874 . DOI10.48550/arXiv.1705.07874(arXiv record). KernelExplainer implementation reference:https://shap.readthedocs.io/en/latest/generated/shap.KernelExplainer.html . Background/sample/coalition choices affect explanations.
4. Yousefpour,A.et al.(2021/2022). Opacus:User-Friendly Differential Privacy Library in PyTorch. https://arxiv.org/abs/2109.12298 . DOI10.48550/arXiv.2109.12298(arXiv record). Implementation docs:https://opacus.ai/api/privacy_engine.html and https://opacus.ai/api/accounting/rdp.html . Use the pinned local1.5.4 implementation/protocol,not undocumented current-default assumptions.
5. Mironov,I.(2017). Renyi Differential Privacy. IEEE CSF2017,pp263-275. DOI10.1109/CSF.2017.11. https://arxiv.org/abs/1702.07476 . Framework for cumulative RDP composition;not proof that data-dependent preprocessing or historical releases were accounted.
6. Render official Free service documentation:https://render.com/docs/free . Deployment limitations and cold starts;current service state was inspected separately in the dashboard. No claim that this is a clinically validated production service.

PIMA/Kaggle artifacts are preserved as historical work. Their existing dataset source notes remain in data/README.md and docs/DATASET_AUDIT.md;this final Iraqi evidence package does not assert matched comparisons or new citations for unrelated datasets. Do not cite unidentified 'Kumar et al.~90%' or rank unexamined literature protocols against these numbers. This is not a systematic state-of-the-art literature review or a novelty certificate.
''')
    # Model manifest references only; no model or raw reference bytes enter ZIP.
    paths=set()
    for base in [ROOT/'backend/ml-service/models',RUN]:
        for pattern in ('*.joblib','*.pt','*parameters.npy'):
            paths.update(p for p in base.rglob(pattern) if p.is_file())
    paths.update(p for p in (ROOT/'tmp').glob('iraqi-real-stack-*/models/*/pipeline.joblib'))
    models=[dict(path=str(p.relative_to(ROOT)).replace('\\','/'),bytes=p.stat().st_size,sha256=sha(p)) for p in sorted(paths)]
    save(OUT/'PRESERVED_MODEL_MANIFEST.json',dict(scope='Referenced artifacts only; not included in package, not all temporary arrays are models',artifacts=models))
    doc('FINAL_PROJECT_STATUS.md',f'''# Final bounded-session status

Completed locally:three predetermined Opacus experiments/accountants;actual negative utility results;inactive checkpoints and exact reload;per-example clipping arithmetic tests;full{verification['tests']['api_passed']}-test API regression run;{verification['tests']['python_passed']} targeted Python tests;both builds;real authentication/role/upload/logout-login checks;verified test PostgreSQL backup/restore;SHAP assessment/download and private metadata reference restoration;Render read-only release/settings check;private inactive candidate preparation;publication evidence/figures/package.

Reused completed evidence rather than retraining:actual four-process HTTP MLP federation,13 persisted rounds,weighted aggregation over all6,081 parameters,global redistribution,mid-round and full-stack restart recovery,registry provenance,CSV/ZIP/class-wise prediction and primary matched comparisons/SHAP. Actual network94.47% accuracy/96.70% positive F1. No further optimization. Aspirational97% target unmet.

Verified functional fix:dataset validation now updates only metadata and cannot clear hidden persistent CSV bytes. Added regression tests and real restored-database evidence. Added serving-only SHAP dependencies and restored-metadata reference fallback;clinical background rows excluded from Git/Docker source context.

Not complete / exact blockers:

- No current-production database backup verified;only the isolated database backup was restored. Current production active model IDs and applied migration inventory were not authenticated/queried.
- Linux Docker image build and512MB load/cgroup memory acceptance not run (Docker unavailable). Local measured process peaks are supporting evidence,not a Linux capacity guarantee.
- Additional broad core-Python suite was interrupted without a completed result. The51 targeted tests passed;complete Linux CI remains pending. All98 unique API cases passed across the full run and affected-suite rerun;the cold database test now has an explicit30-second allowance.
- Local source commit/release status is in RELEASE_MANIFEST.json;no push,production migration,deploy or public model activation is authorized in this phase. Explicit owner approval is required after the backup/CI gates.
- Public Iraqi/SHAP/CSV/four-client acceptance on the new release is pending because the live service remains67af649. Existing public health/ready/login passed.
- DP is offline noise-utility research with conditional accounting;it is not an end-to-end,patient-level,secure-aggregation or cryptographically hardened public feature. All three DP models fail minority classification at the fixed threshold and remain inactive.

No raw datasets,patient reference rows,credentials,checkpoints,dependencies or database dumps are included in this publication ZIP. The separate model manifest records preserved paths/hashes. This package supplies evidence to the paper writer;it does not assert clinical validity or universal superiority.
''')
    # Reuse every original publication figure byte-for-byte.
    original=read(OLD/'figure-manifest.json');new_manifest=[]
    for p in OLD.iterdir():
        if p.suffix.lower() in ('.jpg','.png','.svg'):shutil.copy2(p,OUT/'figures'/p.name)
    save(OUT/'evidence/ORIGINAL_FIGURE_MANIFEST.json',original)
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'pdf.fonttype':42,'savefig.facecolor':'white'})
    pdf=PdfPages(OUT/'evidence/ADDITIONAL_FIGURES.pdf')
    def finish(fig,name,caption):
        for ext,dpi in [('png',300),('jpg',450),('svg',None)]:
            kwargs={'dpi':dpi} if dpi else {}
            if ext=='jpg':kwargs['pil_kwargs']={'quality':93}
            fig.savefig(OUT/'figures'/f'{name}.{ext}',bbox_inches='tight',**kwargs)
        pdf.savefig(fig,bbox_inches='tight',dpi=300);plt.close(fig);new_manifest.append(dict(name=name,caption=caption))
    fig,ax=plt.subplots(1,3,figsize=(12,3.6),layout='constrained');eps=[r['epsilon'] for r in dp['results']]
    for a,key,title in zip(ax,['accuracy','minority_f1','roc_auc'],['Accuracy','Minority F1','ROC-AUC']):
        a.plot(eps,[r['metrics'][key]*100 for r in dp['results']],'o-',color='#365e67')
        a.axhline(selected['metrics'][key]*100,color='#85596a',ls='--',label='Non-private (different encoder)')
        a.set(xlabel='Reference accountant epsilon (delta=1e-5)',ylabel=title+' (%)',ylim=(-3,103));a.grid(alpha=.15)
        for e,r in zip(eps,dp['results']):a.annotate(f"sigma={r['noise_multiplier']}",(e,r['metrics'][key]*100),xytext=(0,8),textcoords='offset points',ha='center',fontsize=8)
    ax[0].legend(fontsize=7,loc='center right');fig.suptitle('DP noise-utility results: frozen cutoff; no end-to-end privacy claim')
    finish(fig,'13-dp-privacy-utility','Three predetermined runs. Non-private encoder differs; utility differences do not isolate Gaussian noise. No test-based selection.')
    history=read(RUN/'iraqi-dp-v1-20261206/convergence.json')
    fig,a=plt.subplots(figsize=(7.6,4.3),layout='constrained')
    for sigma in [.8,1.2,2.]:
        h=[v for v in history if v['noise_multiplier']==sigma];a.plot([v['round'] for v in h],[v['epsilon'] for v in h],marker='.',label=f'sigma={sigma}')
    a.set(xlabel='Communication round (2 local Poisson epochs each)',ylabel='Worst-client cumulative reference epsilon',title=f"Reference accountant; combined three-run value={dp['combined_three_runs']['epsilon']:.2f}");a.legend();a.grid(alpha=.2)
    finish(fig,'14-dp-privacy-expenditure','Accountants persist over13rounds. All-three release uses sequential composition of histories and parallel composition across fixed disjoint public clients, conditional on public metadata.')
    fig,a=plt.subplots(figsize=(7.6,4.3),layout='constrained')
    for sigma in [.8,1.2,2.]:
        h=[v for v in history if v['noise_multiplier']==sigma];a.plot([v['round'] for v in h],[v['public_test_log_loss'] for v in h],marker='.',label=f'sigma={sigma}')
    a.set(xlabel='Communication round',ylabel='Public held-out log loss',title='DP convergence on the reused public cohort (reporting only)');a.legend();a.grid(alpha=.2)
    finish(fig,'15-dp-convergence','No private training loss released. Public held-out convergence plotted after fixed configurations;no model/round/threshold selection.')
    def box(a,x,y,w,h,text,fontsize=10):
        a.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0.012',facecolor='#f4f6f5',edgecolor='#526c72',linewidth=1.2));a.text(x+w/2,y+h/2,text,ha='center',va='center',fontsize=fontsize)
    def arrow(a,x,y,xx,yy):a.add_patch(FancyArrowPatch((x,y),(xx,yy),arrowstyle='-|>',mutation_scale=12,color='#526c72',linewidth=1.2))
    fig,a=plt.subplots(figsize=(11.5,6.2));a.set(xlim=(0,1),ylim=(0,1));a.axis('off');a.set_title('FedHealth: implemented system and data boundaries',pad=20)
    box(a,.03,.69,.22,.16,'React web app\nJWT / role-scoped workspace');box(a,.39,.69,.22,.16,'NestJS coordinator\n/api/v1 + round persistence');box(a,.75,.69,.22,.16,'PostgreSQL\nusers / rounds / artifacts')
    arrow(a,.265,.77,.377,.77);arrow(a,.625,.77,.737,.77)
    box(a,.75,.35,.22,.17,'FastAPI ML service\nregistry-bound inference\nKernel SHAP');arrow(a,.61,.70,.84,.52)
    for i,label in enumerate('ABCD'):
        x=.03+i*.247;box(a,x,.04,.20,.15,f'Hospital {label} Python\nlocal CSV + backprop');arrow(a,x+.10,.19,x+.10,.29)
    a.plot([.13,.871],[.29,.29],color='#526c72');arrow(a,.5,.29,.5,.69)
    a.text(.5,.94,'61 ->64 ->32 ->1; 6,081 parameters; 13 rounds\nOnly deltas/counts leave independent training clients',ha='center',fontsize=10)
    a.text(.02,.55,'Browser simulation uploads\nreach server storage.\nBatch prediction uploads\nalso reach the service.',fontsize=9)
    a.text(.05,.42,'DP experiment is OFFLINE.\nNo secure aggregation.\nNo clinical validation.',fontsize=9)
    finish(fig,'16-system-architecture','Actual implemented services. Browser upload simulations and batch inference receive raw inputs;independent training routes do not send raw CSV rows.')
    fig,a=plt.subplots(figsize=(11,5.5));a.axis('off');a.set(xlim=(0,1),ylim=(0,1));a.set_title('Hospital federation workflow: validate once, then repeat steps 2-6',pad=14)
    steps=['1. Validate local CSV\nand session credential','2. Receive identical\nglobal weights + protocol','3. Local forward/backward\n2 epochs, Adam 0.003','4. Send 6,081 deltas\n+ local sample count','5. Coordinator computes\nsample-weighted FedAvg','6. Persist round in DB\nand redistribute global']
    coords=[(.03,.64),(.365,.64),(.70,.64),(.70,.25),(.365,.25),(.03,.25)]
    for (x,y0),t in zip(coords,steps):box(a,x,y0,.26,.20,t)
    for x,y0,xx,yy in [(.305,.74,.35,.74),(.64,.74,.685,.74),(.83,.625,.83,.465),(.685,.35,.64,.35),(.35,.35,.305,.35)]:arrow(a,x,y0,xx,yy)
    a.text(.5,.06,'After round 13: local held-out evaluation -> confusion counts -> inactive registry candidate\nDo not average patient rows or probabilities and call it FedAvg.',ha='center',fontsize=11)
    finish(fig,'17-hospital-workflow','Versioned encoder/architecture and base-model hashes must match;sample counts determine parameter averaging weights. Final candidate is not automatically activated.')
    screenshots=[('06-resumed-federation.png','18-application-federation','Actual isolated local application:completed13-round federation and aggregation inspector'),('xai-assessment-20261206.png','19-application-shap','Actual isolated local application:owned assessment,KernelSHAP attribution and provenance/export'),('09-zip-predictions.png','20-application-zip','Actual isolated local application:ZIP batch inference and class-wise results')]
    for source,name,title in screenshots:
        path=NETWORK/source;shutil.copy2(path,OUT/'screenshots'/source);im=Image.open(path)
        fig,a=plt.subplots(figsize=(11,8.2));a.imshow(im);a.axis('off');a.set_title(title,fontsize=11,pad=15)
        finish(fig,name,title+'. Raster screenshot embedded in SVG;not an invented vector reconstruction. Test data only,not a public release screenshot.')
    pdf.close();writer=PdfWriter();writer.append(OLD/'all-publication-figures.pdf');writer.append(OUT/'evidence/ADDITIONAL_FIGURES.pdf')
    with (OUT/'PUBLICATION_FIGURES.pdf').open('wb') as stream:writer.write(stream)
    assert len(PdfReader(OUT/'PUBLICATION_FIGURES.pdf').pages)==22
    save(OUT/'evidence/ADDITIONAL_FIGURE_MANIFEST.json',new_manifest)
    doc('FIGURE_CAPTIONS.md','# Figure provenance and captions\n\nOriginal14pages:unchanged figure files and manifest in evidence/ORIGINAL_FIGURE_MANIFEST.json.\n\n'+ '\n\n'.join(f"{15+i}. **{r['name']}** - {r['caption']}" for i,r in enumerate(new_manifest)))
    # Finalize separately after local commit metadata is available.
    save(OUT/'RELEASE_MANIFEST.json',verification['release'])
    files=[dict(path=str(p.relative_to(OUT)).replace('\\','/'),bytes=p.stat().st_size,sha256=sha(p)) for p in sorted(OUT.rglob('*')) if p.is_file()]
    save(OUT/'PACKAGE_MANIFEST.json',dict(files=files,excluded=['raw CSV datasets','model checkpoints','clinical SHAP backgrounds','database dumps','credentials','dependencies'],pdf_pages=22))
    archive=ROOT/'output/FedHealth-Final-Publication-Package.zip'
    if archive.exists():raise RuntimeError('Refusing to overwrite the final ZIP')
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(OUT.rglob('*')):
            if p.is_file():z.write(p,OUT.name+'/'+str(p.relative_to(OUT)))
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    print(json.dumps(dict(package=str(OUT),zip=str(archive),zip_megabytes=archive.stat().st_size/1e6,files=len(files)+1,model_references=len(models),pdf_pages=22)))

if __name__=='__main__':main()
