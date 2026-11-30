import { PredictionsService } from './predictions.service';
import { ConfigService } from '@nestjs/config';
import { CLINICAL_FEATURES } from '../federation/clinical-protocol';

describe('Assessment model selection', () => {
  let service: PredictionsService;
  const models = { getActive: jest.fn() };
  beforeEach(() => { service = new PredictionsService({} as any, new ConfigService(), {} as any, models as any); });
  afterEach(() => jest.restoreAllMocks());
  it('fails closed instead of silently loading the latest filesystem model', async () => {
    models.getActive.mockResolvedValue(null);
    const fetch = jest.spyOn(global, 'fetch');
    await expect(service.create({} as any, 'user')).rejects.toThrow('no active model');
    expect(fetch).not.toHaveBeenCalled();
  });
  it('prevents bypassing the active model with an arbitrary model identifier', async () => {
    models.getActive.mockResolvedValue({ modelId: 'approved', status: 'ready' });
    const fetch = jest.spyOn(global, 'fetch');
    await expect(service.create({ modelId: '../unregistered' } as any, 'user')).rejects.toThrow('current active model');
    expect(fetch).not.toHaveBeenCalled();
  });
  it('returns the active input schema without exposing model artifact bytes', async () => {
    models.getActive.mockResolvedValue({ modelId: 'clinical', modelVersion: 'v1', status: 'ready', featureColumns: CLINICAL_FEATURES, artifactBytes: 'private' });
    const result = await service.modelInfo();
    expect(result.inputProfile).toBe('clinical-demographic-v1');
    expect(result.featureColumns).toEqual(CLINICAL_FEATURES);
    expect(result).not.toHaveProperty('artifactBytes');
  });
  it('rejects stale PIMA forms when a clinical model becomes active', async () => {
    models.getActive.mockResolvedValue({ modelId: 'clinical', status: 'ready', featureColumns: CLINICAL_FEATURES });
    const fetch = jest.spyOn(global, 'fetch');
    await expect(service.create({} as any, 'user')).rejects.toThrow('different input profile');
    expect(fetch).not.toHaveBeenCalled();
  });

  it('rejects a stale batch model before transmitting rows to ML', async () => {
    models.getActive.mockResolvedValue({ modelId: 'approved', status: 'ready', featureColumns: CLINICAL_FEATURES });
    const fetch = jest.spyOn(global, 'fetch');
    await expect(service.evaluateBatch({ originalname: 'demo.csv', buffer: Buffer.from('test') } as any, 'old-version', 'user'))
      .rejects.toThrow('active model changed');
    expect(fetch).not.toHaveBeenCalled();
  });

  it('rejects unsupported batch files before loading any active model', async () => {
    const fetch = jest.spyOn(global, 'fetch');
    await expect(service.evaluateBatch({ originalname: 'demo.exe', buffer: Buffer.from('test') } as any, 'approved', 'user'))
      .rejects.toThrow('CSV or CSV-only ZIP');
    expect(fetch).not.toHaveBeenCalled();
  });
});
