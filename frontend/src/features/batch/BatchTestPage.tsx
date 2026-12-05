import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import PageHeader from '@/components/ui/PageHeader';
import api from '@/lib/api';
import { downloadFile, modelLabel } from '@/lib/format';
import { useAuth } from '@/contexts/AuthContext';
import type { BatchResult } from './types';

type ModelInfo = Awaited<ReturnType<typeof api.getAssessmentModel>>;
const csvCell = (value: string) => '"' + (/^[=+\-@\t\r\n]/.test(value) ? "'" + value : value).replace(/"/g,'""') + '"';
const pct = (v: number | null | undefined) => v == null ? '—' : `${(v * 100).toFixed(2)}%`;

export default function BatchTestPage() {
  const { user } = useAuth();
  const researcher = user?.role === 'admin' || user?.role === 'researcher';
  const [info, setModel] = useState<ModelInfo | null>(null);
  const [selectedId, setSelectedId] = useState('');
  const choices = info ? (info.models?.length ? info.models : [info]) : [];
  const model = choices.find(item => item.modelId === selectedId) ?? choices[0] ?? null;
  const [error, setError] = useState('');
  const [mode, setMode] = useState<'csv' | 'zip'>('csv');
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<BatchResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { let mounted = true; api.getAssessmentModel().then(value => { if (mounted) setModel(value); }).catch(e => { if (mounted) setError(e.message); }).finally(() => { if (mounted) setLoading(false); }); return () => { mounted = false; }; }, []);
  const choose = (candidate?: File) => {
    setError(''); setResult(null); setFile(null);
    if (!candidate) return;
    if (!candidate.name.toLowerCase().endsWith(`.${mode}`)) { setError(`Choose a .${mode} file for this mode.`); if (input.current) input.current.value = ''; return; }
    if (!candidate.size || candidate.size > 5 * 1024 * 1024) { setError('Choose a non-empty file no larger than 5 MB.'); if (input.current) input.current.value = ''; return; }
    setFile(candidate);
  };
  const run = async () => {
    if (!file || !model) return;
    setError(''); setResult(null); setBusy(true);
    try { setResult(await api.evaluateBatch(file, model.modelId)); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not evaluate this file.'); }
    finally { setBusy(false); }
  };
  const exportRows = () => {
    if (!result) return;
    const rows = result.records.map(row => [csvCell(row.file), row.row, row.probability.toFixed(6), row.prediction, row.actual ?? ''].join(','));
    downloadFile('fedhealth-batch-predictions.csv', ['file,csv_row,probability,prediction,actual', ...rows].join('\n') + '\n', 'text/csv');
  };
  const clinical = model?.inputProfile === 'clinical-demographic-v1';
  const iraqi = model?.inputProfile === 'iraqi-clinical-v1';
  return <div>
    <PageHeader eyebrow="Assessments / CSV upload" title="CSV assessments" description="Test one CSV or compare CSV groups against a released model. This runs predictions without training or changing the model." actions={researcher ? <Link className="btn-secondary" to="/experiments">Train a new model</Link> : <Link className="btn-secondary" to="/assess">Enter measurements instead</Link>} />
    {error && <div className="form-feedback" role="alert">{error}</div>}
    <section className="card mb-6">
      <h2 className="text-lg font-medium">1. Choose the model and check its input profile</h2>
      {loading ? <p role="status" className="mt-4">Loading released models…</p> : model ? <><label className="label mt-4" htmlFor="batch-model">Model to test</label><select id="batch-model" className="input" value={model.modelId} disabled={busy} onChange={event => { setSelectedId(event.target.value); setResult(null); setError(''); }}>{choices.map(item => <option key={item.modelId} value={item.modelId}>{modelLabel(item)} — {item.inputProfile === 'clinical-demographic-v1' ? 'Clinical & demographic' : item.inputProfile==='iraqi-clinical-v1'?'Iraqi diabetes':'PIMA'} columns{item.isDefault ? ' (default)' : ''}</option>)}</select><p className="text-sm mt-3">{clinical ? 'Clinical & demographic measurements' : iraqi?'Iraqi clinical measurements':'PIMA measurements'} · <span className="font-mono break-all">{model.modelVersion}</span></p><p className="text-sm mt-3 text-[var(--color-text-secondary)]">Required columns: {model.featureColumns.join(', ')}. Add <strong>{clinical ? 'diabetes' : iraqi?'CLASS (Y/N/P)':'Outcome (0/1)'}</strong> with known labels to calculate class-wise metrics. Without labels, you receive predictions only.</p><button className="section-link text-sm mt-3" onClick={() => downloadFile(`fedhealth-${clinical ? 'clinical' : iraqi?'iraqi':'pima'}-batch-template.csv`, [...model.featureColumns, clinical ? 'diabetes' : iraqi?'CLASS':'Outcome'].join(',') + '\n', 'text/csv')}>Download CSV column template</button></> : <p className="mt-3">No active model is available. Check the model registry before testing.</p>}
    </section>
    <section className="card mb-6">
      <h2 className="text-lg font-medium">2. Choose your test data</h2>
      <fieldset className="flex flex-wrap gap-6 mt-5" disabled={busy}><legend className="sr-only">Test input mode</legend>{([['csv', 'One CSV'], ['zip', 'Grouped CSVs in a ZIP']] as const).map(([value, label]) => <label className="flex items-center gap-2 text-sm" key={value}><input type="radio" name="batch-mode" value={value} checked={mode === value} onChange={() => { setMode(value); setFile(null); setResult(null); setError(''); if (input.current) input.current.value = ''; }} />{label}</label>)}</fieldset>
      <p className="text-sm mt-4 text-[var(--color-text-secondary)]">{mode === 'zip' ? 'Use a flat ZIP containing 1–12 CSVs, with one hospital or group per file. No folders, nested ZIPs or README files. All files must use the same schema and label availability.' : 'Use a CSV with one header row. These records are all evaluated; no new train/test split is made.'} Maximum 5 MB upload, 10 MB expanded ZIP and 10,000 total records. Duplicate feature records are rejected to avoid counting them twice.</p>
      <div className="mt-5"><label className="label" htmlFor="batch-file">{mode === 'zip' ? 'CSV-only ZIP archive' : 'CSV test file'}</label><input id="batch-file" type="file" accept={`.${mode}`} ref={input} disabled={busy} className="input" onChange={event => choose(event.target.files?.[0])} /></div>
      <p className="text-sm mt-4 text-[var(--color-text-secondary)]">Use public or mock records. This test sends CSV rows to the application server for evaluation; it is separate from the hospital-local federated training workflow. Files are processed temporarily and are not retained in dataset storage or individual assessment history.</p>
      <button className="btn-primary mt-5" disabled={!file || !model || busy} onClick={run}>{busy ? 'Testing the saved model…' : 'Run batch test'}</button>
      {busy && <p role="status" className="text-sm mt-3">Evaluating your selected records. The model and its threshold stay fixed.</p>}
    </section>
    {result && <div aria-live="polite">
      <section className="card mb-6"><div className="section-heading"><div><h2>Results for these uploaded records</h2><p>{result.overall.rows.toLocaleString()} records · {result.groups.length} {result.groups.length === 1 ? 'file' : 'groups'} · {result.training_method}</p></div><button className="btn-secondary" onClick={() => downloadFile('fedhealth-batch-report.json', JSON.stringify(result, null, 2), 'application/json')}>Download report</button></div>
        <p className="text-xs font-mono break-all">Model version: {result.model_version}</p>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-6 mt-6">{[['Accuracy', result.overall.metrics?.accuracy], ['Precision', result.overall.metrics?.precision], ['Recall', result.overall.metrics?.recall], ['Positive F1', result.overall.metrics?.f1_score], ['Specificity', result.overall.metrics?.specificity], ['Minority F1', result.overall.metrics?.negative_f1], ['Balanced accuracy', result.overall.metrics?.balanced_accuracy]].map(([label, value]) => <div key={String(label)}><p className="text-sm text-[var(--color-text-secondary)]">{label}</p><p className="text-2xl mt-2">{pct(value as number | null | undefined)}</p></div>)}</div>
        {result.overall.metrics ? <><p className="text-sm mt-5">Always-negative baseline: {pct(result.overall.metrics.always_negative_accuracy)} accuracy. Known positive records: {result.overall.metrics.positive_labels}. Predicted positive: {result.overall.predicted_positive}.</p><p className="text-sm mt-3">Correct negatives: {result.overall.metrics.confusion_matrix[0][0]} · False positives: {result.overall.metrics.confusion_matrix[0][1]} · Missed positives: {result.overall.metrics.confusion_matrix[1][0]} · Correct positives: {result.overall.metrics.confusion_matrix[1][1]}.</p></> : <p className="text-sm mt-5">No known labels supplied: accuracy, recall and F1 cannot be calculated. Predicted positive: {result.overall.predicted_positive} of {result.overall.rows}.</p>}
        <p className="text-sm mt-4 text-[var(--color-text-secondary)]">Scores describe these uploaded records. Synthetic examples and differences between groups do not establish clinical performance. A dash means labels are missing or the metric has no defined denominator. Overall scores combine confusion counts, rather than averaging group percentages.</p>
      </section>
      <section className="card mb-6"><h2 className="text-lg font-medium">Compare groups</h2><div className="overflow-x-auto mt-4"><table className="w-full text-sm text-left"><thead><tr>{['CSV / group', 'Records', 'Positive labels', 'Predicted positive', 'Accuracy', 'Recall', 'F1'].map(label => <th className="p-3 border-b font-medium whitespace-nowrap" key={label}>{label}</th>)}</tr></thead><tbody>{result.groups.map(group => <tr key={group.file}><td className="p-3 border-b">{group.file}</td><td className="p-3 border-b">{group.rows}</td><td className="p-3 border-b">{group.metrics?.positive_labels ?? '—'}</td><td className="p-3 border-b">{group.predicted_positive}</td><td className="p-3 border-b">{pct(group.metrics?.accuracy)}</td><td className="p-3 border-b">{pct(group.metrics?.recall)}</td><td className="p-3 border-b">{pct(group.metrics?.f1_score)}</td></tr>)}</tbody></table></div></section>
      <section className="card"><div className="section-heading"><div><h2>Prediction preview</h2><p>First {Math.min(12, result.records.length)} rows. Download all {result.records.length.toLocaleString()} predictions as CSV.</p></div><button className="btn-secondary" onClick={exportRows}>Download predictions</button></div><div className="overflow-x-auto"><table className="w-full text-sm text-left"><thead><tr>{['File', 'CSV row', 'Probability', 'Predicted label', 'Known label'].map(label => <th className="p-3 border-b font-medium" key={label}>{label}</th>)}</tr></thead><tbody>{result.records.slice(0, 12).map(row => <tr key={`${row.file}:${row.row}`}><td className="p-3 border-b">{row.file}</td><td className="p-3 border-b">{row.row}</td><td className="p-3 border-b">{pct(row.probability)}</td><td className="p-3 border-b">{row.prediction}</td><td className="p-3 border-b">{row.actual ?? '—'}</td></tr>)}</tbody></table></div></section>
    </div>}
  </div>;
}
