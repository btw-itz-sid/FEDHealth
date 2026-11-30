/** Four independent Python clients -> actual HTTP controllers -> FedAvg service.
 * Local tests use an isolated transactional record store. CI additionally uses
 * PostgreSQL to exercise the real SELECT FOR UPDATE and migration schema.
 */
import { Test } from '@nestjs/testing';
import { INestApplication, ValidationPipe } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { JwtModule, JwtService } from '@nestjs/jwt';
import { PassportModule } from '@nestjs/passport';
import { getRepositoryToken } from '@nestjs/typeorm';
import { DataSource } from 'typeorm';
import { createHash, randomUUID } from 'crypto';
import { mkdtemp, rm, writeFile } from 'fs/promises';
import { existsSync } from 'fs';
import { tmpdir } from 'os';
import { join, resolve } from 'path';
import { spawn } from 'child_process';
import { FederationController, FederationClientController } from '../src/modules/federation/federation.controller';
import { FederationService } from '../src/modules/federation/federation.service';
import { FederationSession } from '../src/modules/federation/entities/federation-session.entity';
import { Hospital } from '../src/modules/users/entities/hospital.entity';
import { User } from '../src/modules/users/entities/user.entity';
import { ModelsService } from '../src/modules/models/models.service';
import { JwtStrategy } from '../src/modules/auth/jwt.strategy';
import { PROTOCOL, digest } from '../src/modules/federation/protocol';
import { CLINICAL_PROTOCOL } from '../src/modules/federation/clinical-protocol';

jest.setTimeout(180000);
describe('Independent hospital client protocol', () => {
  let app: INestApplication, base: string, origin: string, directory: string, database: any;
  let realDatabase: DataSource | undefined;
  const records = new Map<string, FederationSession>();
  const hospitals = Array.from({ length: 4 }, (_, i) => ({ id: randomUUID(), name: `Isolated hospital ${i + 1}` }));
  const users = ['admin', 'researcher', 'researcher'].map((role, i) => ({ id: randomUUID(), email: `${i}@example.org`, role,
    hospitalId: i === 1 ? hospitals[0].id : i === 2 ? randomUUID() : null, passwordHash: randomUUID(), isActive: true }));
  const tokens: string[] = [];
  let tail = Promise.resolve();
  const repository = {
    create: (value: any) => Object.assign(new FederationSession(), value, { id: randomUUID(), createdAt: new Date() }),
    save: async (value: FederationSession) => { records.set(value.id, structuredClone(value)); return value; },
    createQueryBuilder: () => {
      let id: string, scope: string;
      const query: any = {
        addSelect: () => query, setLock: () => query, orderBy: () => query, take: () => query,
        where: (_sql: string, args: any) => { id = args.id; scope = args.hospitalId; return query; },
        getOne: async () => records.has(id) ? structuredClone(records.get(id)) : null,
        getMany: async () => [...records.values()].filter(s => !scope || s.participants.some(p => p.hospitalId === scope)),
      }; return query;
    },
  };
  beforeAll(async () => {
    directory = await mkdtemp(join(tmpdir(), 'fedhealth-client-test-'));
    const testUrl = process.env.FEDERATION_TEST_DATABASE_URL;
    if (testUrl) {
      const parsed = new URL(testUrl);
      if (parsed.pathname !== '/fedhealth_test' || !['localhost', '127.0.0.1'].includes(parsed.hostname)) throw new Error('Federation tests require an isolated loopback fedhealth_test database');
      realDatabase = new DataSource({ type: 'postgres', url: testUrl, ssl: false, synchronize: false,
        entities: [resolve(__dirname, '../src/modules/**/entities/*.entity.ts')],
        migrations: [resolve(__dirname, '../src/database/migrations/*.ts')], migrationsRun: true });
      await realDatabase.initialize(); database = realDatabase;
      await database.getRepository(Hospital).save(hospitals);
      for (const user of users) await database.query(`INSERT INTO users(id,email,"passwordHash","firstName","lastName",role) VALUES ($1,$2,$3,'Test','Operator',$4)`, [user.id, user.email, user.passwordHash, user.role]);
    } else {
      database = {
        getRepository: (entity: any) => entity === Hospital ? { findOne: async ({ where }: any) => hospitals.find(h => h.id === where.id) } : repository,
        transaction: async (work: any) => {
          let release!: () => void; const previous = tail; tail = new Promise(resolve => { release = resolve; }); await previous;
          const snapshot = structuredClone(records);
          try { return await work({ getRepository: () => repository, save: async (entity: any, value: any) => entity === FederationSession ? repository.save(value) : value }); }
          catch (error) { records.clear(); snapshot.forEach((value, key) => records.set(key, value)); throw error; }
          finally { release(); }
        },
      };
    }
    const config = new ConfigService({ JWT_SECRET: randomUUID() });
    const module = await Test.createTestingModule({
      imports: [PassportModule.register({ defaultStrategy: 'jwt' }), JwtModule.register({ secret: config.get('JWT_SECRET') })],
      controllers: [FederationController, FederationClientController], providers: [FederationService, JwtStrategy,
        { provide: DataSource, useValue: database }, { provide: ConfigService, useValue: config },
        { provide: ModelsService, useValue: {} },
        { provide: getRepositoryToken(User), useValue: { findOne: async ({ where }: any) => users.find(u => u.id === where.id) } }],
    }).compile();
    const jwt = module.get(JwtService);
    users.forEach(user => tokens.push(jwt.sign({ sub: user.id, credentialVersion: createHash('sha256').update(user.passwordHash).digest('hex') })));
    app = module.createNestApplication(); app.setGlobalPrefix('api/v1');
    app.useGlobalPipes(new ValidationPipe({ whitelist: true, forbidNonWhitelisted: true, transform: true }));
    await app.listen(0, '127.0.0.1'); origin = `http://127.0.0.1:${app.getHttpServer().address().port}`; base = `${origin}/api/v1`;
  });
  afterAll(async () => { await app?.close(); await realDatabase?.destroy(); if (directory) await rm(directory, { recursive: true, force: true }); });
  const request = (path: string, token: string, body?: any) => fetch(`${base}${path}`, { method: body === undefined ? 'GET' : 'POST',
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  const create = async (numRounds = 2, protocolId = PROTOCOL.id) => {
    const response = await request('/federations', tokens[0], { name: 'Isolated four-client run', hospitalIds: hospitals.map(h => h.id), numRounds, protocolId });
    expect(response.status).toBe(201); return response.json();
  };
  it('requires administrator creation and rejects unauthorized hospitals and extra patient fields', async () => {
    expect((await request('/federations', tokens[1], {})).status).toBe(403);
    const run = await create(); const id = run.session.id, key = run.credentials[0].key;
    expect((await request(`/federations/${id}`, tokens[1])).status).toBe(200);
    expect((await request(`/federations/${id}`, tokens[2])).status).toBe(404);
    expect((await request(`/federation-clients/${id}/task`, 'wrong')).status).toBe(401);
    expect((await request(`/federation-clients/${id}/task`, tokens[0])).status).toBe(401);
    const task = await (await request(`/federation-clients/${id}/task`, key)).json();
    expect(task).not.toHaveProperty('secretHashes'); expect(task).not.toHaveProperty('updates');
    const body = { round: 1, baseModelHash: task.baseModelHash, numSamples: 50, delta: Array(9).fill(.1) };
    for (const invalid of [{ ...body, patientRows: [{ Outcome: 1 }] }, { ...body, delta: [1] }, { ...body, numSamples: 0 }, { ...body, delta: Array(9).fill(3) }]) {
      expect((await request(`/federation-clients/${id}/updates`, key, invalid)).status).toBe(400);
    }
    const detail = await (await request(`/federations/${id}`, tokens[0])).json();
    expect(JSON.stringify(detail)).not.toContain(key); expect(detail).not.toHaveProperty('secretHashes');
  });
  it('serializes simultaneous updates, computes weighted FedAvg and accepts identical retries only', async () => {
    const run = await create(1); const id = run.session.id;
    const updates = run.credentials.map((c: any, i: number) => ({ round: 1, baseModelHash: digest(Array(9).fill(0)), numSamples: 20 * (i + 1), delta: Array(9).fill((i + 1) / 10) }));
    const responses = await Promise.all(run.credentials.map((c: any, i: number) => request(`/federation-clients/${id}/updates`, c.key, updates[i])));
    expect(responses.map(r => r.status)).toEqual([201, 201, 201, 201]);
    const detail = await (await request(`/federations/${id}`, tokens[0])).json();
    expect(detail.status).toBe('evaluating'); expect(detail.rounds).toHaveLength(1);
    detail.parameters.forEach((value: number) => expect(value).toBeCloseTo(.3, 12));
    expect((await request(`/federation-clients/${id}/updates`, run.credentials[0].key, updates[0])).status).toBe(201);
    expect((await request(`/federation-clients/${id}/updates`, run.credentials[0].key, { ...updates[0], delta: Array(9).fill(.2) })).status).toBe(409);
    const outsider = await (await request(`/federations/${id}`, tokens[1])).json(); expect(outsider.rounds).toEqual([]);
    expect(Object.keys(outsider.trainingCounts)).toEqual([hospitals[0].id]);
    expect((await request(`/federation-clients/${id}/evaluation`, run.credentials[0].key, { testCount: 10, counts: [5, 1, 1, 1] })).status).toBe(400);
  });
  it('waits for all four clients, rejects stale models, cancellation and expired credentials', async () => {
    const run = await create(); const id = run.session.id, key = run.credentials[0].key;
    const update = { round: 1, baseModelHash: '0'.repeat(64), numSamples: 30, delta: Array(9).fill(.1) };
    expect((await request(`/federation-clients/${id}/updates`, key, update)).status).toBe(409);
    update.baseModelHash = digest(Array(9).fill(0));
    expect((await request(`/federation-clients/${id}/updates`, key, update)).status).toBe(201);
    let detail = await (await request(`/federations/${id}`, tokens[0])).json(); expect(detail.currentRound).toBe(1); expect(detail.receivedCount).toBe(1);
    await request(`/federations/${id}/cancel`, tokens[0], {});
    expect((await request(`/federation-clients/${id}/updates`, key, update)).status).toBe(410);
    const expired = await create();
    if (realDatabase) await realDatabase.getRepository(FederationSession).update(expired.session.id, { expiresAt: new Date(0) });
    else records.get(expired.session.id)!.expiresAt = new Date(0);
    expect((await request(`/federation-clients/${expired.session.id}/updates`, expired.credentials[0].key, update)).status).toBe(410);
    detail = await (await request(`/federation-clients/${expired.session.id}/task`, expired.credentials[0].key)).json(); expect(detail).toEqual({ status: 'expired' });
  });
  it.each([{ label: 'PIMA', protocolId: PROTOCOL.id, parameters: 9 }, { label: 'clinical', protocolId: CLINICAL_PROTOCOL.id, parameters: 19 }])('completes $label HTTP training using four separate Python clients and local CSVs', async ({ protocolId, parameters }) => {
    const run = await create(3, protocolId), id = run.session.id;
    const root = resolve(__dirname, '../../..');
    const venv = join(root, 'backend/ml-service/.venv/Scripts/python.exe');
    const python = process.env.FEDHEALTH_TEST_PYTHON || (existsSync(venv) ? venv : 'python3');
    const results = await Promise.all(run.credentials.map(async (c: any, index: number) => {
      const file = join(directory, `hospital-${index}.csv`);
      const clinical = protocolId === CLINICAL_PROTOCOL.id;
      const header = (clinical ? [...CLINICAL_PROTOCOL.features, 'diabetes'] : [...PROTOCOL.features, 'Outcome']).join(',');
      const rows = Array.from({ length: 100 }, (_, row) => (clinical ? [row % 2 ? 'Male' : 'Female', 21 + row / 10, row % 2, row % 3 === 0 ? 1 : 0, 'never', 20 + row / 20, 4 + row / 40, 80 + row + index, row % 2] : [row % 7, 80 + row * 1.2 + index, 60 + row / 20, 15 + row / 30, 70 + row / 10, 20 + row / 10, .2 + row / 100, 25 + row / 5, row % 2]).join(','));
      await writeFile(file, `${header}\n${rows.join('\n')}\n`);
      return new Promise<string>((resolveChild, reject) => {
        const child = spawn(python, [join(root, 'backend/hospital-client/agent.py'), '--server', origin, '--session', id, '--csv', file],
          { windowsHide: true, env: { PATH: process.env.PATH, SystemRoot: process.env.SystemRoot, TEMP: process.env.TEMP, HOME: process.env.HOME,
            FEDHEALTH_CLIENT_KEY: c.key, OPENBLAS_NUM_THREADS: '1', OMP_NUM_THREADS: '1' } });
        let output = ''; child.stdout.on('data', value => { output += value.toString(); }); child.stderr.on('data', value => { output += value.toString(); });
        const timeout = setTimeout(() => { child.kill(); reject(new Error('Hospital client timed out')); }, 120000);
        child.on('error', error => { clearTimeout(timeout); reject(error); });
        child.on('exit', code => { clearTimeout(timeout); code === 0 ? resolveChild(output) : reject(new Error(`Client failed: ${output}`)); });
      });
    }));
    results.forEach(output => { expect(output).toContain('Session completed.'); expect(output).toContain(`sent ${parameters} parameter changes`); });
    const detail = await (await request(`/federations/${id}`, tokens[0])).json();
    expect(detail.status).toBe('completed'); expect(detail.rounds).toHaveLength(3);
    expect(detail.metrics.num_test_samples).toBe(80); expect(detail.metrics.num_train_samples).toBe(256);
    expect(detail.metrics.accuracy).toBeGreaterThanOrEqual(0); expect(detail.metrics.accuracy).toBeLessThanOrEqual(1);
    detail.rounds.forEach((round: any) => {
      const trace = round.evalMetrics.federation_trace; expect(trace.client_updates).toHaveLength(4);
      trace.global_after.forEach((value: number, i: number) => expect(value).toBeCloseTo(trace.global_before[i] + trace.client_updates.reduce((sum: number, c: any) => sum + c.aggregation_weight * c.delta[i], 0), 12));
    });
    expect(JSON.stringify(detail)).not.toContain('patientRows');
  });
});
