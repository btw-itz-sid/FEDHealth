import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { modelMethodLabel, pct } from '@/lib/format';
import Icon from '@/components/ui/Icon';
import PageHeader from '@/components/ui/PageHeader';


interface Model { modelId: string; modelVersion: string; isActive: boolean; trainingMethod: string; experimentId?: string; metrics?: { accuracy?: number; precision?: number; recall?: number; f1_score?: number; model_profile?: string; roc_auc?: number; num_train_samples?: number; num_test_samples?: number; optimization?: {selected?: {estimator?: string}}; evaluation_protocol?: string } }
interface Prediction { id: string; riskLevel: string; probability: number; createdAt: string; trainingMethod: string }

export default function OverviewPage() {
  const { user } = useAuth();
  const researcher = user?.role === 'admin' || (user?.role === 'researcher' && !!user.hospitalId);

  const [experimentTotal, setExperimentTotal] = useState(0);
  const [datasetCount, setDatasetCount] = useState(0);
  const [activeModel, setActiveModel] = useState<Model | null>(null);
  const [predictions, setPredictions] = useState<Prediction[]>([]);
  const [predictionTotal, setPredictionTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let current = true; setLoading(true); setError('');
    const load = async () => {
      try {
        if (researcher) {
          const [exps, datasets, models] = await Promise.all([api.getExperiments(1, 100), api.getDatasets(1, 100), api.getModels(1, 100)]);
          if (!current) return;
          setExperimentTotal(exps.total ?? 0);
          setDatasetCount((datasets.items ?? []).filter((d: { status: string }) => d.status === 'valid').length);
          setActiveModel((models.items ?? []).find((m: Model) => m.isActive) ?? null);
        } else {
          const result = await api.getPredictions(1, 5); if (!current) return;
          setPredictions(result.items ?? []); setPredictionTotal(result.total ?? 0);
        }
      } catch (error) { if (current) setError(error instanceof Error ? error.message : 'Workspace data could not be loaded.'); }
      finally { if (current) setLoading(false); }
    }; load(); return () => { current = false; };
  }, [researcher, retry]);

  const latest = predictions[0];
  const display = (value: string | number) => loading || error ? '—' : value;
  return <div>
    <PageHeader eyebrow={researcher ? 'Research workspace' : 'Your personal workspace'} title={researcher ? 'Your research workspace' : `Welcome, ${user?.firstName ?? ''}.`} description={researcher ? 'Connect four hospital clients, inspect their shared model, and review it before use.' : 'Make a research assessment, understand the result, and keep your history in one place.'} actions={<Link className="btn-primary" to={researcher ? '/federation' : '/assess'}><Icon name="plus" size={17} />{researcher ? 'Hospital federation' : 'New assessment'}</Link>} />
    {user?.role === 'researcher' && !user.hospitalId && <section className="card mb-6"><h2 className="text-lg font-medium">Hospital assignment needed</h2><p className="text-sm mt-2">Ask an administrator to assign your account to a hospital before accessing research tools. Your personal assessments remain available.</p></section>}
    {error && <div className="form-feedback flex items-center justify-between gap-3" role="alert">{error}<button onClick={() => setRetry((n) => n + 1)} className="btn-secondary">Try again</button></div>}
    {researcher ? <>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-7">{[
        {number:'01',title:'Connect four hospitals',text:'Each client trains its own local CSV. Follow the updates reaching the shared global model.',to:'/federation',icon:'flask' as const},
        {number:'02',title:'Review a candidate',text:'Inspect the training evidence and held-out results. An administrator approves the serving model.',to:'/models',icon:'chart' as const},
        {number:'03',title:'Try an assessment',text:'Use a sample or enter measurements. Save the result with its model version.',to:'/assess',icon:'pulse' as const},
      ].map(step=><Link className="card workflow-simple" to={step.to} key={step.number}><span className="text-xs text-[var(--color-text-muted)]">{step.number}</span><Icon name={step.icon} size={23}/><h2 className="text-lg font-medium">{step.title}</h2><p className="text-sm text-[var(--color-text-secondary)] leading-relaxed">{step.text}</p></Link>)}</div>
      <div className="patient-overview"><section className="card"><div className="section-heading"><div><h2>Approved model in this registry</h2><p>Administrators control the model serving new assessments.</p></div><Icon name="layers" size={21}/></div>{loading?<p role="status" className="text-sm">Loading the current model-</p>:activeModel?<><span className="badge badge-neutral">{modelMethodLabel(activeModel.trainingMethod)}{activeModel.metrics?.optimization?.selected?.estimator?' - '+activeModel.metrics.optimization.selected.estimator.replace(/Classifier$/,'').replace(/([a-z])([A-Z])/g,'$1 $2'):''}</span><div className="grid grid-cols-2 sm:grid-cols-3 gap-x-6 gap-y-5 my-7">{[
          ['Test accuracy', pct(activeModel.metrics?.accuracy, 2)],
          ['Precision', pct(activeModel.metrics?.precision, 2)],
          ['Recall', pct(activeModel.metrics?.recall, 2)],
          ['Positive F1', pct(activeModel.metrics?.f1_score, 2)],
          ['ROC-AUC', pct(activeModel.metrics?.roc_auc, 2)],
          ['Test records', activeModel.metrics?.num_test_samples ?? '—'],
        ].map(([label,value])=><div key={label}><p className="text-xs text-[var(--color-text-muted)]">{label}</p><p className="text-3xl mt-2">{value}</p></div>)}</div>
        {activeModel.metrics?.model_profile === 'iraqi-research-mlp-fedavg-v2' && <p className="text-xs text-[var(--color-text-secondary)] mb-4 leading-relaxed">Iraqi clinical neural model · Four-client HTTP FedAvg · Frozen grouped holdout. These scores belong to this saved checkpoint, not the five-fold research procedure.</p>}
        <p className="text-xs font-mono text-[var(--color-text-muted)] break-all mb-5">Version {activeModel.modelVersion}</p><div className="flex flex-wrap gap-3"><Link to="/assess" className="btn-primary">Try this model</Link><Link to="/experiments?new=1&goal=prediction" className="btn-secondary">Train an improved predictor</Link></div></>:<p className="text-sm">No approved model is visible in this hospital registry. An administrator reviews and activates the workspace model used for assessments.</p>}</section><section className="card"><Icon name="play" size={24}/><h2 className="text-xl font-medium mt-5">Choose the right training path.</h2><p className="text-sm text-[var(--color-text-secondary)] my-4 leading-relaxed">For hospital federation, each client keeps its CSV locally. Use Training simulations for centrally uploaded demo datasets and prediction baselines. Choose the CSV schema for your federation profile. Training simulations use the PIMA measurements and Outcome label.</p><Link to="/experiments" className="btn-secondary">Open training simulations</Link><p className="text-xs text-[var(--color-text-muted)] mt-5 leading-relaxed">The prediction baseline uses centralized training and is labeled separately from the federated experiment.</p></section></div>
      <p className="text-sm text-[var(--color-text-muted)] mt-6">{loading?'Loading research history-':`${experimentTotal} saved training runs - ${datasetCount} validated dataset${datasetCount===1?'':'s'}`}. These counts refer to CSV simulations. Independent client sessions are under Hospital federation.</p>
    </> : <><div className="metric-strip" style={{ gridTemplateColumns: 'repeat(2, 1fr)' }}><div className="metric-item"><p className="metric-label">Your assessments</p><p className="metric-value">{display(predictionTotal)}</p><p className="metric-note">Saved privately to your account</p></div><div className="metric-item"><p className="metric-label">Latest research estimate</p><p className="metric-value">{display(latest ? pct(latest.probability) : 'None yet')}</p><p className="metric-note">{latest ? `${latest.riskLevel} risk · ${new Date(latest.createdAt).toLocaleDateString()}` : 'Complete an assessment to see a result'}</p></div></div><div className="patient-overview"><section className="card"><Icon name="pulse" size={27} /><h2 className="text-xl font-medium mt-5">Understand your measurements.</h2><p className="text-sm text-[var(--color-text-secondary)] my-4 leading-relaxed">Enter the measurements required by your selected model for a research estimate. You’ll see which model produced it, and every result stays in your history.</p><Link to="/assess" className="btn-primary">Start an assessment</Link></section><section className="card"><div className="section-heading"><h2>Recent assessments</h2><Link to="/history" className="section-link">View history</Link></div>{predictions.length ? predictions.map((p) => <div className="small-definition" key={p.id}><span>{new Date(p.createdAt).toLocaleDateString()}</span><span>{p.riskLevel} · {pct(p.probability)}</span></div>) : <p className="text-sm text-[var(--color-text-muted)]">Your assessment history will appear here.</p>}</section></div></>}
    <div className="research-note"><Icon name="info" size={15} /><p>Use public or synthetic data. Hospital federation uses independent clients; training simulations process uploaded CSVs centrally. Predictions are research estimates with no established clinical validity.</p></div>
  </div>;
}
