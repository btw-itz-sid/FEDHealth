import {useState} from 'react';
import api,{type AssessmentExplanation} from '@/lib/api';
import {downloadFile} from '@/lib/format';

export default function ExplainabilityPanel({assessmentId}:{assessmentId:string}) {
  const [result,setResult]=useState<AssessmentExplanation|null>(null);
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const explain=async()=>{setBusy(true);setError('');try{setResult(await api.explainAssessment(assessmentId));}catch(e){setError((e as Error).message);}finally{setBusy(false);}};
  const contributions=result?[...result.contributions].sort((a,b)=>Math.abs(b.shap_value)-Math.abs(a.shap_value)):[];
  return <section className="card mt-6" aria-label="Neural model explainability">
    <div className="section-heading"><div><h2>Explain this saved estimate</h2><p>SHAP attributes this model’s output to the 11 original clinical fields. Derived hinge features move with their source measurement.</p></div><button className="btn-secondary" disabled={busy} onClick={explain}>{busy?'Calculating SHAP…':result?'Recalculate explanation':'Explain prediction'}</button></div>
    {error&&<p role="alert" className="text-sm mt-3">{error}</p>}
    {busy&&<p role="status" className="text-sm">Explaining the saved model and inputs using a training-only public reference…</p>}
    {result&&<div aria-live="polite">
      <p className="text-sm">Reference probability {(100*result.base_value).toFixed(2)}% + feature contributions = model output {(100*result.model_probability).toFixed(2)}%.</p>
      <p className="text-xs mt-2 text-[var(--color-text-muted)]">Positive contributions increase this model’s positive-class output relative to the reference; negative contributions decrease it. Values are percentage points, not changes in medical risk.</p>
      <div className="overflow-x-auto mt-5"><table className="w-full text-sm text-left"><thead><tr>{['Clinical field','Entered value','SHAP contribution (pp)'].map(v=><th className="p-2 border-b" key={v}>{v}</th>)}</tr></thead><tbody>{contributions.map(item=><tr className="border-b" key={item.feature}><td className="p-2">{item.feature}</td><td className="p-2">{item.value}</td><td className="p-2 font-mono">{item.shap_value>=0?'+':''}{(100*item.shap_value).toFixed(3)}</td></tr>)}</tbody></table></div>
      {result.global_importance&&<details className="mt-5 text-sm"><summary>Global importance on the frozen held-out cohort</summary><p className="text-xs mt-3">Mean absolute SHAP value across 199 public evaluation records. This ranking belongs to the same saved model; it is not causal evidence.</p><ol className="list-decimal pl-5 mt-3 space-y-1">{result.global_importance.map(v=><li key={v.feature}>{v.feature}: {(100*v.mean_absolute_shap).toFixed(3)} pp</li>)}</ol></details>}
      <details className="mt-5 text-xs"><summary>Explanation provenance and numerical check</summary><p className="mt-3">{result.method}. Reference rows: {result.background_size}. {result.background_scope}.</p><p>Model version: {result.model_version}</p><p className="font-mono break-all">Artifact SHA-256: {result.model_sha256}</p><p>Saved probability: {result.probability.toFixed(6)}. Full model probability: {result.model_probability.toFixed(12)}. Saved assessments round to six decimals; SHAP reconstructs the full-precision output.</p><p>Reconstruction error: {result.additivity_error.toExponential(2)}</p></details>
      <button className="btn-secondary mt-5" onClick={()=>downloadFile(`fedhealth-explanation-${assessmentId}.json`,JSON.stringify(result,null,2),'application/json')}>Download explanation</button>
      <p className="text-xs mt-4 text-[var(--color-text-muted)]">{result.notice}</p>
    </div>}
  </section>;
}
