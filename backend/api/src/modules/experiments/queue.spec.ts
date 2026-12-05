import { ConfigService } from '@nestjs/config';
import { ExperimentsService } from './experiments.service';
import { ExperimentStatus, TrainingMethod } from './entities/experiment.entity';
import { DatasetStatus } from '../datasets/entities/dataset.entity';

describe('Persistent training queue', () => {
  let service: ExperimentsService;
  const repository = { findOne: jest.fn(), update: jest.fn(), save: jest.fn() };
  const datasets = { findOne: jest.fn() };
  const storage = { ensureTrainingFile: jest.fn() };
  const audit = { log: jest.fn() };
  beforeEach(() => {
    jest.useFakeTimers(); jest.clearAllMocks();
    service = new ExperimentsService(repository as any, {} as any, datasets as any, new ConfigService(), audit as any, {} as any, storage as any);
  });
  afterEach(() => { service.onModuleDestroy(); jest.useRealTimers(); });
  it('marks interrupted running jobs failed on startup', async () => {
    await service.onModuleInit();
    expect(repository.update).toHaveBeenCalledWith({ status: ExperimentStatus.RUNNING }, expect.objectContaining({ status: ExperimentStatus.FAILED }));
  });
  it('does not claim that cancelling a running job stops ML computation', async () => {
    repository.findOne.mockResolvedValue({ createdBy: 'owner', status: ExperimentStatus.RUNNING });
    await expect(service.cancel('id', 'owner')).rejects.toThrow('Only queued');
    expect(repository.update).not.toHaveBeenCalled();
  });
  it('rejects cancelling another researcher run', async () => {
    repository.findOne.mockResolvedValue({ createdBy: 'owner', status: ExperimentStatus.QUEUED });
    await expect(service.cancel('id', 'other')).rejects.toThrow('Only the creator');
  });
  it('handles a queued job starting at the same time as cancellation', async () => {
    repository.findOne.mockResolvedValue({ createdBy: 'owner', status: ExperimentStatus.QUEUED });
    repository.update.mockResolvedValue({ affected: 0 });
    await expect(service.cancel('id', 'owner')).rejects.toThrow('already started');
    expect(audit.log).not.toHaveBeenCalled();
  });
  it('resolves all four saved CSVs before asking the ML service to train', async () => {
    const ids = ['a', 'b', 'c', 'd'];
    const sources = ids.map(id => ({ id, name: `Hospital ${id}`, status: DatasetStatus.VALID }));
    repository.findOne.mockResolvedValue({ id: 'run', datasetId: 'a', status: ExperimentStatus.QUEUED,
      trainingMethod: TrainingMethod.FEDAVG, configSnapshot: { hospitalDatasetIds: ids } });
    repository.update.mockResolvedValue({ affected: 1 });
    datasets.findOne.mockImplementation(async ({ where }) => sources.find(source => source.id === where.id));
    storage.ensureTrainingFile.mockImplementation(async source => `${source.id}.csv`);
    const request = jest.spyOn(global, 'fetch').mockResolvedValue(new Response('Stopped after checking the request', { status: 400 }));
    try {
      await service['processQueue']();
      expect(storage.ensureTrainingFile.mock.calls.map(([source]) => source.id)).toEqual(ids);
      const body = JSON.parse(String(request.mock.calls[0][1]?.body));
      expect(body.dataset_path).toBe('a.csv');
      expect(body.hospital_dataset_paths).toEqual(ids.map(id => `${id}.csv`));
    } finally {
      request.mockRestore();
    }
  });
});
