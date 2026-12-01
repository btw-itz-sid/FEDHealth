import { ExperimentsService } from './experiments.service';
import { PartitionType, TrainingMethod } from './entities/experiment.entity';
import { DatasetStatus } from '../datasets/entities/dataset.entity';

describe('Experiment optimization routing', () => {
  const datasetRepository = { findOne: jest.fn() };
  const config = { get: (_key: string, fallback: string) => fallback };
  const service = new ExperimentsService({} as any, {} as any,
    datasetRepository as any, config as any, {} as any, {} as any, {} as any);

  it('passes automatic selection to the centralized prediction route', () => {
    const request = (service as any).buildTrainingRequest({
      trainingMethod: TrainingMethod.CENTRALIZED, configSnapshot: { optimizeModel: true },
    }, 'diabetes.csv');
    expect(request.endpoint).toBe('/api/v1/ml/train/centralized');
    expect(request.body.optimize).toBe(true);
  });

  it('keeps existing federated benchmarks on the fixed protocol by default', () => {
    const request = (service as any).buildTrainingRequest({
      trainingMethod: TrainingMethod.FEDAVG, configSnapshot: null,
    }, 'diabetes.csv');
    expect(request.endpoint).toBe('/api/v1/ml/train/federated');
    expect(request.body.optimize).toBe(false);
    expect(request.body).toEqual(expect.objectContaining({ training_method: 'fedavg', proximal_mu: 0, model_family: 'logistic', tune_threshold: false }));
    expect(request.body).not.toHaveProperty('hidden_units');
    expect(request.body).not.toHaveProperty('dirichlet_alpha');
  });

  it('sends FedProx, the federated network and the heterogeneity level to ML', () => {
    const request = (service as any).buildTrainingRequest({
      trainingMethod: TrainingMethod.FEDAVG, partitionType: PartitionType.NON_IID,
      configSnapshot: { proximalMu: 0.1, modelFamily: 'mlp', hiddenUnits: 8, dirichletAlpha: 0.1, tuneThreshold: true },
    }, 'diabetes.csv');
    expect(request.body).toEqual(expect.objectContaining({ training_method: 'fedprox', proximal_mu: 0.1,
      model_family: 'mlp', hidden_units: 8, dirichlet_alpha: 0.1, tune_threshold: true, partition_type: 'non_iid' }));
  });

  it('never applies a proximal term to local-only training', () => {
    const request = (service as any).buildTrainingRequest({
      trainingMethod: TrainingMethod.LOCAL_ONLY, configSnapshot: { proximalMu: 0.1 },
    }, 'diabetes.csv');
    expect(request.body).toEqual(expect.objectContaining({ training_method: 'local_only', proximal_mu: 0 }));
  });

  it('rejects unsupported algorithm combinations before a job is queued', async () => {
    datasetRepository.findOne.mockResolvedValue({ status: DatasetStatus.VALID });
    const base = { datasetId: 'dataset', name: 'invalid', partitionType: PartitionType.IID };
    const invalid: [Record<string, unknown>, string][] = [
      [{ trainingMethod: TrainingMethod.LOCAL_ONLY, proximalMu: 0.1 }, 'require federated training'],
      [{ trainingMethod: TrainingMethod.CENTRALIZED, partitionType: PartitionType.NONE, modelFamily: 'mlp' }, 'require federated training'],
      [{ trainingMethod: TrainingMethod.FEDAVG, modelFamily: 'mlp', differentialPrivacy: true }, 'cannot be combined'],
      [{ trainingMethod: TrainingMethod.FEDAVG, tuneThreshold: true, optimizeModel: true }, 'cannot be combined'],
      [{ trainingMethod: TrainingMethod.FEDAVG, hiddenUnits: 8 }, 'Hidden units apply only'],
      [{ trainingMethod: TrainingMethod.FEDAVG, dirichletAlpha: 0.1 }, 'only to Non-IID'],
    ];
    for (const [options, message] of invalid) {
      await expect(service.create({ ...base, ...options } as any, 'user')).rejects.toThrow(message);
    }
  });

  it('rejects tuning local-only experiments before a job is queued', async () => {
    datasetRepository.findOne.mockResolvedValue({ status: DatasetStatus.VALID });
    await expect(service.create({ datasetId: 'dataset', name: 'invalid',
      trainingMethod: TrainingMethod.LOCAL_ONLY, partitionType: PartitionType.IID,
      optimizeModel: true }, 'user')).rejects.toThrow('Automatic tuning requires');
  });

  it('rejects assigning one dataset to multiple hospitals', async () => {
    await expect(service.create({ datasetId: 'a', name: 'invalid', trainingMethod: TrainingMethod.FEDAVG,
      hospitalDatasetIds: ['a', 'a', 'c', 'd'], numClients: 4, partitionType: PartitionType.IID }, 'user'))
      .rejects.toThrow('four distinct datasets');
  });

  it('does not silently repartition separate hospital data', async () => {
    await expect(service.create({ datasetId: 'a', name: 'invalid', trainingMethod: TrainingMethod.FEDAVG,
      hospitalDatasetIds: ['a', 'b', 'c', 'd'], numClients: 4, partitionType: PartitionType.NON_IID }, 'user'))
      .rejects.toThrow('without repartitioning');
  });

  it('passes the four hospital sources in assignment order to ML', () => {
    const request = (service as any).buildTrainingRequest({ trainingMethod: TrainingMethod.FEDAVG,
      configSnapshot: { hospitalDatasetIds: ['a', 'b', 'c', 'd'] } }, 'a.csv',
      ['a','b','c','d'].map(letter => ({ path: `${letter}.csv`, name: `Hospital ${letter}` })));
    expect(request.body.hospital_dataset_paths).toEqual(['a.csv','b.csv','c.csv','d.csv']);
    expect(request.body.hospital_names).toHaveLength(4);
  });
});
