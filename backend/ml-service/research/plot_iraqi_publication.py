"""Publication figures from frozen measured results. No fitting or model selection."""
import os,sys,json,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'tmp/matplotlib-iraqi-publication'))
sys.path[:0]=[str(ROOT/'backend/ml-service'),str(Path(__file__).resolve().parent)]
import numpy as np,pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from sklearn.metrics import roc_curve,precision_recall_curve
from matplotlib.backends.backend_pdf import PdfPages

RUN=Path(__file__).parent/'runs/iraqi-matched-v1-20261206';SHAP=Path(__file__).parent/'runs/iraqi-shap-v1-20261206'
OUT=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT/'output/iraqi-publication-20261206'
LABELS={'centralized':'Centralized MLP','local_only':'Local-only MLPs','iid_fedavg':'IID FedAvg','non_iid_fedavg':'Non-IID FedAvg','selected_http':'HTTP selected (IID)'}
COLORS={'centralized':'#484c52','local_only':'#a18559','iid_fedavg':'#7190a0','non_iid_fedavg':'#905d75','selected_http':'#1d625e'}
METHODS=list(LABELS);CURVES=['centralized','local_only','non_iid_fedavg','selected_http']
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.titlesize':10,'axes.labelsize':9,'axes.spines.top':False,
    'axes.spines.right':False,'savefig.facecolor':'white','pdf.fonttype':42,'ps.fonttype':42})

def main():
    if OUT.exists():raise SystemExit('Refusing to overwrite publication output')
    OUT.mkdir(parents=True)
    results=json.loads((RUN/'results.json').read_text());primary={r['method']:r for r in results['results'] if r['seed']==20261205}
    preds=pd.read_csv(RUN/'predictions.csv');y=preds.known_label.to_numpy();history=pd.read_csv(RUN/'convergence.csv')
    shap_result=json.loads((SHAP/'results.json').read_text());shap_data=np.load(SHAP/'shap-values.npz');manifest=[]
    pdf=PdfPages(OUT/'all-publication-figures.pdf')
    def finish(fig,name,caption):
        fig.savefig(OUT/f'{name}.jpg',dpi=600,bbox_inches='tight',pil_kwargs={'quality':96})
        fig.savefig(OUT/f'{name}.png',dpi=300,bbox_inches='tight');fig.savefig(OUT/f'{name}.svg',bbox_inches='tight')
        pdf.savefig(fig,bbox_inches='tight');manifest.append({'figure':name,'caption':caption,'formats':['600-DPI JPG','300-DPI PNG','SVG','combined PDF']});plt.close(fig)
    fig,axes=plt.subplots(2,3,figsize=(11,7),layout='constrained')
    for ax,(metric,title) in zip(axes.flat,[('accuracy','Accuracy'),('recall','Positive recall'),('positive_f1','Positive F1'),('minority_f1','Minority F1'),('balanced_accuracy','Balanced accuracy'),('roc_auc','ROC-AUC')]):
        for i,m in enumerate(METHODS):
            value=primary[m]['metrics'][metric];ci=results['grouped_bootstrap_95ci'][m][metric]
            ax.errorbar(value*100,i,xerr=[[max(0,value-ci['lower'])*100],[max(0,ci['upper']-value)*100]],fmt='o',color=COLORS[m],capsize=3)
        ax.set_yticks(range(5),[LABELS[m] for m in METHODS]);ax.invert_yaxis();ax.set_title(title);ax.set_xlabel('% (95% group-bootstrap CI)');ax.grid(axis='x',alpha=.15)
    fig.suptitle('Fixed architecture, encoder and grouped test split · primary seed',fontsize=12)
    finish(fig,'01-model-comparison','Frozen 199-record outer fold-0 comparison. Error bars resample whole test groups (1,000 paired draws); conditional on the primary fits. HTTP selected and IID FedAvg reuse the same checkpoint.')
    fig,axes=plt.subplots(2,3,figsize=(10,6),layout='constrained')
    for ax,m in zip(axes.flat,METHODS):
        cm=np.array(primary[m]['metrics']['confusion_matrix']);ax.imshow(cm,cmap='Greys',vmin=0,vmax=168)
        for (i,j),n in np.ndenumerate(cm):ax.text(j,i,str(n),ha='center',va='center',color='white' if n>90 else 'black',fontsize=13)
        ax.set_xticks([0,1],['N/P','Y']);ax.set_yticks([0,1],['N/P','Y']);ax.set_xlabel('Predicted');ax.set_ylabel('Known');ax.set_title(LABELS[m])
    axes.flat[-1].axis('off');finish(fig,'02-confusion-matrices','Confusion matrices use labels [N/P,Y], with N/P meaning not currently classified diabetic. Source records:31 N/P and168 Y; no rows removed.')
    for curve,filename,title,xlabel,ylabel in [('roc','03-roc-curves','ROC curves','False-positive rate','True-positive rate'),('pr','04-precision-recall-curves','Precision–recall curves','Recall','Precision')]:
        fig,ax=plt.subplots(figsize=(7,5),layout='constrained')
        for m in CURVES:
            p=preds[f'{m}__20261205'].to_numpy()
            if curve=='roc':x,z,_=roc_curve(y,p);value=primary[m]['metrics']['roc_auc'];suffix=f'AUC={value:.4f}'
            else:z,x,_=precision_recall_curve(y,p);value=primary[m]['metrics']['average_precision'];suffix=f'AP={value:.4f}'
            ax.plot(x,z,color=COLORS[m],label=f'{LABELS[m]} · {suffix}',lw=1.7)
        if curve=='roc':ax.plot([0,1],[0,1],'--',color='.6',lw=1)
        else:ax.axhline(y.mean(),ls='--',color='.6',lw=1,label=f'Positive prevalence={y.mean():.3f}')
        ax.set(xlabel=xlabel,ylabel=ylabel,title=title,xlim=(0,1),ylim=(0,1.02));ax.legend(fontsize=8,loc='lower right' if curve=='roc' else 'lower left');ax.grid(alpha=.15)
        finish(fig,filename,'Primary-seed frozen held-out curves. IID and selected HTTP are one reused curve. PR-AUC is reported as both average precision (AP) and trapezoidal area in the machine-readable table; high positive prevalence must be considered.')
    fig,ax=plt.subplots(figsize=(7,4.5),layout='constrained')
    for m in CURVES:
        h=history[(history.method==m)&(history.seed==20261205)];ax.plot(h['round'],h.train_weighted_bce,'o-',ms=3,color=COLORS[m],label=LABELS[m])
    ax.set(xlabel='Fixed training stage / communication round',ylabel='Training-only weighted BCE',title='Convergence · no test-based stopping');ax.legend();ax.grid(alpha=.15)
    finish(fig,'05-training-convergence','Exactly13 stages/rounds with two local epochs each. Global curves score only development records; local-only loss pools routed hospital training predictions. No test curves were used for selection.')
    fig,axes=plt.subplots(1,2,figsize=(10,4.5),layout='constrained')
    for ax,key,title in zip(axes,['balanced_accuracy','minority_f1'],['Hospital balanced accuracy','Hospital minority F1']):
        for i,m in enumerate(CURVES):
            values=[r['metrics'][key] for r in results['hospital_results'] if r['method']==m and r['seed']==20261205]
            ax.plot(np.arange(4)+(i-1.5)*.06,np.array(values)*100,'o-',ms=4,color=COLORS[m],label=LABELS[m])
        ax.set(xticks=range(4),xticklabels=list('ABCD'),xlabel='Fixed held-out hospital group',ylabel='%',ylim=(0,105),title=title);ax.grid(axis='y',alpha=.15)
    axes[1].legend(fontsize=8);finish(fig,'06-hospital-wise-results','Same fixed held-out hospital assignment for every method; each hospital has approximately50 records and few negatives. Local-only uses its own hospital model; global methods use one shared model.')
    fig,axes=plt.subplots(1,2,figsize=(9,4.5),layout='constrained')
    for ax,label in zip(axes,['IID','non-IID']):
        d=results['train_distributions'][label];neg=np.array([v['negative'] for v in d]);pos=np.array([v['positive'] for v in d])
        ax.bar(range(4),neg,color='#8796a0',label='N/P');ax.bar(range(4),pos,bottom=neg,color='#294d59',label='Y')
        ax.set(xticks=range(4),xticklabels=list('ABCD'),xlabel='Training hospital',ylabel='Records',title=label+' training partitions');ax.legend()
    finish(fig,'07-iid-versus-non-iid','Whole patient/profile groups are retained within a hospital. Non-IID uses a predeclared label-skew Dirichlet(alpha0.3) assignment with minimum20 records/hospital; no performance-based partition selection.')
    fig,ax=plt.subplots(figsize=(7,4.5),layout='constrained');imp=shap_result['global_importance'][::-1]
    ax.barh([v['feature'] for v in imp],[100*v['mean_absolute_shap'] for v in imp],color='#31545f')
    ax.set(xlabel='Mean |SHAP| (percentage points)',title='Actual HTTP model · global clinical feature importance');ax.grid(axis='x',alpha=.15)
    finish(fig,'08-shap-global-importance','Kernel SHAP on all199 held-out records;16 background rows sampled only from development groups. Derived hinge features are re-encoded jointly with their original clinical field. Ranking is not causal.')
    import shap
    explanation=shap.Explanation(values=shap_data['values'],base_values=np.repeat(float(shap_data['base']),len(y)),data=shap_data['raw_values'],feature_names=list(PROTOCOL_FEATURES()))
    shap.plots.beeswarm(explanation,max_display=11,show=False,plot_size=(7,5));fig=plt.gcf();fig.axes[0].set_xlabel('SHAP value (positive-class probability)')
    finish(fig,'09-shap-summary','Raw clinical grouped-coalition SHAP summary; F=0 and M=1.512 sampled coalitions, identity link, no L1 selection. Color is feature value; probability attributions are not medical effect estimates.')
    for category,example in shap_result['examples'].items():
        if not example['available']:continue
        row=shap.Explanation(values=np.array([example['shap_values'][k] for k in PROTOCOL_FEATURES()]),base_values=example['base_value'],
            data=np.array([example['features'][k] for k in PROTOCOL_FEATURES()],object),feature_names=list(PROTOCOL_FEATURES()))
        shap.plots.waterfall(row,max_display=11,show=False);fig=plt.gcf();fig.set_size_inches(8,5.5)
        fig.axes[0].set_title(f'{category.replace("_"," ").title()} · known={example["known_label"]}, predicted={example["prediction"]}, p={example["probability"]:.4f}',pad=28)
        finish(fig,'10-shap-'+category,'First original held-out row in this outcome category, chosen after the fixed model evaluation for error interpretation only. Base plus contributions reproduces the actual saved model probability; not a causal explanation.')
    fig,ax=plt.subplots(figsize=(7,4.5),layout='constrained')
    values=[primary[m]['communication']['training_parameter_bytes']/2**20 for m in METHODS]
    ax.bar(range(5),values,color=[COLORS[m] for m in METHODS]);ax.set_xticks(range(5),[LABELS[m].replace(' ','\n') for m in METHODS]);ax.set_ylabel('Logical model payload (MiB)');ax.set_title('Training communication · 13 rounds × four clients')
    for i,v in enumerate(values):ax.text(i,v+.08,f'{v:.3f}',ha='center',fontsize=8)
    ax.set_ylim(0,max(values)*1.18);finish(fig,'11-communication-cost','Float64 tensor payload only:13×4×2×6081×8 bytes. Sample-count/evaluation payloads are tabulated separately. Actual JSON/HTTP/TLS traffic was not captured. Centralized raw-record ingestion is excluded, so zero is not zero total system communication.')
    fig,axes=plt.subplots(1,2,figsize=(9,4.5),layout='constrained')
    for ax,key,title in zip(axes,['accuracy','minority_f1'],['Accuracy across three fixed seeds','Minority F1 across three fixed seeds']):
        for m in METHODS[:-1]:
            vals=[r['metrics'][key]*100 for r in results['results'] if r['method']==m]
            ax.plot(range(3),vals,'o-',color=COLORS[m],label=LABELS[m])
        ax.set(xticks=range(3),xticklabels=['20261205','20261206','20261207'],ylabel='%',xlabel='Predeclared seed',title=title);ax.tick_params(axis='x',rotation=25);ax.grid(alpha=.15)
    axes[1].legend(fontsize=8);finish(fig,'12-seed-sensitivity','Seed checks are fixed repeated fits, not a search for the best test score. Primary result remains seed20261205; these three seeds are not3 independent held-out cohorts.')
    pdf.close()
    for figure in manifest:
        figure['sha256']={ext:hashlib.sha256((OUT/(figure['figure']+'.'+ext)).read_bytes()).hexdigest() for ext in ('jpg','png','svg')}
    (OUT/'figure-manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')
    primary_table=pd.DataFrame([{'method':LABELS[m],**{k:primary[m]['metrics'][k] for k in ('accuracy','precision','recall','positive_f1','minority_f1','macro_f1','balanced_accuracy','specificity','roc_auc','average_precision','pr_auc_trapezoid')}} for m in METHODS])
    primary_table.to_csv(OUT/'primary-results.csv',index=False)
    (OUT/'publication-results.json').write_text(json.dumps({'matched_results':results,'shap_results':shap_result},indent=2),encoding='utf8')
    notes='''FedHealth Iraqi neural matched study — 6 December 2026
Architecture is frozen:61→64→32→1,6081 parameters;13 rounds,2 local epochs,Adam0.003,batch32,negative weight1.5,L2=0.0001,threshold0.5.
Source and patient/profile groups are unchanged. All matched methods use the same801 development records,199 frozen group-disjoint test records,and development-fitted encoder.
The existing HTTP checkpoint is approximately IID FedAvg;the IID primary row reuses that checkpoint,not a second independent algorithm.
Centralized and local-only models use the same update routine and26 total epochs;Adam moments reset every2 epochs and parameter deltas are clipped at5.This is a matched optimization-budget comparison,not a search for the best centralized MLP.
Local-only results route each held-out hospital record to its own local model. Non-IID preserves whole training groups and simulates label skew;these are not real hospitals.
Primary results are fixed seed20261205. Seeds20261206/7 are sensitivity fits,not candidates selected by test scores. Whole-group bootstrap95% CIs are conditional on this previously used test fold;they do not establish external generalization.
PR-AUC:average precision(AP) and trapezoidal PR area are both supplied.Positive prevalence is168/199;PR curves must be read with that baseline.
Historical five-fold grouped procedure:94.40% accuracy,96.65% positive F1,5 models/cutoffs. Exported fold-0 simulation checkpoint:93.97%/96.41%,not a full-dataset final refit. Actual HTTP network:94.47%/96.70%. Do not combine those evaluation scopes.
HbA1c-inclusive/excluded and DP-configured historical results are untouched.DP-configured does not mean a verified privacy guarantee.
SHAP explains the actual saved HTTP artifact's probability,not an auxiliary model.16 public training-only reference groups;512 Kernel SHAP coalitions without L1 selection.All50 derived hinge coordinates are recomputed with their clinical source. Global explanation cohort is all199 test records;TP/FN/FP examples are the first source row in each category.
Attributions are sensitive to correlated predictors/background choices and are not causal medical findings. HbA1c can participate in diagnostic labeling;N/P means not currently classified diabetic,not asserted healthy.
Communication figures are logical tensor payloads,not captured wire traffic. Historical HTTP wall-clock training duration was not instrumented and is null. New research timing is measured sequential local compute,not cross-hospital network latency.
The primary non-IID result is higher in accuracy than the selected IID result and rankings change across seeds. These results do not support an unconditional superiority claim.
'''
    (OUT/'METHODS-AND-LIMITATIONS.txt').write_text(notes,encoding='utf8')
    print(json.dumps({'output':str(OUT),'figures':len(manifest),'formats':['JPG600dpi','PNG300dpi','SVG','PDF']}),flush=True)
def PROTOCOL_FEATURES():return ['Gender','AGE','Urea','Cr','HbA1c','Chol','TG','HDL','LDL','VLDL','BMI']
if __name__=='__main__':main()
