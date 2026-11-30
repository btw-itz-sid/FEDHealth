/** Pure, local report builders. No network calls and no account identifiers. */
export interface ReportEstimate {
  id?: string; createdAt?: string; modelId: string; modelVersion: string; modelType?: string | null;
  trainingMethod: string; probability: number; prediction: number; riskLevel: string;
  decisionThreshold?: number | null; inputFeatures?: Record<string, string | number>; disclaimer?: string;
  comparisonId?: string | null;
}
export interface ReportRow {
  model: { modelId: string; modelVersion: string; modelType?: string; trainingMethod: string };
  result?: ReportEstimate; error?: string;
}
export interface ResearchReport {
  schemaVersion: 1; generatedAt: string; inputProfile: string; comparisonId: string | null;
  inputFeatures: Record<string, string | number>;
  results: { status: 'available' | 'unavailable'; modelId: string; modelVersion: string; modelType: string | null;
    trainingMethod: string; probability: number | null; prediction: number | null; riskBand: string | null;
    decisionThreshold: number | null; assessmentId: string | null; assessedAt: string | null; error: string | null }[];
  notice: string;
}

export function makeResearchReport(inputs: Record<string, string | number>, inputProfile: string, rows: ReportRow[], comparisonId?: string | null): ResearchReport {
  return { schemaVersion: 1, generatedAt: new Date().toISOString(), inputProfile, comparisonId: comparisonId ?? null,
    inputFeatures: { ...inputs }, results: rows.map(({ model, result, error }) => ({
      status: result ? 'available' : 'unavailable', modelId: result?.modelId ?? model.modelId,
      modelVersion: result?.modelVersion ?? model.modelVersion, modelType: result?.modelType ?? model.modelType ?? null,
      trainingMethod: result?.trainingMethod ?? model.trainingMethod, probability: result?.probability ?? null,
      prediction: result?.prediction ?? null, riskBand: result?.riskLevel ?? null,
      decisionThreshold: result?.decisionThreshold ?? null, assessmentId: result?.id ?? null,
      assessedAt: result?.createdAt ?? null, error: error ?? null })),
    notice: 'RESEARCH ESTIMATES ONLY. Not a clinical diagnosis or future-onset forecast. Probabilities may differ across models; differences do not establish which model is correct. Risk bands (<30%, 30-60%, >=60%) are application display bands, not clinical thresholds. An absent cutoff is not recorded in this result; the classifier may have used its default rule. Inputs and model versions are preserved for traceability.' };
}

export function reportCsv(report: ResearchReport): string {
  const inputs = Object.keys(report.inputFeatures).sort();
  const header = ['status','assessment_id','assessed_at','model_id','model_version','model_type','training_method','input_profile','probability','prediction','risk_band','decision_cutoff','comparison_id',...inputs,'error','research_notice'];
  const cell = (value: unknown) => {
    let text = value == null ? '' : String(value);
    // Text must never become an executable spreadsheet formula after export.
    if (typeof value === 'string' && /^[\s]*[=+@\-\t\r]/.test(text)) text = "'" + text;
    return /[",\n\r]/.test(text) ? `"${text.replace(/"/g,'""')}"` : text;
  };
  return [header.map(cell).join(','), ...report.results.map(row => [row.status,row.assessmentId,row.assessedAt,row.modelId,row.modelVersion,row.modelType,row.trainingMethod,report.inputProfile,row.probability,row.prediction,row.riskBand,row.decisionThreshold,report.comparisonId,...inputs.map(key=>report.inputFeatures[key]),row.error,report.notice].map(cell).join(','))].join('\n')+'\n';
}

const html = (v: unknown) => String(v ?? 'Not recorded').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]!));
const unit: Record<string,string> = { age:'years',Age:'years',bmi:'kg/m²',BMI:'kg/m²',HbA1c_level:'%',blood_glucose_level:'mg/dL',Glucose:'mg/dL',BloodPressure:'mm Hg',SkinThickness:'mm',Insulin:'µU/mL',Pregnancies:'count' };
export function printableReport(report: ResearchReport): string {
  const measures=Object.entries(report.inputFeatures).map(([key,value])=>`<tr><th>${html(key)}</th><td>${html(value)} ${html(unit[key] ?? '')}</td></tr>`).join('');
  const results=report.results.map(row=>`<tr><td>${html(row.trainingMethod)}<br>${html(row.modelType)}<small>${html(row.modelId)}<br>Version ${html(row.modelVersion)}${row.assessmentId?`<br>Assessment ${html(row.assessmentId)}`:''}${row.assessedAt?`<br>Assessed ${html(row.assessedAt)}`:''}</small></td><td>${row.probability==null?'Unavailable':`${(row.probability*100).toFixed(2)}%`}</td><td>${row.prediction==null?'—':row.prediction===1?'Positive research label':'Negative research label'}</td><td>${html(row.riskBand)}</td><td>${row.decisionThreshold==null?'Not recorded / default':html(row.decisionThreshold)}</td></tr>${row.error?`<tr><td colspan="5">${html(row.error)}</td></tr>`:''}`).join('');
  return `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>FedHealth research report</title><style>body{font:15px/1.55 Arial,sans-serif;color:#18333d;max-width:960px;margin:40px auto;padding:0 24px}h1{font-size:28px;margin-bottom:4px}h2{font-size:19px;margin-top:32px}p,small{color:#54646c}small{display:block;font-size:11px;overflow-wrap:anywhere;margin-top:5px}table{border-collapse:collapse;width:100%;margin-top:14px}th,td{padding:11px 9px;border-bottom:1px solid #d8dede;text-align:left;vertical-align:top}th{font-weight:600}button{background:#18333d;color:white;border:0;padding:11px 16px;cursor:pointer;border-radius:5px}.notice{border-top:1px solid #d8dede;margin-top:30px;padding-top:18px;font-size:12px}@media print{button{display:none}body{margin:0;padding:0;font-size:11px}tr{break-inside:avoid}h2{break-after:avoid}@page{size:A4;margin:16mm}}</style><header><p>FEDHEALTH / RESEARCH WORKSPACE</p><h1>${report.results.length>1?'Model comparison':'Assessment'} report</h1><p>Exported ${html(report.generatedAt)} (UTC)<br>Input profile: ${html(report.inputProfile)}</p><button onclick="window.print()">Print / Save as PDF</button></header><h2>Measurements supplied</h2><table>${measures}</table><h2>Recorded model results</h2><table><thead><tr><th>Model / version</th><th>Estimate</th><th>Classification</th><th>Display band</th><th>Cutoff</th></tr></thead><tbody>${results}</tbody></table>${report.comparisonId?`<small>Comparison ID: ${html(report.comparisonId)}</small>`:''}<p class="notice">${html(report.notice)}</p></html>`;
}

/** Match only identical measurements; compare historical versions without a misleading health trend. */
export function measurementKey(features: Record<string,string|number>): string {
  return JSON.stringify(Object.keys(features).sort().map(key => {
    const value=features[key];
    return [key, ['gender','smoking_history'].includes(key)||String(value).trim()===''||!Number.isFinite(Number(value)) ? value : Number(value)];
  }));
}
