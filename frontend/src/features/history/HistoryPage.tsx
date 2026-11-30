import { Fragment, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';
import api from '@/lib/api';
import PageHeader from '@/components/ui/PageHeader';
import Icon from '@/components/ui/Icon';
import { PIMA_FEATURE_FIELDS } from '@/lib/pima';
import { CLINICAL_FEATURE_FIELDS } from '@/lib/clinical';
import { modelMethodLabel, riskColor } from '@/lib/format';
import ReportDownloads from '@/components/ReportDownloads';
import { makeResearchReport, measurementKey, type ReportEstimate } from '@/lib/assessment-report';

const PAGE_SIZE = 10;

export default function HistoryPage() {
  const [page, setPage] = useState(1);
  const [data, setData] = useState<any>(null);
  const [trend, setTrend] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [expanded, setExpanded] = useState<string | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  useEffect(() => { setSelected([]); }, [page]);

  useEffect(() => {
    setLoading(true);
    api.getPredictions(page, PAGE_SIZE)
      .then(setData)
      .catch((err) => setError(err.message || 'Failed to load history'))
      .finally(() => setLoading(false));
  }, [page]);

  useEffect(() => {
    api.getPredictions(1, 100)
      .then((r) => setTrend(
        [...(r.items || [])].reverse().map((p: any) => ({
          date: new Date(p.createdAt).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }),
          probability: Math.round(p.probability * 1000) / 10,
        })),
      ))
      .catch(() => {});
  }, []);

  const items = data?.items || [];
  const compared: ReportEstimate[] = items.filter((item: ReportEstimate) => selected.includes(item.id!));
  const sameMeasurements = compared.length >= 2 && compared.every(row => measurementKey(row.inputFeatures??{}) === measurementKey(compared[0].inputFeatures??{}));
  const historyReport = (rows: ReportEstimate[]) => makeResearchReport(rows[0].inputFeatures??{},rows[0].inputFeatures?.HbA1c_level!=null?'clinical-demographic-v1':'pima-v1',rows.map(result=>({model:{modelId:result.modelId,modelVersion:result.modelVersion,trainingMethod:result.trainingMethod,modelType:result.modelType??undefined},result})),rows.every(row=>row.comparisonId&&row.comparisonId===rows[0].comparisonId)?rows[0].comparisonId:null);

  return (
    <div>
      <PageHeader eyebrow="Assessments / Your records" title="Assessment history" description="Every estimate, with the measurements and model version behind it. Only your account can access these records." actions={<Link to="/assess" className="btn-primary"><Icon name="plus" size={16}/>New assessment</Link>} />

      {error && <div className="mb-4 p-3 rounded-lg bg-red-50 text-sm text-red-700">{error}</div>}
      {!!items.length&&<section className="card mb-6"><h2 className="text-lg font-medium">Compare saved assessments</h2><p className="text-sm text-[var(--color-text-secondary)] mt-3">Select 2–4 records with identical measurements to compare saved model versions. Different measurements cannot form a same-input comparison. Selection applies to this page only.</p>{selected.length>0&&<button className="section-link text-sm mt-3" onClick={()=>setSelected([])}>Clear selection ({selected.length})</button>}{compared.length>=2&&!sameMeasurements&&<p className="form-feedback mt-4" role="alert">The selected measurements differ. Choose records created from the same inputs.</p>}{sameMeasurements&&<><div className="overflow-x-auto mt-5"><table className="w-full text-sm text-left"><thead><tr>{['Saved model version','Estimate','Predicted label','Cutoff'].map(label=><th className="p-3 border-b font-medium" key={label}>{label}</th>)}</tr></thead><tbody>{compared.map(row=><tr key={row.id}><td className="p-3 border-b font-mono text-xs">{row.modelVersion}</td><td className="p-3 border-b">{(row.probability*100).toFixed(2)}%</td><td className="p-3 border-b">{row.prediction===1?'Positive research label':'Negative research label'}</td><td className="p-3 border-b">{row.decisionThreshold??'Not recorded / default'}</td></tr>)}</tbody></table></div><div className="mt-5"><ReportDownloads report={historyReport(compared)} name="fedhealth-saved-comparison"/></div></>}</section>}

      {trend.length > 1 && (
        <div className="card mb-6">
          <h2 className="text-base font-medium mb-2">Research estimates over time</h2>
          <p className="text-xs text-[var(--color-text-muted)] mb-5">Changes can reflect different inputs or model versions. This chart does not measure a clinical health trend.</p>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={trend} margin={{ top: 5, right: 20, bottom: 5, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="date" fontSize={12} />
                <YAxis domain={[0, 100]} unit="%" fontSize={12} />
                <Tooltip formatter={(v: number) => [`${v}%`, 'Probability']} />
                <ReferenceLine y={30} stroke="#a28c61" strokeDasharray="4 4" />
                <ReferenceLine y={60} stroke="#94756d" strokeDasharray="4 4" />
                <Line type="monotone" dataKey="probability" stroke="#416f62" strokeWidth={2} dot={{ r: 3 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      <div className="card">
        {loading ? (
          <div className="flex justify-center py-8">
            <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-[var(--color-primary-600)]"></div>
          </div>
        ) : items.length === 0 ? (
          <div className="text-center py-12 text-[var(--color-text-muted)]">
            <Icon name="clock" size={28} className="mx-auto mb-4" />
            <p className="mb-4">No assessments yet.</p>
            <Link to="/assess" className="btn-primary">Take your first assessment</Link>
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-[var(--color-border)] text-left text-[var(--color-text-muted)]">
                    <th className="py-3 px-2 font-medium">Date</th>
                    <th className="py-3 px-2 font-medium">Risk</th>
                    <th className="py-3 px-2 font-medium">Probability</th>
                    <th className="py-3 px-2 font-medium">Glucose</th>
                    <th className="py-3 px-2 font-medium">BMI</th>
                    <th className="py-3 px-2 font-medium">Model</th>
                    <th className="py-3 px-2"></th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((p: any) => (
                    <Fragment key={p.id}>
                      <tr className="border-b border-[var(--color-border)] hover:bg-[var(--color-surface-secondary)]">
                        <td className="py-3 px-2">{new Date(p.createdAt).toLocaleString()}</td>
                        <td className="py-3 px-2">
                          <span className="font-semibold" style={{ color: riskColor(p.riskLevel) }}>{p.riskLevel}</span>
                        </td>
                        <td className="py-3 px-2">{(p.probability * 100).toFixed(1)}%</td>
                        <td className="py-3 px-2">{p.inputFeatures?.Glucose ?? p.inputFeatures?.blood_glucose_level}</td>
                        <td className="py-3 px-2">{p.inputFeatures?.BMI ?? p.inputFeatures?.bmi}</td>
                        <td className="py-3 px-2 text-xs">{modelMethodLabel(p.trainingMethod)}</td>
                        <td className="py-3 px-2 text-right">
                          <label className="inline-flex items-center gap-2 mr-4"><input type="checkbox" aria-label={`Compare assessment ${p.id}`} checked={selected.includes(p.id)} disabled={!selected.includes(p.id)&&selected.length>=4} onChange={event=>setSelected(event.target.checked?[...selected,p.id]:selected.filter(id=>id!==p.id))}/><span className="text-xs">Compare</span></label>
                          <button
                            onClick={() => setExpanded(expanded === p.id ? null : p.id)}
                            className="text-xs text-[var(--color-primary-600)] hover:underline"
                          >
                            {expanded === p.id ? 'Hide' : 'Details'}
                          </button>
                        </td>
                      </tr>
                      {expanded === p.id && (
                        <tr className="border-b border-[var(--color-border)] bg-[var(--color-surface-secondary)]">
                          <td colSpan={7} className="px-4 py-3">
                            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                              {(p.inputFeatures?.HbA1c_level != null ? CLINICAL_FEATURE_FIELDS : PIMA_FEATURE_FIELDS).map((f) => (
                                <div key={f.name}>
                                  <span className="text-[var(--color-text-muted)]">{f.label}:</span>{' '}
                                  <span className="font-medium">{p.inputFeatures?.[f.name]} {f.unit}</span>
                                </div>
                              ))}
                            </div>
                            <p className="mt-2 text-[10px] text-[var(--color-text-muted)] font-mono">
                              Model version {p.modelVersion}
                            </p>
                            <div className="mt-4"><ReportDownloads report={historyReport([p])} name="fedhealth-saved-assessment"/></div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>

            {data.totalPages > 1 && (
              <div className="flex items-center justify-between mt-4 text-sm">
                <span className="text-[var(--color-text-muted)]">
                  Page {data.page} of {data.totalPages} · {data.total} assessments
                </span>
                <div className="flex gap-2">
                  <button className="btn-secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
                  <button className="btn-secondary" disabled={page >= data.totalPages} onClick={() => setPage(page + 1)}>Next</button>
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
