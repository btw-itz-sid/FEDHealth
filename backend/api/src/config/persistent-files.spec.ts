import { mkdtemp, readFile, rm, mkdir, writeFile } from 'fs/promises';
import { tmpdir } from 'os';
import { join } from 'path';
import { ConfigService } from '@nestjs/config';
import { ModelsService } from '../modules/models/models.service';
import { DatasetsService } from '../modules/datasets/datasets.service';
import { DatasetStatus } from '../modules/datasets/entities/dataset.entity';
import { readModelArtifacts, modelDirectory } from './persistent-files';

describe('Restore persistent research files after a restart', () => {
  let directory: string;
  let previous: NodeJS.ProcessEnv;
  beforeEach(async () => {
    directory = await mkdtemp(join(tmpdir(), 'fedhealth-restore-'));
    previous = { ...process.env };
    process.env.MODEL_ARTIFACT_DIR = join(directory, 'models');
    process.env.DATASET_UPLOAD_DIR = join(directory, 'uploads');
  });
  afterEach(async () => { process.env = previous; await rm(directory, { recursive: true, force: true }); });
  function stored(rows: any[]) {
    const query: any = { getMany: jest.fn(async () => rows) };
    query.addSelect = jest.fn(() => query); query.where = jest.fn(() => query);
    return { createQueryBuilder: () => query, update: jest.fn() };
  }
  it('restores model bytes and metadata into an empty filesystem', async () => {
    const bytes = Buffer.from([0, 255, 40]);
    const metadata = { model_id: 'restored_model', status: 'ready' };
    const repository = stored([{ modelId: metadata.model_id, artifactBytes: bytes, artifactMetadata: metadata }]);
    const service = new ModelsService(repository as any, {} as any, new ConfigService({ ARTIFACT_STORAGE: 'database' }), {} as any);
    await service.onModuleInit();
    expect(await readModelArtifacts(metadata.model_id)).toEqual({ bytes, metadata });
  });
  it('restores CSV contents and replaces the old machine-specific filepath', async () => {
    const bytes = Buffer.from('Glucose,Outcome\n100,0\n');
    const repository = stored([{ id: 'dataset-one', csvBytes: bytes, status: DatasetStatus.VALID }]);
    const service = new DatasetsService(repository as any, new ConfigService({ ARTIFACT_STORAGE: 'database' }), {} as any);
    await service.onModuleInit();
    const filepath = join(process.env.DATASET_UPLOAD_DIR!, 'dataset-one.csv');
    expect(await readFile(filepath)).toEqual(bytes);
    expect(repository.update).toHaveBeenCalledWith('dataset-one', { filepath });
  });
  it('recreates a missing CSV from saved bytes when training requests it', async () => {
    const csvBytes = Buffer.from('Glucose,Outcome\n100,0\n');
    const dataset = { id: 'dataset-one', name: 'Demo CSV', filepath: '/previous/upload.csv', fileSize: csvBytes.length };
    const query = { addSelect: jest.fn().mockReturnThis(), where: jest.fn().mockReturnThis(), getOne: jest.fn().mockResolvedValue({ csvBytes }) };
    const repository = { createQueryBuilder: jest.fn(() => query) };
    const service = new DatasetsService(repository as any, new ConfigService({ ARTIFACT_STORAGE: 'database' }), {} as any);

    await expect(Promise.all([service.ensureTrainingFile(dataset as any), service.ensureTrainingFile(dataset as any)]))
      .resolves.toEqual(['upload.csv', 'upload.csv']);
    expect(query.where).toHaveBeenCalledWith('dataset.id = :id', { id: dataset.id });
    expect(await readFile(join(process.env.DATASET_UPLOAD_DIR!, 'upload.csv'))).toEqual(csvBytes);
    query.getOne.mockClear();
    await expect(service.ensureTrainingFile(dataset as any)).resolves.toBe('upload.csv');
    expect(query.getOne).not.toHaveBeenCalled();
  });
  it('lists the availability of a persisted CSV and a legacy record with missing contents', async () => {
    const datasets = [
      { id: 'saved', name: 'Saved CSV', filepath: '/previous/saved.csv', fileSize: 20 },
      { id: 'missing', name: 'Missing CSV', filepath: '/previous/missing.csv', fileSize: 20 },
    ];
    const query = {
      select: jest.fn().mockReturnThis(), where: jest.fn().mockReturnThis(), andWhere: jest.fn().mockReturnThis(),
      getRawMany: jest.fn().mockResolvedValue([{ id: 'saved' }]), addSelect: jest.fn().mockReturnThis(),
      getOne: jest.fn().mockResolvedValue({ csvBytes: null }),
    };
    const repository = { findAndCount: jest.fn().mockResolvedValue([datasets, 2]), createQueryBuilder: jest.fn(() => query) };
    const service = new DatasetsService(repository as any, new ConfigService({ ARTIFACT_STORAGE: 'database' }), {} as any);

    const result = await service.findAll({});
    expect(result.items).toEqual([
      { id: 'saved', name: 'Saved CSV', fileSize: 20, fileAvailable: true },
      { id: 'missing', name: 'Missing CSV', fileSize: 20, fileAvailable: false },
    ]);
    await expect(service.ensureTrainingFile(datasets[1] as any)).rejects.toThrow('Upload the original CSV');
  });
  it('rejects path traversal and mismatched model metadata', async () => {
    expect(() => modelDirectory('../outside')).toThrow('Invalid model');
    const path = modelDirectory('test_model'); await mkdir(path, { recursive: true });
    await writeFile(join(path, 'pipeline.joblib'), 'test-only');
    await writeFile(join(path, 'metadata.json'), JSON.stringify({ model_id: 'different', status: 'ready' }));
    await expect(readModelArtifacts('test_model')).rejects.toThrow('does not match');
  });
});
