/** Real HTTP guards and services, isolated records; no live database or accounts. */
import { Test } from '@nestjs/testing';
import { INestApplication, ValidationPipe } from '@nestjs/common';
import { PassportModule } from '@nestjs/passport';
import { JwtModule, JwtService } from '@nestjs/jwt';
import { ConfigService } from '@nestjs/config';
import { getRepositoryToken } from '@nestjs/typeorm';
import { createHash, randomUUID } from 'crypto';
import { JwtStrategy } from '../src/modules/auth/jwt.strategy';
import { User } from '../src/modules/users/entities/user.entity';
import { DatasetsController } from '../src/modules/datasets/datasets.controller';
import { DatasetsService } from '../src/modules/datasets/datasets.service';
import { ExperimentsController } from '../src/modules/experiments/experiments.controller';
import { ExperimentsService } from '../src/modules/experiments/experiments.service';
import { ModelsController } from '../src/modules/models/models.controller';
import { ModelsService } from '../src/modules/models/models.service';

jest.setTimeout(60000);
describe('Hospital boundaries over authenticated HTTP', () => {
  let app: INestApplication;
  let base: string;
  const aHospital = randomUUID(), bHospital = randomUUID();
  const users = [aHospital, bHospital, null].map(hospitalId => ({ id: randomUUID(), hospitalId,
    email: `${randomUUID()}@example.org`, role: 'researcher', isActive: true, passwordHash: randomUUID() }));
  const records = [aHospital, bHospital, null].map(hospitalId => ({ id: randomUUID(), hospitalId,
    filepath: `${randomUUID()}.csv`, fileSize: 100,
    status: 'valid', name: 'isolated research record', metrics: {}, finalMetrics: {}, validationResult: {} }));
  users.push({ id: randomUUID(), hospitalId: null, email: `${randomUUID()}@example.org`, role: 'admin', isActive: true, passwordHash: randomUUID() });
  const tokens: string[] = [];
  const repository = {
    update: jest.fn(async () => ({ affected: 0 })),
    findOne: jest.fn(async ({ where }: any) => records.find(row => row.id === where.id) ?? null),
    findAndCount: jest.fn(async ({ where }: any) => {
      const rows = records.filter(row => !where.hospitalId || row.hospitalId === where.hospitalId);
      return [rows, rows.length];
    }),
  };
  const config = new ConfigService({ JWT_SECRET: randomUUID() });
  beforeAll(async () => {
    const module = await Test.createTestingModule({
      imports: [PassportModule.register({ defaultStrategy: 'jwt' }), JwtModule.register({ secret: config.get('JWT_SECRET') })],
      controllers: [DatasetsController, ExperimentsController, ModelsController],
      providers: [JwtStrategy,
        { provide: ConfigService, useValue: config },
        { provide: getRepositoryToken(User), useValue: { findOne: async ({ where }: any) => users.find(u => u.id === where.id) } },
        { provide: DatasetsService, useValue: new DatasetsService(repository as any, config, {} as any) },
        { provide: ModelsService, useValue: new ModelsService(repository as any, {} as any, config, {} as any) },
        { provide: ExperimentsService, useValue: new ExperimentsService(repository as any,
          { find: async () => [{ privateRoundEvidence: true }] } as any, repository as any, config, {} as any, {} as any, {} as any) }],
    }).compile();
    const jwt = module.get(JwtService);
    users.forEach(user => tokens.push(jwt.sign({ sub: user.id,
      credentialVersion: createHash('sha256').update(user.passwordHash).digest('hex') })));
    app = module.createNestApplication(); app.setGlobalPrefix('api/v1');
    app.useGlobalPipes(new ValidationPipe({ whitelist: true, forbidNonWhitelisted: true, transform: true }));
    await app.listen(0, '127.0.0.1');
    base = `http://127.0.0.1:${app.getHttpServer().address().port}/api/v1`;
  });
  afterAll(async () => { await app?.close(); });
  const get = (path: string, index = 0) => fetch(`${base}${path}`, { headers: { Authorization: `Bearer ${tokens[index]}` } });
  it('returns only the authenticated hospital in dataset and model lists', async () => {
    for (const path of ['/datasets', '/models']) {
      const response = await get(path); expect(response.status).toBe(200);
      const result = await response.json(); expect(result.items.map((row: any) => row.id)).toEqual([records[0].id]);
    }
  });
  it('rejects direct cross-hospital and legacy record IDs on every research detail route', async () => {
    const paths = (id: string) => [`/datasets/${id}`, `/datasets/${id}/validation`, `/experiments/${id}`,
      `/experiments/${id}/metrics`, `/experiments/${id}/rounds`, `/models/${id}`];
    for (const path of paths(records[0].id)) expect((await get(path)).status).toBe(200);
    for (const record of records.slice(1)) for (const path of paths(record.id)) expect((await get(path)).status).toBe(404);
  });
  it('rejects unassigned researchers before processing uploads or model activation', async () => {
    expect((await get('/datasets', 2)).status).toBe(403);
    const upload = await fetch(`${base}/datasets`, { method: 'POST', headers: { Authorization: `Bearer ${tokens[2]}` } });
    expect(upload.status).toBe(403);
    const activate = await fetch(`${base}/models/${records[0].id}/activate`, { method: 'POST', headers: { Authorization: `Bearer ${tokens[0]}` } });
    expect(activate.status).toBe(403);
  });
  it('takes membership changes from the database rather than a stale token', async () => {
    users[0].hospitalId = bHospital;
    expect((await get(`/datasets/${records[0].id}`)).status).toBe(404);
    expect((await get(`/datasets/${records[1].id}`)).status).toBe(200);
    users[0].hospitalId = aHospital;
  });
  it('requires an administrator review reason before attempting activation', async () => {
    const response = await fetch(`${base}/models/${records[0].id}/activate`, { method: 'POST',
      headers: { Authorization: `Bearer ${tokens[3]}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ reason: 'short' }) });
    expect(response.status).toBe(400);
  });
});
