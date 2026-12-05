import { DatasetsService } from './datasets.service';
import { ConfigService } from '@nestjs/config';

describe('CSV validation preserves hidden persistent contents',()=>{
  afterEach(()=>jest.restoreAllMocks());
  it('updates only validation metadata on success',async()=>{
    const repo={findOne:jest.fn(async()=>({id:'test',filepath:'test.csv'})),update:jest.fn(),save:jest.fn()};
    jest.spyOn(global,'fetch').mockResolvedValue({ok:true,json:async()=>({is_valid:true,stats:{num_rows:40}})} as any);
    const service=new DatasetsService(repo as any,new ConfigService(),{log:jest.fn()} as any);
    jest.spyOn(service,'ensureTrainingFile').mockResolvedValue('test.csv');
    await (service as any).validateDatasetAsync('test');
    expect(repo.save).not.toHaveBeenCalled();expect(repo.update).toHaveBeenCalledTimes(2);
    for(const [,partial] of repo.update.mock.calls as any[])expect(partial).not.toHaveProperty('csvBytes');
  });
  it('preserves CSV contents on validation errors',async()=>{
    const repo={findOne:jest.fn(async()=>({id:'test',filepath:'test.csv'})),update:jest.fn(),save:jest.fn()};
    jest.spyOn(global,'fetch').mockRejectedValue(new Error('service unavailable'));
    await (new DatasetsService(repo as any,new ConfigService(),{} as any) as any).validateDatasetAsync('test');
    expect(repo.save).not.toHaveBeenCalled();expect(repo.update).toHaveBeenLastCalledWith('test',expect.objectContaining({status:'invalid'}));
  });
});
