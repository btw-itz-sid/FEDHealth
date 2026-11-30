import { HealthController } from './health.controller';
import { ConfigService } from '@nestjs/config';

it('reports assessment readiness only when the active registry model has matching ML files', async () => {
  const database = { query: jest.fn().mockResolvedValue([{ modelId:'approved' }]) };
  const controller = new HealthController(database as any, new ConfigService());
  const fetch = jest.spyOn(global,'fetch');
  try {
    fetch.mockResolvedValue({ok:true,json:async()=>({models:[]})} as any);
    await expect(controller.assessmentReady()).rejects.toThrow('assessment model is unavailable');
    fetch.mockResolvedValue({ok:true,json:async()=>({models:[{model_id:'approved'}]})} as any);
    expect(await controller.assessmentReady()).toEqual({status:'ready'});
    database.query.mockResolvedValue([]);
    await expect(controller.assessmentReady()).rejects.toThrow('assessment model is unavailable');
  } finally { fetch.mockRestore(); }
});
