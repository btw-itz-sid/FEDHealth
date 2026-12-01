import { ConfigService } from '@nestjs/config';
import { Reflector } from '@nestjs/core';
import { assertHospitalAccess, hospitalScope } from './research-access';
import { DatasetsService } from '../modules/datasets/datasets.service';
import { ExperimentsService } from '../modules/experiments/experiments.service';
import { ModelsService } from '../modules/models/models.service';
import { ModelsController } from '../modules/models/models.controller';
import { RolesGuard } from '../modules/auth/guards/roles.guard';
import { TrainingMethod, PartitionType } from '../modules/experiments/entities/experiment.entity';

const a = { id: 'researcher-a', role: 'researcher', hospitalId: 'hospital-a' };
const b = { id: 'researcher-b', role: 'researcher', hospitalId: 'hospital-b' };
const admin = { id: 'admin', role: 'admin' };

describe('Hospital research boundaries', () => {
  it('fails closed for unassigned researchers and personal accounts', () => {
    expect(() => hospitalScope({ id: 'new', role: 'researcher' })).toThrow('assign');
    expect(() => hospitalScope({ id: 'personal', role: 'patient', hospitalId: a.hospitalId })).toThrow();
    expect(hospitalScope(admin)).toBeUndefined();
  });
  it('does not reveal foreign or unassigned legacy records', () => {
    expect(() => assertHospitalAccess({ hospitalId: b.hospitalId }, a)).toThrow('not found');
    expect(() => assertHospitalAccess({ hospitalId: null }, a)).toThrow('not found');
    expect(() => assertHospitalAccess({ hospitalId: a.hospitalId }, a)).not.toThrow();
    expect(() => assertHospitalAccess({ hospitalId: null }, admin)).not.toThrow();
  });
  it('filters dataset lists and protects validation and direct detail requests', async () => {
    const repository = { findAndCount: jest.fn().mockResolvedValue([[], 0]), findOne: jest.fn().mockResolvedValue({ hospitalId: b.hospitalId }) };
    const service = new DatasetsService(repository as any, new ConfigService(), {} as any);
    await service.findAll({}, a);
    expect(repository.findAndCount).toHaveBeenCalledWith(expect.objectContaining({ where: { hospitalId: a.hospitalId } }));
    await expect(service.findOne('foreign', a)).rejects.toThrow('not found');
    await expect(service.getValidation('foreign', a)).rejects.toThrow('not found');
    await expect(service.findAll({}, { id: 'unassigned', role: 'researcher' })).rejects.toThrow('assign');
  });
  it('blocks foreign dataset selection before scheduling training', async () => {
    const save = jest.fn();
    const service = new ExperimentsService({ save } as any, {} as any,
      { findOne: jest.fn().mockResolvedValue({ hospitalId: b.hospitalId, status: 'valid' }) } as any,
      new ConfigService(), {} as any, {} as any, {} as any);
    await expect(service.create({ name: 'foreign source', datasetId: 'foreign', trainingMethod: TrainingMethod.FEDAVG,
      partitionType: PartitionType.IID }, a.id, a)).rejects.toThrow('not found');
    expect(save).not.toHaveBeenCalled();
    service.onModuleDestroy();
  });
  it('protects experiment metrics and round evidence from direct IDs', async () => {
    const rounds = { find: jest.fn() };
    const service = new ExperimentsService({ findOne: jest.fn().mockResolvedValue({ hospitalId: b.hospitalId }) } as any,
      rounds as any, {} as any, new ConfigService(), {} as any, {} as any, {} as any);
    await expect(service.findOne('foreign', a)).rejects.toThrow('not found');
    await expect(service.getMetrics('foreign', a)).rejects.toThrow('not found');
    await expect(service.getRounds('foreign', a)).rejects.toThrow('not found');
    expect(rounds.find).not.toHaveBeenCalled();
  });
  it('scopes candidate model lists and hides cross-hospital model metadata', async () => {
    const repository = { findAndCount: jest.fn().mockResolvedValue([[], 0]), findOne: jest.fn().mockResolvedValue({ hospitalId: b.hospitalId }) };
    const service = new ModelsService(repository as any, {} as any, new ConfigService(), {} as any);
    await service.findAll({}, a);
    expect(repository.findAndCount).toHaveBeenCalledWith(expect.objectContaining({ where: { hospitalId: a.hospitalId } }));
    await expect(service.findOne('foreign', a)).rejects.toThrow('not found');
  });
  it('requires administrator permission for the activation endpoint', () => {
    const guard = new RolesGuard(new Reflector());
    const context = (actor: typeof a | typeof admin) => ({ getHandler: () => ModelsController.prototype.activate,
      getClass: () => ModelsController, switchToHttp: () => ({ getRequest: () => ({ user: actor }) }) } as any);
    expect(() => guard.canActivate(context(a))).toThrow('Access denied');
    expect(guard.canActivate(context(admin))).toBe(true);
  });
  it('registers a ready candidate without making it serve predictions', async () => {
    const repository = { findOne: jest.fn().mockResolvedValue(null), create: jest.fn(value => value),
      save: jest.fn(async value => ({ ...value, id: 'candidate' })), update: jest.fn() };
    const service = new ModelsService(repository as any, {} as any, new ConfigService(), { log: jest.fn() } as any);
    const model = await service.register({ modelId: 'candidate', modelVersion: 'v1', modelType: 'logistic_regression', trainingMethod: 'fedavg', hospitalId: a.hospitalId });
    expect(model.isActive).toBe(false);
    expect(repository.update).not.toHaveBeenCalled();
  });
});
