import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import api, { type AssessmentModel } from '@/lib/api';
import { PIMA_FEATURE_FIELDS, SAMPLE_PATIENTS } from '@/lib/pima';
import { modelLabel, num, pct } from '@/lib/format';
import PageHeader from '@/components/ui/PageHeader';
import Icon from '@/components/ui/Icon';
import { CLINICAL_FEATURE_FIELDS, CLINICAL_SAMPLES, type ClinicalField } from '@/lib/clinical';
import ReportDownloads from '@/components/ReportDownloads';
import { IRAQI_FEATURE_FIELDS, IRAQI_SAMPLES } from '@/lib/iraqi';
import EstimateComparisonChart from '@/components/EstimateComparisonChart';
import ExplainabilityPanel from './ExplainabilityPanel';
import { makeResearchReport, type ReportEstimate } from '@/lib/assessment-report';

type Values = Record<string, string>;
type Assessment = ReportEstimate;
interface ComparisonRow { model: AssessmentModel; result?: Assessment; error?: string }
const profileLabel = (profile: string) => profile === 'clinical-demographic-v1' ? 'Clinical & demographic form' : profile==='iraqi-clinical-v1'?'Iraqi diabetes form':'PIMA form';
const outcomeLabel = (prediction: number) => prediction === 1 ? 'Positive research label' : 'Negative research label';
function validate(values: Values, fields: ClinicalField[]): Record<string,string> {
  const errors: Record<string,string> = {};
  for (const field of fields) {
    const raw=values[field.name]; const value=Number(raw);
    if (!raw?.trim()) errors[field.name]='Enter a value.';
    else if (field.options && !field.options.includes(raw)) errors[field.name]='Choose one of the available options.';
    else if (field.numeric !== false && (!Number.isFinite(value)||value<field.min||value>field.max)) errors[field.name]=`Use a number between ${field.min} and ${field.max}.`;
  }
  return errors;
}
export default function AssessPage() {
  const [values,setValues]=useState<Values>({});
  const [errors,setErrors]=useState<Record<string,string>>({});
  const [result,setResult]=useState<Assessment|null>(null);
  const [comparison,setComparison]=useState<ComparisonRow[]|null>(null);
  const [comparisonId,setComparisonId]=useState<string|null>(null);
  const [comparisonInputs,setComparisonInputs]=useState<Record<string,string|number>>({});
  const [comparisonSelection,setComparisonSelection]=useState<string[]|null>(null);
  const [submitting,setSubmitting]=useState(false);
  const [error,setError]=useState('');
  const [models,setModels]=useState<AssessmentModel[]>([]);
  const [selectedId,setSelectedId]=useState('');
  const [modelError,setModelError]=useState('');
  const loadModel=()=>{setModelError('');void api.getAssessmentModel().then(info=>{setModels(info.models?.length?info.models:[info]);setSelectedId(current=>current||info.modelId);}).catch(e=>setModelError(e.message));};
  useEffect(loadModel,[]);
  const model=models.find(item=>item.modelId===selectedId)??models[0]??null;
  const clinical=model?.inputProfile==='clinical-demographic-v1';
  const iraqi=model?.inputProfile==='iraqi-clinical-v1';
  const sameProfile=models.filter(item=>item.inputProfile===model?.inputProfile);
  const comparisonIds=(comparisonSelection??sameProfile.slice(0,4).map(item=>item.modelId)).filter(id=>sameProfile.some(item=>item.modelId===id));
  const fields:ClinicalField[]=clinical?CLINICAL_FEATURE_FIELDS:iraqi?IRAQI_FEATURE_FIELDS:PIMA_FEATURE_FIELDS;
  const completed=fields.filter(field=>values[field.name]?.trim()&&!validate({[field.name]:values[field.name]},[field])[field.name]).length;
  const clearResults=()=>{setResult(null);setComparison(null);setComparisonId(null);setError('');};
  const chooseModel=(modelId:string)=>{
    const next=models.find(item=>item.modelId===modelId);
    // A different input form means the entered measurements no longer apply.
    if(next&&next.inputProfile!==model?.inputProfile){setValues({});setErrors({});setComparisonSelection(null);}
    setSelectedId(modelId);clearResults();
  };
  const fillSample=(sample:Record<string,number|string>)=>{setValues(Object.fromEntries(Object.entries(sample).map(([key,value])=>[key,String(value)])));setErrors({});clearResults();};
  const checked=()=>{
    const found=validate(values,fields);setErrors(found);setError('');
    if(Object.keys(found).length){document.getElementById(Object.keys(found)[0])?.focus();return null;}
    return Object.fromEntries(fields.map(field=>[field.name,field.numeric===false?values[field.name]:Number(values[field.name])]));
  };
  const submit=async(event:React.FormEvent)=>{
    event.preventDefault();if(!model)return;const features=checked();if(!features)return;
    setSubmitting(true);clearResults();
    try{setResult(await api.createPrediction({...features,modelId:model.modelId},model.inputProfile));}
    catch(error){setError(error instanceof Error?error.message:'The assessment could not be completed.');}
    finally{setSubmitting(false);}
  };
  const compareAll=async()=>{
    if(!model)return;const features=checked();if(!features)return;
    setSubmitting(true);clearResults();
    try { const answer=await api.comparePredictions(features,comparisonIds,model.inputProfile);setComparison(answer.results);setComparisonId(answer.comparisonId);setComparisonInputs(answer.inputFeatures); }
    catch(error){setError(error instanceof Error?error.message:'The comparison could not be completed.');}
    finally { setSubmitting(false); }
  };
  const renderField=(name:string)=>{
    const field=fields.find((item)=>item.name===name)!;
    const change=(value:string)=>{setValues(current=>({...current,[name]:value}));setResult(null);setComparison(null);setErrors(current=>{const next={...current};delete next[name];return next;});};
    const props={id:name,value:values[name]??'',className:`input ${errors[name]?'input-error':''}`,'aria-invalid':!!errors[name],'aria-describedby':`${name}-hint`,disabled:submitting||!model};
    return <div key={name}><label htmlFor={name} className="label">{field.label}{field.unit&&<span className="text-[var(--color-text-muted)] font-normal"> · {field.unit}</span>}</label>{field.options?<select {...props} onChange={event=>change(event.target.value)}><option value="">Choose an option</option>{field.options.map(option=><option key={option} value={option}>{field.numeric===false?option:option==='0'?'No':'Yes'}</option>)}</select>:<input {...props} type="number" inputMode="decimal" min={field.min} max={field.max} step="any" onChange={event=>change(event.target.value)} placeholder={`${field.min} – ${field.max}`}/>}<p id={`${name}-hint`} className={`text-xs mt-2 leading-relaxed ${errors[name]?'text-[var(--color-error)]':'text-[var(--color-text-muted)]'}`}>{errors[name]??`${field.description}${field.zeroMeansUnknown?' · Use 0 when unknown.':''}`}</p></div>;
  };
  const successful=comparison?.filter(row=>row.result)??[];
  const agree=successful.length>=2?successful.every(row=>row.result!.prediction===successful[0].result!.prediction):null;
  return <div>
    <PageHeader eyebrow="Assessments / New estimate" title="Research assessment" description="Choose a released model, enter its required measurements and get one traceable estimate. The model and its version are recorded with every result." actions={<div className="flex flex-wrap gap-2"><Link to="/batch-test" className="btn-secondary"><Icon name="file" size={16}/>Upload CSV</Link><Link to="/history" className="btn-secondary"><Icon name="clock" size={16}/>View history</Link></div>}/>
    {modelError&&<div className="card mb-5" role="alert">{modelError}<button type="button" className="btn-secondary ml-3" onClick={loadModel}>Retry</button></div>}
    <section className="card mb-6" aria-label="Choose a model">
      <div className="section-heading"><div><h2>Choose a model</h2><p>{models.length?`${models.length} reviewed models available. The measurements follow the input profile of your chosen model.`:'Loading the reviewed model choices…'}</p></div><Icon name="layers" size={20}/></div>
      <label className="label" htmlFor="assessment-model">Model for this assessment</label>
      <select id="assessment-model" className="input" value={model?.modelId??''} disabled={submitting||!model} onChange={event=>chooseModel(event.target.value)}>
        {!model&&<option value="">Loading released models…</option>}
        {['clinical-demographic-v1','iraqi-clinical-v1','pima-v1'].map(profile=>models.some(item=>item.inputProfile===profile)&&<optgroup label={profileLabel(profile)} key={profile}>{models.filter(item=>item.inputProfile===profile).map(item=><option key={item.modelId} value={item.modelId}>{modelLabel(item)}{item.isDefault?' (default)':''} · {item.modelVersion}</option>)}</optgroup>)}
      </select>
      {model&&<><div className="grid grid-cols-2 sm:grid-cols-4 gap-5 mt-5">{([['Test accuracy',pct(model.metrics.accuracy,2)],['Recall',pct(model.metrics.recall,2)],['F1 score',pct(model.metrics.f1_score,2)],['ROC-AUC',num(model.metrics.roc_auc,4)]] as const).map(([label,value])=><div key={label}><p className="text-xs text-[var(--color-text-muted)]">{label}</p><p className="text-xl font-medium mt-1 tabular-nums">{value}</p></div>)}</div>
      <p className="text-xs text-[var(--color-text-muted)] mt-4 leading-relaxed">Scores from this model’s held-out test records{model.metrics.testSamples?` (${model.metrics.testSamples.toLocaleString()} records)`:''}. They describe that dataset, not clinical performance. <span className="font-mono break-all">Version {model.modelVersion}</span></p></>}
    </section>
    <div className="grid grid-cols-1 xl:grid-cols-3 gap-6 items-start"><form onSubmit={submit} noValidate className="card xl:col-span-2"><div className="section-heading"><div><h2>{clinical?'Clinical & demographic measurements':iraqi?'Iraqi dataset measurements':'Enter the measurements'}</h2><p>{model?`Using ${modelLabel(model)}`:'Loading the released models and their input form…'}</p></div><span className="badge badge-neutral">{completed} / {fields.length} complete</span></div><div className="flex flex-wrap gap-2 pb-6 mb-6 border-b border-[var(--color-border)]">{Object.entries(clinical?CLINICAL_SAMPLES:iraqi?IRAQI_SAMPLES:SAMPLE_PATIENTS).map(([label,sample])=><button type="button" className="btn-secondary text-xs" onClick={()=>fillSample(sample)} disabled={submitting||!model} key={label}><Icon name="file" size={14}/>{label}</button>)}</div>
      <p className="eyebrow">{clinical?'Profile & history':iraqi?'Profile':'Profile & family history'}</p><div className="grid grid-cols-1 sm:grid-cols-2 gap-5 mb-8">{(clinical?['age','gender','hypertension','heart_disease','smoking_history']:iraqi?['Gender','AGE','BMI']:['Age','Pregnancies','DiabetesPedigreeFunction']).map(renderField)}</div><p className="eyebrow">Health measurements</p><div className="grid grid-cols-1 sm:grid-cols-2 gap-5">{(clinical?['bmi','HbA1c_level','blood_glucose_level']:iraqi?['Urea','Cr','HbA1c','Chol','TG','HDL','LDL','VLDL']:['Glucose','BloodPressure','BMI','Insulin','SkinThickness']).map(renderField)}</div>
      {error&&<div className="form-feedback mt-6 mb-0" role="alert">{error}</div>}
      {sameProfile.length>1&&<fieldset className="border-t border-[var(--color-border)] mt-7 pt-5" disabled={submitting}><legend className="text-sm font-medium pt-5">Models to compare · choose 2–4</legend><div className="grid sm:grid-cols-2 gap-3 mt-3">{sameProfile.map(candidate=><label key={candidate.modelId} className="flex gap-2 items-start text-sm"><input type="checkbox" checked={comparisonIds.includes(candidate.modelId)} disabled={submitting||(!comparisonIds.includes(candidate.modelId)&&comparisonIds.length>=4)} onChange={event=>{setComparisonSelection(event.target.checked?[...comparisonIds,candidate.modelId]:comparisonIds.filter(id=>id!==candidate.modelId));setComparison(null);}}/><span>{modelLabel(candidate)}<span className="block text-xs text-[var(--color-text-muted)] break-all">{candidate.modelVersion}</span></span></label>)}</div><p className="text-xs text-[var(--color-text-muted)] mt-3">The same measurements go to every selected model. Each successful result is saved with its version. Only models with the same Iraqi, clinical or PIMA input profile can be compared.</p></fieldset>}
      <div className="flex flex-wrap items-center gap-3 border-t border-[var(--color-border)] mt-7 pt-6"><button type="submit" disabled={submitting||!model} className="btn-primary"><Icon name="pulse" size={17}/>{submitting?'Generating estimate…':'Generate research estimate'}</button>{sameProfile.length>1&&<button type="button" className="btn-secondary" disabled={submitting||!model||comparisonIds.length<2} onClick={compareAll}><Icon name="layers" size={16}/>Compare {comparisonIds.length} models</button>}<button type="button" className="btn-quiet" disabled={submitting} onClick={()=>{setValues({});setErrors({});clearResults();}}>Clear form</button></div>
    </form>
    <aside className="space-y-5"><section className="card assessment-result" aria-live="polite" aria-busy={submitting}>{result?<><div className="section-heading mb-0"><h2>Research estimate</h2><Icon name="pulse" size={20}/></div><p className="result-probability">{(result.probability*100).toFixed(1)}<span className="text-2xl ml-1">%</span></p><span className="badge badge-neutral">{result.riskLevel} risk band</span><div className="h-1.5 rounded-full bg-[var(--color-surface-tertiary)] mt-7 overflow-hidden"><div className="h-full bg-[var(--color-primary-600)] rounded-full" style={{width:`${result.probability*100}%`}}/></div><p className="text-xs text-[var(--color-text-muted)] mt-3 leading-relaxed">The app’s research bands are &lt;30%, 30–60% and ≥60%. These are not clinical thresholds.</p><dl className="mt-5"><div className="small-definition"><dt>Model</dt><dd>{model&&result.modelId===model.modelId?modelLabel(model):result.trainingMethod}</dd></div><div className="small-definition"><dt>At this model’s cutoff</dt><dd>{outcomeLabel(result.prediction)}</dd></div><div className="small-definition"><dt>Model version</dt><dd className="font-mono break-all">{result.modelVersion}</dd></div></dl><Link to="/history" className="btn-secondary w-full mt-5">View saved assessment</Link></>:<><Icon name="pulse" size={25} className="text-[var(--color-text-muted)]"/><h2 className="text-lg font-medium mt-5">Your result belongs here.</h2><p className="text-sm text-[var(--color-text-muted)] mt-3 leading-relaxed">Complete the measurements to generate an estimate from the model you chose.</p><div className="small-definition mt-7"><span>Measurements entered</span><span>{completed} of {fields.length}</span></div><div className="small-definition"><span>Model source</span><span>Released registry model</span></div></>}</section><section className="card"><Icon name="info" size={19}/><h3 className="text-sm font-medium mt-4">Context matters.</h3><p className="text-xs text-[var(--color-text-muted)] mt-3 leading-relaxed">{clinical?'This profile classifies current status using HbA1c, glucose and demographic measurements. It does not predict future diabetes. Source collection and label provenance are not independently verified.':iraqi?'The Iraqi profile maps Y to positive and N/P to not currently classified diabetic. N/P are not asserted healthy; label timing and clinical validity are unverified.':'The PIMA profile was trained on adult women of Pima heritage and may not generalize to other populations.'} Results are research estimates, with no established clinical validity. Consult a qualified healthcare professional for medical decisions.</p></section></aside></div>
    {result&&model&&<section className="card mt-6"><h2 className="text-lg font-medium mb-4">Export this assessment</h2><ReportDownloads report={makeResearchReport(result.inputFeatures??{},model.inputProfile,[{model,result}],result.comparisonId)} name="fedhealth-assessment"/><p className="text-xs text-[var(--color-text-muted)] mt-3">Decision cutoff: {result.decisionThreshold??'saved classifier default'}. This is separate from the app’s displayed risk band.</p></section>}
    {comparison&&<section className="card mt-6" aria-live="polite"><div className="section-heading"><div><h2>Same measurements, selected models</h2><p>{successful.length} of {comparison.length} models answered{agree===false?' · available results disagree at their own cutoffs':agree===true?successful.length===comparison.length?' · all selected models agree at their own cutoffs':' · available results agree; some models did not answer':''}</p></div><Icon name="layers" size={20}/></div>
      <EstimateComparisonChart rows={comparison}/><div className="overflow-x-auto"><table className="w-full text-sm text-left"><thead><tr className="border-b border-[var(--color-border)]">{['Model','Estimate','Risk band','At the model’s cutoff','Test recall','Test F1'].map(label=><th className="py-3 pr-5 font-medium whitespace-nowrap" key={label}>{label}</th>)}</tr></thead><tbody>{comparison.map(row=><tr key={row.model.modelId} className="border-b border-[var(--color-border)] last:border-0"><td className="py-3 pr-5 min-w-52">{modelLabel(row.model)}{row.model.isDefault&&<span className="badge badge-neutral ml-2">Default</span>}<p className="text-xs text-[var(--color-text-muted)] font-mono break-all mt-1">{row.model.modelVersion}</p></td>{row.result?<><td className="py-3 pr-5 font-medium tabular-nums">{(row.result.probability*100).toFixed(1)}%</td><td className="py-3 pr-5">{row.result.riskLevel}</td><td className="py-3 pr-5">{outcomeLabel(row.result.prediction)}</td></>:<td className="py-3 pr-5 text-[var(--color-error)]" colSpan={3}>{row.error}</td>}<td className="py-3 pr-5 tabular-nums">{pct(row.model.metrics.recall)}</td><td className="py-3 pr-5 tabular-nums">{num(row.model.metrics.f1_score,3)}</td></tr>)}</tbody></table></div>
      <p className="text-xs text-[var(--color-text-muted)] mt-4 leading-relaxed">Each estimate is saved in your history with its model version. Models can differ on the same person; a difference is not evidence that either is right. These are research estimates, not a diagnosis.</p>
      <div className="mt-5"><ReportDownloads report={makeResearchReport(comparisonInputs,model?.inputProfile??'',comparison,comparisonId)} name="fedhealth-model-comparison"/></div>
    </section>}
    {result?.id&&model?.explainabilityAvailable&&<ExplainabilityPanel key={result.id} assessmentId={result.id}/>}
    <details className="card mt-6"><summary className="cursor-pointer font-medium">How the shared model learns, and what this result means</summary><div className="text-sm text-[var(--color-text-secondary)] space-y-4 mt-4"><p><strong>FedAvg:</strong> participating hospitals start from the same model. Each trains its own copy, sends parameter changes plus its training-record count, then receives the sample-weighted global update for the next round. Four local models are participants; they are different from the alternative released algorithms in this model selector.</p><p><strong>FedProx:</strong> adds a proximal term during local learning to limit how far a hospital’s update moves from the shared model. A federated neural network uses neural weights with the same shared-architecture requirement. The centralized baseline trains on pooled records and is labelled separately.</p><p><strong>Training vs assessment:</strong> entering measurements here runs the model you selected; it does not retrain it. Hospital federation uses separate local clients. Training simulations and batch uploads process data centrally. Individual updates may leak information; secure aggregation and clinical validation are not provided.</p><p><strong>Comparing results:</strong> compare only models that accept the same measurements. They may agree, disagree or return similar probabilities. Held-out scores describe each model’s recorded dataset and protocol; they are not personal certainty or proof of clinical validity.</p></div></details>
  </div>;
}
