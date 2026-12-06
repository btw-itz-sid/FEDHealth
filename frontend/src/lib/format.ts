export function pct(value: number | null | undefined, digits = 1): string {
  return value != null ? `${(value * 100).toFixed(digits)}%` : '—';
}

export function num(value: number | null | undefined, digits = 4): string {
  return value != null ? value.toFixed(digits) : '—';
}

export function methodLabel(exp: {
  trainingMethod?: string;
  partitionType?: string;
  differentialPrivacy?: boolean;
  balanceClasses?: boolean;
  dpConfig?: { epsilon?: number } | null;
  configSnapshot?: { hospitalDatasetIds?: string[]; proximalMu?: number; modelFamily?: string; dirichletAlpha?: number } | null;
}): string {
  const snapshot = exp.configSnapshot;
  const fedProx = exp.trainingMethod === 'fedavg' && (snapshot?.proximalMu ?? 0) > 0;
  const method =
    fedProx ? `FedProx μ=${snapshot!.proximalMu}`
    : exp.trainingMethod === 'fedavg' ? 'FedAvg'
    : exp.trainingMethod === 'local_only' ? 'Local only'
    : exp.trainingMethod === 'centralized' ? 'Centralized'
    : exp.trainingMethod || '—';
  const parts = [method];
  if (snapshot?.modelFamily === 'mlp') parts.push('Network');
  if (snapshot?.hospitalDatasetIds?.length === 4) {
    parts.push('4 hospital CSVs');
  } else if (exp.partitionType && exp.partitionType !== 'none') {
    parts.push(exp.partitionType === 'non_iid' ? `Non-IID${snapshot?.dirichletAlpha != null ? ` α=${snapshot.dirichletAlpha}` : ''}` : 'IID');
  }
  if (exp.differentialPrivacy) {
    parts.push(`DP ε=${exp.dpConfig?.epsilon ?? '?'}`);
  }
  if (exp.balanceClasses) {
    parts.push('Balanced');
  }
  return parts.join(' · ');
}

export function modelMethodLabel(method?: string): string {
  switch (method) {
    case 'fedavg': return 'FedAvg';
    case 'fedprox': return 'FedProx';
    case 'fedavg_dp': return 'FedAvg + DP';
    case 'fedadam': return 'FedAdam';
    case 'local_only': return 'Local only';
    case 'centralized': return 'Centralized';
    default: return method || '—';
  }
}

/** Method and model family together, e.g. "FedProx · Logistic regression" or "FedAvg · Neural network". */
export function modelLabel(model: { trainingMethod?: string; modelType?: string }): string {
  const type = model.modelType ?? '';
  const family =
    type === 'federated_mlp' || type === 'fedavg_iraqi_mlp' ? 'Neural network'
    : type === 'fixed_binned_logistic_regression' ? 'Binned logistic regression'
    : type === 'fixed_spline_logistic_regression' ? 'Spline logistic regression'
    : /logistic/i.test(type) ? 'Logistic regression'
    : type.replace(/Classifier$/, '').replace(/([a-z])([A-Z])/g, '$1 $2');
  return family ? `${modelMethodLabel(model.trainingMethod)} · ${family}` : modelMethodLabel(model.trainingMethod);
}

export function statusBadge(status?: string): string {
  switch (status) {
    case 'completed':
    case 'valid':
    case 'ready':
      return 'badge-success';
    case 'running':
    case 'validating':
      return 'badge-warning';
    case 'failed':
    case 'invalid':
      return 'badge-error';
    case 'queued':
    case 'pending':
      return 'badge-info';
    default:
      return 'badge-neutral';
  }
}

export function riskColor(level?: string): string {
  switch (level) {
    case 'High': return '#ef4444';
    case 'Moderate': return '#f59e0b';
    default: return '#10b981';
  }
}

export function downloadFile(filename: string, content: string, type: string) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

export function toCsv(rows: Record<string, unknown>[]): string {
  if (rows.length === 0) return '';
  const headers = Object.keys(rows[0]);
  const escape = (v: unknown) => {
    const s = v == null ? '' : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [headers.join(','), ...rows.map((r) => headers.map((h) => escape(r[h])).join(','))].join('\n');
}

export const CHART_COLORS = ['#3d6c63', '#899d92', '#a28c61', '#94756d', '#737a91', '#a48b91', '#64748b', '#7f9062'];
