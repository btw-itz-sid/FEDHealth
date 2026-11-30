/** Isolated HTTP fixtures only: no application database or delivered CSV pack is used. */
import { Test } from '@nestjs/testing';
import { INestApplication, UnauthorizedException } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { randomUUID } from 'crypto';
import { PredictionsController } from '../src/modules/predictions/predictions.controller';
import { PredictionsService } from '../src/modules/predictions/predictions.service';
import { JwtAuthGuard } from '../src/modules/auth/guards/jwt-auth.guard';
import { CLINICAL_FEATURES } from '../src/modules/federation/clinical-protocol';

describe('In-memory batch evaluation HTTP boundary', () => {
  let app: INestApplication, base: string;
  const httpFetch = global.fetch;
  const audit = { log: jest.fn(async () => undefined) };
  const active = { modelId: 'isolated-clinical', modelVersion: 'isolated-v1', status: 'ready', featureColumns: CLINICAL_FEATURES };
  const ml = jest.fn();
  const key = randomUUID() + randomUUID();
  beforeAll(async () => {
    const service = new PredictionsService({} as any, new ConfigService({ ML_SERVICE_URL: 'http://isolated-ml', ML_SERVICE_KEY: key }), audit as any,
      { getActive: async () => active, findReleased: async () => [active] } as any);
    const module = await Test.createTestingModule({ controllers: [PredictionsController], providers: [{ provide: PredictionsService, useValue: service }] })
      .overrideGuard(JwtAuthGuard).useValue({ canActivate(context: any) {
        const request = context.switchToHttp().getRequest();
        const role = request.headers['x-isolated-role'];
        if (!role) throw new UnauthorizedException();
        request.user = { id: randomUUID(), role, hospitalId: role === 'researcher' ? randomUUID() : null };
        return true;
      } }).compile();
    app = module.createNestApplication();
    app.setGlobalPrefix('api/v1');
    await app.listen(0, '127.0.0.1');
    base = await app.getUrl();
    jest.spyOn(global, 'fetch').mockImplementation(ml);
  });
  beforeEach(() => {
    audit.log.mockClear(); ml.mockReset();
    ml.mockResolvedValue(new Response(JSON.stringify({ model_id: active.modelId, model_version: active.modelVersion, overall: { rows: 2 }, groups: [{ file: 'uploaded.csv' }] }), { status: 200 }));
  });
  afterAll(async () => { jest.restoreAllMocks(); await app.close(); });
  function request(role: string | undefined, name = 'fixture.csv', modelId = active.modelId, bytes = 'in-memory fixture') {
    const form = new FormData();
    form.append('file', new Blob([bytes]), name); form.append('modelId', modelId);
    return httpFetch(`${base}/api/v1/predictions/batch`, { method: 'POST', headers: role ? { 'x-isolated-role': role } : {}, body: form });
  }
  it('rejects anonymous requests before evaluation', async () => { expect((await request(undefined)).status).toBe(401); expect(ml).not.toHaveBeenCalled(); });
  it('allows a personal account to evaluate a released model without training', async () => {
    const response = await request('patient');
    expect(response.status).toBe(201);
    expect((await response.json()).model_version).toBe(active.modelVersion);
    expect(ml).toHaveBeenCalledTimes(1);
  });
  it('rejects stale model and non-CSV/ZIP files', async () => {
    expect((await request('admin','fixture.csv','old-version')).status).toBe(400);
    expect((await request('admin','fixture.exe')).status).toBe(400);
    expect(ml).not.toHaveBeenCalled();
  });
  it('enforces the multipart upload size cap', async () => {
    expect((await request('admin','fixture.csv',active.modelId,'x'.repeat(5 * 1024 * 1024 + 1))).status).toBe(413);
    expect(ml).not.toHaveBeenCalled();
  });
  it('forwards bounded multipart data with service auth and returns the approved version', async () => {
    const response = await request('researcher');
    expect(response.status).toBe(201);
    expect((await response.json()).model_version).toBe(active.modelVersion);
    const [url, options] = ml.mock.calls[0];
    expect(url).toBe('http://isolated-ml/api/v1/ml/predict/batch');
    expect(options.headers.get('X-ML-Service-Key')).toBe(key);
    expect(options.headers.has('Content-Type')).toBe(false);
    expect(options.body.get('model_id')).toBe(active.modelId);
    expect(audit.log).toHaveBeenCalledWith(expect.objectContaining({ resourceType: 'batch_evaluation', metadata: { modelId: active.modelId, modelVersion: active.modelVersion, rows: 2, groups: 1 } }));
    expect(JSON.stringify(audit.log.mock.calls)).not.toContain('in-memory fixture');
  });
  it('returns CSV validation errors without adding audit/history records', async () => {
    ml.mockResolvedValue(new Response(JSON.stringify({ detail: 'Missing expected columns' }), { status: 400 }));
    const response = await request('admin');
    expect(response.status).toBe(400);
    expect((await response.json()).message).toBe('Missing expected columns');
    expect(audit.log).not.toHaveBeenCalled();
  });
  it('rejects model metadata that differs from the approved version', async () => {
    ml.mockResolvedValue(new Response(JSON.stringify({ model_id: active.modelId, model_version: 'unexpected' }), { status: 200 }));
    expect((await request('admin')).status).toBe(503);
    expect(audit.log).not.toHaveBeenCalled();
  });
});
