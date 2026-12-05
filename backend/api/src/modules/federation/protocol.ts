import { createHash } from 'crypto';
export const PROTOCOL = {
  id: 'pima-logreg-fixed-v1',
  features: ['Pregnancies', 'Glucose', 'BloodPressure', 'SkinThickness', 'Insulin', 'BMI', 'DiabetesPedigreeFunction', 'Age'],
  centers: [0, 100, 70, 20, 100, 25, 0.5, 40], scales: [5, 50, 30, 20, 100, 15, 0.5, 20],
  zeroInvalid: ['Glucose', 'BloodPressure', 'SkinThickness', 'Insulin', 'BMI'],
  localEpochs: 5, learningRate: 0.1, batchSize: 32, seed: 42,
  testFraction: 0.2, validationFraction: 0.2, balanceClasses: true, clipNorm: 5,
  decisionThreshold: 0.5,
};
export const digest = (value: unknown) => createHash('sha256').update(JSON.stringify(value)).digest('hex');

export function aggregateRound(session: { parameters: number[]; updates: Record<string, any>; participants: { hospitalId: string; clientId: number }[]; currentRound: number; config?: { parameterNames?: string[]; parameterLayout?: string[] } }) {
  const total = session.participants.reduce((n, p) => n + session.updates[p.hospitalId].numSamples, 0);
  const weighted = Array(session.parameters.length).fill(0) as number[];
  const clientUpdates = session.participants.map(participant => {
    const update = session.updates[participant.hospitalId];
    const weight = update.numSamples / total;
    update.delta.forEach((value: number, i: number) => { weighted[i] += weight * value; });
    return { client_id: participant.clientId, num_samples: update.numSamples, aggregation_weight: weight, delta: update.delta };
  });
  const after = session.parameters.map((value, i) => value + weighted[i]);
  if (!after.every(Number.isFinite)) throw new Error('Invalid aggregated parameters');
  return { roundNumber: session.currentRound, evalMetrics: { federation_trace: {
    schema_version: 1, round_number: session.currentRound,
    parameter_order: session.config?.parameterNames ?? session.config?.parameterLayout ?? [...PROTOCOL.features, 'bias'],
    parameter_count: session.parameters.length,
    global_before: [...session.parameters], client_updates: clientUpdates, weighted_delta: weighted,
    global_after: after, total_train_samples: total, updates_privatized: false,
    parameter_bytes_per_vector: session.parameters.length * 8, transport: 'authenticated_http_clients', base_model_hash: digest(session.parameters),
  } } };
}
