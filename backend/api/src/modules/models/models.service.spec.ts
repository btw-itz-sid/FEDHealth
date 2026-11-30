import { BadRequestException, ServiceUnavailableException } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { ModelsService } from './models.service';
import { ModelStatus } from './entities/ml-model.entity';

describe('Model activation artifact checks', () => {
  const model = { id: 'model-record', modelId: 'fedavg_demo', status: ModelStatus.READY };
  let service: ModelsService;
  let transaction: jest.Mock;
  let update: jest.Mock;
  let log: jest.Mock;

  beforeEach(() => {
    update = jest.fn().mockResolvedValue({ affected: 1 });
    log = jest.fn();
    transaction = jest.fn(async (work) => work({ update, query: jest.fn().mockResolvedValue([]), findOne: jest.fn().mockResolvedValue({ modelId: 'previous_model' }), save: async (_entity: unknown, record: unknown) => log(record) }));
    service = new ModelsService(
      { findOne: jest.fn().mockResolvedValue(model) } as any,
      { transaction } as any, new ConfigService(), { log } as any,
    );
  });

  afterEach(() => jest.restoreAllMocks());

  it('preserves the active model when the requested artifact is absent', async () => {
    jest.spyOn(global, 'fetch').mockResolvedValue({
      ok: true, json: async () => ({ models: [] }),
    } as Response);
    await expect(service.activate(model.id, 'admin', 'Reviewed held-out evaluation and model provenance')).rejects.toThrow(BadRequestException);
    expect(transaction).not.toHaveBeenCalled();
    expect(log).not.toHaveBeenCalled();
  });

  it('requires an explicit review reason before contacting ML or changing activation', async () => {
    const fetch = jest.spyOn(global, 'fetch');
    await expect(service.activate(model.id, 'admin', 'short')).rejects.toThrow('review reason');
    expect(fetch).not.toHaveBeenCalled();
    expect(transaction).not.toHaveBeenCalled();
  });

  it('preserves the active model when the ML service is unreachable', async () => {
    jest.spyOn(global, 'fetch').mockRejectedValue(new Error('fetch failed'));
    await expect(service.activate(model.id, 'admin', 'Reviewed held-out evaluation and model provenance')).rejects.toThrow(ServiceUnavailableException);
    expect(transaction).not.toHaveBeenCalled();
  });

  it('rejects a failed or malformed model listing without changing activation', async () => {
    const fetch = jest.spyOn(global, 'fetch');
    for (const response of [{ ok: false }, { ok: true, json: async () => ({}) }]) {
      fetch.mockResolvedValue(response as Response);
      await expect(service.activate(model.id, 'admin', 'Reviewed held-out evaluation and model provenance')).rejects.toThrow(ServiceUnavailableException);
    }
    expect(transaction).not.toHaveBeenCalled();
  });

  it('activates an available model atomically and records the audit event', async () => {
    jest.spyOn(global, 'fetch').mockResolvedValue({
      ok: true, json: async () => ({ models: [{ model_id: model.modelId }] }),
    } as Response);
    const result = await service.activate(model.id, 'admin', 'Reviewed held-out evaluation and model provenance');
    expect(result.isActive).toBe(true);
    expect(transaction).toHaveBeenCalledTimes(1);
    expect(update).toHaveBeenCalledTimes(2);
    expect(log).toHaveBeenCalledWith(expect.objectContaining({ metadata: expect.objectContaining({ previousModelId: 'previous_model', reason: 'Reviewed held-out evaluation and model provenance' }) }));
    expect(log).toHaveBeenCalledWith(expect.objectContaining({ resourceId: model.id, userId: 'admin' }));
    expect(update).toHaveBeenLastCalledWith(expect.anything(), { id: model.id }, { isActive: true, isReleased: true });
  });

  it('releases a reviewed model as an assessment choice without changing the default', async () => {
    jest.spyOn(global, 'fetch').mockResolvedValue({
      ok: true, json: async () => ({ models: [{ model_id: model.modelId }] }),
    } as Response);
    const result = await service.setReleased(model.id, 'admin', true, 'Reviewed held-out evaluation and model provenance');
    expect(result.isReleased).toBe(true);
    expect(update).toHaveBeenCalledTimes(1);
    expect(update).toHaveBeenCalledWith(expect.anything(), { id: model.id }, { isReleased: true });
    expect(log).toHaveBeenCalledWith(expect.objectContaining({ userId: 'admin', metadata: expect.objectContaining({ event: 'model_released' }) }));
  });

  it('does not release a model whose files are missing, or without a review reason', async () => {
    const fetch = jest.spyOn(global, 'fetch').mockResolvedValue({ ok: true, json: async () => ({ models: [] }) } as Response);
    await expect(service.setReleased(model.id, 'admin', true, 'Reviewed held-out evaluation and model provenance')).rejects.toThrow(BadRequestException);
    fetch.mockClear();
    await expect(service.setReleased(model.id, 'admin', true, 'short')).rejects.toThrow('review reason');
    await expect(service.setReleased(model.id, 'admin', 'yes' as any, 'Reviewed held-out evaluation and model provenance')).rejects.toThrow('Choose whether');
    expect(fetch).not.toHaveBeenCalled();
    expect(transaction).not.toHaveBeenCalled();
  });

  it('keeps the default model released: it cannot be withdrawn', async () => {
    service = new ModelsService(
      { findOne: jest.fn().mockResolvedValue({ ...model, isActive: true, isReleased: true }) } as any,
      { transaction } as any, new ConfigService(), { log } as any,
    );
    await expect(service.setReleased(model.id, 'admin', false, 'Withdrawn after reviewing newer evaluation results')).rejects.toThrow('cannot be withdrawn');
    expect(transaction).not.toHaveBeenCalled();
  });

  it('withdraws a released model without contacting the ML service', async () => {
    const fetch = jest.spyOn(global, 'fetch');
    const result = await service.setReleased(model.id, 'admin', false, 'Withdrawn after reviewing newer evaluation results');
    expect(result.isReleased).toBe(false);
    expect(fetch).not.toHaveBeenCalled();
    expect(log).toHaveBeenCalledWith(expect.objectContaining({ metadata: expect.objectContaining({ event: 'model_withdrawn' }) }));
  });
});
