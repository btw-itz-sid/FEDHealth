import type { TraceRound } from '@/components/FederationRoundInspector';
export interface Participant { hospitalId: string; name: string; clientId: number }
export interface Federation {
  id: string; name: string; status: string; currentRound: number; numRounds: number;
  participants: Participant[]; receivedCount: number; evaluatedCount: number;
  expiresAt: string; createdAt: string; modelId: string | null; protocolId: string;
  trainingCounts?: Record<string, number>; evaluations?: Record<string, { testCount: number }>;
  rounds?: TraceRound[]; metrics?: { accuracy: number; recall: number; f1_score: number; num_test_samples: number; specificity?: number; negative_f1?: number; balanced_accuracy?: number; precision?: number; confusion_matrix?: number[][] } | null;
  submittedHospitalIds?: string[];
}
export interface FederationCreated { session: Federation; credentials: (Participant & { key: string })[] }
