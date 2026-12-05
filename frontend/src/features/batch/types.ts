export interface BatchMetrics {
  accuracy: number; precision: number | null; recall: number | null; f1_score: number | null;
  specificity?: number | null; negative_f1?: number | null; balanced_accuracy?: number | null;
  always_negative_accuracy: number; positive_labels: number; confusion_matrix: number[][];
}
export interface BatchSummary { rows: number; predicted_positive: number; mean_probability: number; metrics: BatchMetrics | null }
export interface BatchResult {
  model_id: string; model_version: string; training_method: string; input_profile: string;
  decision_threshold: number | null; has_labels: boolean; notice: string;
  overall: BatchSummary; groups: (BatchSummary & { file: string })[];
  records: { file: string; row: number; probability: number; prediction: number; actual: number | null }[];
}
