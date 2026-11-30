import { CLINICAL_PROTOCOL } from './clinical-protocol';
import { aggregateRound } from './protocol';
import { validate } from 'class-validator';
import { plainToInstance } from 'class-transformer';
import { ClinicalPredictionDto } from '../predictions/dto/clinical-prediction.dto';

describe('Clinical research profile boundary', () => {
  it('weights all 19 parameters in the same shared coordinate system', () => {
    const session = { parameters: Array(19).fill(.1), currentRound: 1, config: CLINICAL_PROTOCOL,
      participants: [0, 1, 2, 3].map(clientId => ({ hospitalId: String(clientId), clientId })),
      updates: Object.fromEntries([0, 1, 2, 3].map(i => [String(i), { numSamples: (i + 1) * 10, delta: Array(19).fill(i / 10) }])) };
    const trace = aggregateRound(session).evalMetrics.federation_trace;
    expect(trace.parameter_order).toEqual(CLINICAL_PROTOCOL.parameterNames);
    expect(trace.global_after).toHaveLength(19);
    expect(trace.global_after[18]).toBeCloseTo(.3, 12);
    expect(trace.parameter_bytes_per_vector).toBe(152);
  });
  it('requires a complete numeric/categorical form and rejects unknown fields', async () => {
    const valid = { gender: 'Female', age: 45, hypertension: 0, heart_disease: 1, smoking_history: 'never', bmi: 28, HbA1c_level: 6, blood_glucose_level: 140 };
    expect(await validate(plainToInstance(ClinicalPredictionDto, valid))).toHaveLength(0);
    for (const invalid of [{...valid, HbA1c_level: undefined}, {...valid, gender:'invalid'}, {...valid, age: Infinity}, {...valid, hypertension:true}, {...valid, patientName:'private'}]) {
      expect((await validate(plainToInstance(ClinicalPredictionDto, invalid), { whitelist:true, forbidNonWhitelisted:true })).length).toBeGreaterThan(0);
    }
  });
});
