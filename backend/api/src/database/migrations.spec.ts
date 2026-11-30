import { PGlite } from '@electric-sql/pglite';
const { uuid_ossp } = require('@electric-sql/pglite/contrib/uuid_ossp');
import { QueryRunner, DataSource } from 'typeorm';
import { InitialSchema1795132800000 } from './migrations/1795132800000-InitialSchema';
import { LaunchPersistence1795219200000 } from './migrations/1795219200000-LaunchPersistence';
import { HospitalBoundaries1795996800000 } from './migrations/1795996800000-HospitalBoundaries';
import { NetworkFederation1795996801000 } from './migrations/1795996801000-NetworkFederation';
import { ReleasedModels1796083200000 } from './migrations/1796083200000-ReleasedModels';
import { AssessmentReports1796083201000 } from './migrations/1796083201000-AssessmentReports';
import { User } from '../modules/users/entities/user.entity';
import { Prediction } from '../modules/predictions/entities/prediction.entity';

describe('Fresh staging PostgreSQL schema', () => {
  let database: PGlite;
  let runner: QueryRunner;
  beforeAll(async () => {
    database = new PGlite({ extensions: { uuid_ossp } });
    await database.waitReady;
    runner = {
      query: async (sql: string, args?: unknown[]) => (await database.query(sql, args)).rows,
      hasTable: async (name: string) => (await database.query<{ present: boolean }>('SELECT to_regclass($1) IS NOT NULL AS present', [name])).rows[0].present,
    } as QueryRunner;
    await new InitialSchema1795132800000().up(runner);
    await new LaunchPersistence1795219200000().up(runner);
    await new HospitalBoundaries1795996800000().up(runner);
    await new NetworkFederation1795996801000().up(runner);
    await database.query(`INSERT INTO ml_models ("modelId", "modelVersion", "modelType", "trainingMethod", "featureColumns", "isActive") VALUES ('serving_before_release', 'v0', 'test', 'fedavg', '[]', true), ('candidate_before_release', 'v0', 'test', 'fedavg', '[]', false)`);
    await new ReleasedModels1796083200000().up(runner);
    await new AssessmentReports1796083201000().up(runner);
  }, 60000);
  afterAll(async () => { await database?.close(); });

  it('adds nullable report provenance fields without assuming old records have a cutoff', async () => {
    const result=await database.query<{column_name:string;is_nullable:string}>(`SELECT column_name,is_nullable FROM information_schema.columns WHERE table_name='predictions' AND column_name IN ('modelType','decisionThreshold','comparisonId') ORDER BY column_name`);
    expect(result.rows).toEqual([{column_name:'comparisonId',is_nullable:'YES'},{column_name:'decisionThreshold',is_nullable:'YES'},{column_name:'modelType',is_nullable:'YES'}]);
  });

  it('releases only the model that was already serving, and keeps new models unreleased', async () => {
    const rows = (await database.query<{ modelId: string; isReleased: boolean }>('SELECT "modelId", "isReleased" FROM ml_models ORDER BY "modelId"')).rows;
    expect(rows).toEqual([{ modelId: 'candidate_before_release', isReleased: false }, { modelId: 'serving_before_release', isReleased: true }]);
    await database.query(`INSERT INTO ml_models ("modelId", "modelVersion", "modelType", "trainingMethod", "featureColumns") VALUES ('trained_later', 'v1', 'test', 'fedprox', '[]')`);
    const later = (await database.query<{ isReleased: boolean }>(`SELECT "isReleased" FROM ml_models WHERE "modelId" = 'trained_later'`)).rows[0];
    expect(later.isReleased).toBe(false);
    await database.query(`DELETE FROM ml_models`);
  });

  it('round-trips binary model files and metadata', async () => {
    const bytes = Buffer.from([0, 1, 255, 10, 0]);
    await database.query(`INSERT INTO ml_models ("modelId", "modelVersion", "modelType", "trainingMethod", "featureColumns", "artifactBytes", "artifactMetadata") VALUES ('model_one', 'v1', 'test', 'centralized', '[]', $1, $2)`, [bytes, JSON.stringify({ model_id: 'model_one', status: 'ready' })]);
    const model = (await database.query<{ artifactBytes: Uint8Array; artifactMetadata: any }>('SELECT "artifactBytes", "artifactMetadata" FROM ml_models')).rows[0];
    expect(Buffer.from(model.artifactBytes)).toEqual(bytes);
    expect(model.artifactMetadata.model_id).toBe('model_one');
  });

  it('rejects initial migration over an existing workspace', async () => {
    await expect(new InitialSchema1795132800000().up(runner)).rejects.toThrow('empty database');
  });

  it('keeps legacy records unassigned and enforces valid hospital references', async () => {
    const model = (await database.query<{ hospitalId: string | null }>('SELECT "hospitalId" FROM ml_models LIMIT 1')).rows[0];
    expect(model.hospitalId).toBeNull();
    await expect(database.query(`UPDATE ml_models SET "hospitalId" = '00000000-0000-4000-8000-000000000001'`)).rejects.toThrow();
    const hospital = (await database.query<{ id: string }>(`INSERT INTO hospitals(name) VALUES ('Test institution') RETURNING id`)).rows[0];
    await database.query('UPDATE ml_models SET "hospitalId" = $1', [hospital.id]);
    await expect(database.query('DELETE FROM hospitals WHERE id = $1', [hospital.id])).rejects.toThrow();
  });

  it('builds valid PostgreSQL entity metadata for the hidden recovery hash', async () => {
    const source = new DataSource({ type: 'postgres', entities: [User, Prediction] });
    await (source as any).buildMetadatas();
    const column = source.getMetadata(User).findColumnWithPropertyName('recoveryCodeHash');
    expect(column?.type).toBe('varchar');
    expect(column?.isSelect).toBe(false);
  });
});
