import { ConfigService } from '@nestjs/config';
import { createHash } from 'crypto';
import { FederationService } from './federation.service';
import { PROTOCOL } from './protocol';

it('serves authorized status/task snapshots without a transaction, row lock or write', async () => {
  const key = 'fhc_' + 'a'.repeat(64);
  const session = { id: 'test', name: 'Test', createdBy: 'admin', status: 'training', currentRound: 1, numRounds: 20,
    config: PROTOCOL, participants: [{ hospitalId: 'hospital', clientId: 0, name: 'Test hospital' }],
    secretHashes: { hospital: createHash('sha256').update(key).digest('hex') }, parameters: Array(9).fill(0),
    updates: {}, evaluations: {}, trainingCounts: {}, rounds: [], expiresAt: new Date(Date.now() + 60000) };
  const query: any = { getOne: jest.fn(async () => session) };
  query.where = jest.fn(() => query); query.addSelect = jest.fn(() => query);
  query.setLock = jest.fn(() => { throw new Error('Polling acquired a lock'); });
  const database = { getRepository: () => ({ createQueryBuilder: () => query }), transaction: jest.fn() };
  const service = new FederationService(database as any, {} as any, new ConfigService());
  expect((await service.get('test', { id: 'admin', role: 'admin' })).status).toBe('training');
  expect((await service.task('test', key)).round).toBe(1);
  expect(database.transaction).not.toHaveBeenCalled();
  expect(query.setLock).not.toHaveBeenCalled();
  await expect(service.task('test', 'wrong')).rejects.toThrow('Invalid client');
  session.expiresAt = new Date(0);
  expect(await service.task('test', key)).toEqual({ status: 'expired' });
  expect((await service.get('test', { id:'admin', role:'admin' })).status).toBe('expired');
});
