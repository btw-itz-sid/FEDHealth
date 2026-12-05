import { mkdtemp, readFile, rm, mkdir, writeFile } from 'fs/promises';
import { tmpdir } from 'os';
import { join } from 'path';
import { ConfigService } from '@nestjs/config';
import { PGlite } from '@electric-sql/pglite';
import { DataSource, QueryResult } from 'typeorm';
import { ModelsService } from '../modules/models/models.service';
import { DatasetsService } from '../modules/datasets/datasets.service';
import { Dataset, DatasetStatus } from '../modules/datasets/entities/dataset.entity';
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
  it('keeps saved CSV bytes when validation updates the dataset metadata', async () => {
    const database = new PGlite();
    const mockValidation = jest.spyOn(global, 'fetch').mockResolvedValue(new Response(JSON.stringify({
      is_valid: true, stats: { num_rows: 2, num_columns: 2, class_balance: 0 },
    })));
    try {
      await database.exec(`
        CREATE TYPE datasets_status_enum AS ENUM ('pending', 'validating', 'valid', 'invalid');
        CREATE TABLE datasets (
          id uuid PRIMARY KEY, "hospitalId" uuid, name varchar, description varchar,
          filename varchar, filepath varchar, "csvBytes" bytea, "fileSize" integer, "uploadedBy" uuid,
          status datasets_status_enum DEFAULT 'pending', "validationResult" jsonb, "numRows" integer,
          "numColumns" integer, "classDistribution" jsonb, "classBalance" float8, fingerprint varchar,
          "createdAt" timestamp DEFAULT now(), "updatedAt" timestamp DEFAULT now()
        );
      `);
      class TestDataSource extends DataSource { buildEntityMetadata() { return this.buildMetadatas(); } }
      const source = new TestDataSource({ type: 'postgres', entities: [Dataset] });
      await source.buildEntityMetadata();
      const runner = source.createQueryRunner();
      async function query(sql: string, params: unknown[] | undefined, structured: true): Promise<QueryResult>;
      async function query(sql: string, params?: unknown[]): Promise<unknown[]>;
      async function query(sql: string, params?: unknown[], structured?: true) {
        const { rows, affectedRows } = await database.query(sql, params);
        if (!structured) return rows;
        const result = new QueryResult();
        result.records = result.raw = rows;
        result.affected = affectedRows;
        return result;
      }
      runner.query = query;
      const repository = source.createEntityManager(runner).getRepository(Dataset);
      const service = new DatasetsService(repository, new ConfigService({ ARTIFACT_STORAGE: 'database' }), { log: jest.fn() } as any);
      const id = '11111111-1111-4111-8111-111111111111';
      const bytes = Buffer.from('Glucose,Outcome\n100,0\n150,0\n');
      const filepath = join(process.env.DATASET_UPLOAD_DIR!, 'demo.csv');
      await mkdir(process.env.DATASET_UPLOAD_DIR!);
      await writeFile(filepath, bytes);
      await database.query('INSERT INTO datasets (id, name, filepath, "csvBytes", "fileSize") VALUES ($1, $2, $3, $4, $5)',
        [id, 'Demo CSV', filepath, new Uint8Array(bytes), bytes.length]);

      await service['validateDatasetAsync'](id);

      const { rows } = await database.query('SELECT status, "classBalance", "csvBytes" FROM datasets WHERE id = $1', [id]);
      expect(rows).toEqual([{ status: 'valid', classBalance: 0, csvBytes: new Uint8Array(bytes) }]);
    } finally {
      mockValidation.mockRestore();
      await database.close();
    }
  }, 30000); // Cold PGlite/WASM startup exceeds Jest's 5s default on Windows.
  it('rejects path traversal and mismatched model metadata', async () => {
    expect(() => modelDirectory('../outside')).toThrow('Invalid model');
    const path = modelDirectory('test_model'); await mkdir(path, { recursive: true });
    await writeFile(join(path, 'pipeline.joblib'), 'test-only');
    await writeFile(join(path, 'metadata.json'), JSON.stringify({ model_id: 'different', status: 'ready' }));
    await expect(readModelArtifacts('test_model')).rejects.toThrow('does not match');
  });
});
