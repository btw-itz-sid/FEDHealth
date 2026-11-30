import { modelLabel } from '@/lib/format';
import type { AssessmentModel } from '@/lib/api';

type Row = { model: AssessmentModel; result?: { probability: number }; error?: string };

/** A common zero-based scale compares estimates; it does not imply accuracy. */
export default function EstimateComparisonChart({ rows }: { rows: Row[] }) {
  return <figure className="my-6" aria-label="Model estimate comparison chart">
    <figcaption className="text-sm font-medium mb-4">Estimated probability by model</figcaption>
    <div className="space-y-5">{rows.map(row => <div key={row.model.modelId}>
      <div className="flex justify-between gap-4 text-sm mb-2"><span>{modelLabel(row.model)}</span><span className="tabular-nums font-medium">{row.result ? `${(row.result.probability * 100).toFixed(1)}%` : 'Unavailable'}</span></div>
      <div className="h-3 bg-[var(--color-surface-tertiary)] rounded-sm overflow-hidden" aria-hidden="true"><div className="h-full bg-[var(--color-primary-600)]" style={{ width: `${row.result ? Math.max(0, Math.min(100, row.result.probability * 100)) : 0}%` }} /></div>
    </div>)}</div>
    <div className="flex justify-between text-xs text-[var(--color-text-muted)] mt-2" aria-hidden="true"><span>0%</span><span>50%</span><span>100%</span></div>
    <p className="text-xs text-[var(--color-text-muted)] mt-3">Same measurements, different saved models. These bars show estimates, not model accuracy or clinical certainty. Unavailable models have no estimate.</p>
  </figure>;
}
