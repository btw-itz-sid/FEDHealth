import { PredictionsService } from './predictions.service';
import { ConfigService } from '@nestjs/config';
import { CLINICAL_FEATURES } from '../federation/clinical-protocol';

describe('Assessment model selection', () => {
  let service: PredictionsService;
  const models = { getActive: jest.fn(), findReleased: jest.fn() };
  const predictions = { create: jest.fn((row) => row), save: jest.fn(async (row) => ({ id: 'saved', ...row })) };
  const audit = { log: jest.fn() };
  const mlAnswer = (modelId: string) => ({ ok: true, json: async () => ({ model_id: modelId, model_version: `${modelId}-v1`,
    training_method: 'fedprox', prediction: 1, probability: 0.71, risk_level: 'High', disclaimer: 'Research estimate only' }) }) as Response;
  const pima = { Pregnancies: 1, Glucose: 120, BloodPressure: 70, SkinThickness: 20, Insulin: 80, BMI: 28, DiabetesPedigreeFunction: 0.4, Age: 33 };
  beforeEach(() => {
    jest.clearAllMocks();
    models.findReleased.mockResolvedValue([]);
    service = new PredictionsService(predictions as any, new ConfigService(), audit as any, models as any);
  });
  afterEach(() => jest.restoreAllMocks());
  it('fails closed instead of silently loading the latest filesystem model', async () => {
    models.getActive.mockResolvedValue(null);
    const fetch = jest.spyOn(global, 'fetch');
    await expect(service.create({} as any, 'user')).rejects.toThrow('no active model');
    expect(fetch).not.toHaveBeenCalled();
  });
  it('rejects a model that an administrator has not released', async () => {
    models.getActive.mockResolvedValue({ modelId: 'approved', status: 'ready' });
    models.findReleased.mockResolvedValue([{ modelId: 'approved', status: 'ready' }]);
    const fetch = jest.spyOn(global, 'fetch');
    for (const modelId of ['../unregistered', 'trained_but_unreleased']) {
      await expect(service.create({ modelId } as any, 'user')).rejects.toThrow('not released for assessments');
    }
    expect(fetch).not.toHaveBeenCalled();
    expect(predictions.save).not.toHaveBeenCalled();
  });
  it('serves the released model a person chose and records that model with the result', async () => {
    models.getActive.mockResolvedValue({ modelId: 'default_fedavg', status: 'ready' });
    models.findReleased.mockResolvedValue([{ modelId: 'default_fedavg', status: 'ready' }, { modelId: 'fedprox_candidate', status: 'ready' }]);
    const fetch = jest.spyOn(global, 'fetch').mockResolvedValue(mlAnswer('fedprox_candidate'));
    const saved = await service.create({ ...pima, modelId: 'fedprox_candidate' } as any, 'user');
    expect(JSON.parse(fetch.mock.calls[0][1]!.body as string).model_id).toBe('fedprox_candidate');
    expect(saved).toEqual(expect.objectContaining({ modelId: 'fedprox_candidate', modelVersion: 'fedprox_candidate-v1', userId: 'user' }));
    expect(saved.inputFeatures).toEqual(pima);
  });
  it('uses the default model when no model is chosen', async () => {
    models.getActive.mockResolvedValue({ modelId: 'default_fedavg', status: 'ready' });
    const fetch = jest.spyOn(global, 'fetch').mockResolvedValue(mlAnswer('default_fedavg'));
    await service.create({ ...pima } as any, 'user');
    expect(JSON.parse(fetch.mock.calls[0][1]!.body as string).model_id).toBe('default_fedavg');
    expect(models.findReleased).not.toHaveBeenCalled();
  });
  it('does not save a result that came from a different model than the one chosen', async () => {
    models.getActive.mockResolvedValue({ modelId: 'default_fedavg', status: 'ready' });
    jest.spyOn(global, 'fetch').mockResolvedValue(mlAnswer('some_other_model'));
    await expect(service.create({ ...pima } as any, 'user')).rejects.toThrow('not produced by the chosen model');
    expect(predictions.save).not.toHaveBeenCalled();
  });
  it('rejects a released clinical model on the PIMA form, and a PIMA model on the clinical form', async () => {
    models.getActive.mockResolvedValue({ modelId: 'default_fedavg', status: 'ready' });
    models.findReleased.mockResolvedValue([{ modelId: 'clinical_nn', status: 'ready', featureColumns: CLINICAL_FEATURES }]);
    const fetch = jest.spyOn(global, 'fetch');
    await expect(service.create({ ...pima, modelId: 'clinical_nn' } as any, 'user')).rejects.toThrow('different input profile');
    await expect(service.createClinical({} as any, 'user')).rejects.toThrow('different input profile');
    expect(fetch).not.toHaveBeenCalled();
  });
  it('lists released models with their input profile and summary scores, without artifact bytes', async () => {
    const active = { modelId: 'clinical', modelVersion: 'v1', status: 'ready', isActive: true, featureColumns: CLINICAL_FEATURES,
      artifactBytes: 'private', metrics: { accuracy: 0.95, recall: 0.7, f1_score: 0.75, global_model: { weights: [1, 2] } } };
    models.getActive.mockResolvedValue(active);
    models.findReleased.mockResolvedValue([active,
      { modelId: 'pima_nn', modelVersion: 'v2', status: 'ready', trainingMethod: 'fedavg', modelType: 'federated_mlp', metrics: { recall: 0.8 } },
      { modelId: 'unknown_profile', status: 'ready', featureColumns: ['x'] }]);
    const result = await service.modelInfo();
    expect(result.inputProfile).toBe('clinical-demographic-v1');
    expect(result.featureColumns).toEqual(CLINICAL_FEATURES);
    expect(result.models.map(model => [model.modelId, model.inputProfile, model.isDefault])).toEqual([
      ['clinical', 'clinical-demographic-v1', true], ['pima_nn', 'pima-v1', false]]);
    expect(result.models[1].metrics.recall).toBe(0.8);
    expect(JSON.stringify(result)).not.toMatch(/artifactBytes|private|weights/);
  });
  it('rejects stale PIMA forms when a clinical model becomes active', async () => {
    models.getActive.mockResolvedValue({ modelId: 'clinical', status: 'ready', featureColumns: CLINICAL_FEATURES });
    const fetch = jest.spyOn(global, 'fetch');
    await expect(service.create({} as any, 'user')).rejects.toThrow('different input profile');
    expect(fetch).not.toHaveBeenCalled();
  });

  it('rejects an unreleased batch model before transmitting rows to ML', async () => {
    models.getActive.mockResolvedValue({ modelId: 'approved', status: 'ready', featureColumns: CLINICAL_FEATURES });
    const fetch = jest.spyOn(global, 'fetch');
    await expect(service.evaluateBatch({ originalname: 'demo.csv', buffer: Buffer.from('test') } as any, 'old-version', 'user'))
      .rejects.toThrow('not released for assessments');
    await expect(service.evaluateBatch({ originalname: 'demo.csv', buffer: Buffer.from('test') } as any, undefined as any, 'user'))
      .rejects.toThrow('Choose a released model');
    expect(fetch).not.toHaveBeenCalled();
  });

  it('rejects unsupported batch files before loading any active model', async () => {
    const fetch = jest.spyOn(global, 'fetch');
    await expect(service.evaluateBatch({ originalname: 'demo.exe', buffer: Buffer.from('test') } as any, 'approved', 'user'))
      .rejects.toThrow('CSV or CSV-only ZIP');
    expect(fetch).not.toHaveBeenCalled();
  });

  it('compares released models using identical validated features and owned comparison records', async () => {
    models.getActive.mockResolvedValue({modelId:'default_lr',modelVersion:'default_lr-v1',status:'ready'});
    models.findReleased.mockResolvedValue([{modelId:'other_lr',modelVersion:'other_lr-v1',status:'ready'}]);
    const fetch=jest.spyOn(global,'fetch').mockImplementation(async(_url,options)=>mlAnswer(JSON.parse(options!.body as string).model_id));
    const result=await service.compare({inputProfile:'pima-v1',features:pima,modelIds:['default_lr','other_lr']},'owner');
    expect(result.results).toHaveLength(2);
    expect(result.agreement).toBe(true);
    expect(predictions.save.mock.calls.every(([row])=>row.userId==='owner'&&row.comparisonId===result.comparisonId)).toBe(true);
    expect(fetch.mock.calls.map(([,options])=>{const {model_id,...features}=JSON.parse(options!.body as string);return features;})).toEqual([pima,pima]);
  });

  it('rejects malformed features, duplicate choices and cross-profile comparisons before inference', async () => {
    models.getActive.mockResolvedValue({modelId:'default_lr',status:'ready'});
    models.findReleased.mockResolvedValue([{modelId:'clinical_nn',status:'ready',featureColumns:CLINICAL_FEATURES}]);
    const fetch=jest.spyOn(global,'fetch');
    await expect(service.compare({inputProfile:'pima-v1',features:pima,modelIds:['default_lr','default_lr']},'owner')).rejects.toThrow('2-4');
    await expect(service.compare({inputProfile:'pima-v1',features:{...pima,unknown:1},modelIds:['default_lr','clinical_nn']},'owner')).rejects.toThrow('eight valid');
    await expect(service.compare({inputProfile:'pima-v1',features:pima,modelIds:['default_lr','clinical_nn']},'owner')).rejects.toThrow('same input profile');
    expect(fetch).not.toHaveBeenCalled();expect(predictions.save).not.toHaveBeenCalled();
  });

  it('does not claim agreement when only one model succeeds', async () => {
    models.getActive.mockResolvedValue({modelId:'default_lr',status:'ready'});
    models.findReleased.mockResolvedValue([{modelId:'unavailable_lr',status:'ready'}]);
    jest.spyOn(global,'fetch').mockImplementation(async(_url,options)=>JSON.parse(options!.body as string).model_id==='default_lr'?mlAnswer('default_lr'):new Response('',{status:503}));
    const result=await service.compare({inputProfile:'pima-v1',features:pima,modelIds:['default_lr','unavailable_lr']},'owner');
    expect(result.agreement).toBeNull();
    expect(result.results.filter(row=>row.error)).toHaveLength(1);
    expect(predictions.save).toHaveBeenCalledTimes(1);
  });
});
