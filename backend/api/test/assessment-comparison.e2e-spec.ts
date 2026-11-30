/** Isolated normal-user HTTP tests. No live accounts, database or delivered CSVs. */
import { Test } from '@nestjs/testing';
import { INestApplication, UnauthorizedException, ValidationPipe } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { randomUUID } from 'crypto';
import { PredictionsController } from '../src/modules/predictions/predictions.controller';
import { PredictionsService } from '../src/modules/predictions/predictions.service';
import { JwtAuthGuard } from '../src/modules/auth/guards/jwt-auth.guard';

describe('Normal-user released-model comparison',()=>{
  let app:INestApplication,base:string;
  const request=global.fetch;
  const saved:any[]=[];
  const ids=['fedavg_lr','fedprox_lr','fedavg_nn','centralized_lr'];
  const choices=ids.map((modelId,i)=>({modelId,modelVersion:`v1-${modelId}`,modelType:i===2?'federated_mlp':'logistic_regression',trainingMethod:i===1?'fedprox':i===3?'centralized':'fedavg',status:'ready',isActive:i===0,isReleased:true,artifactBytes:'private-artifact'}));
  const features={Pregnancies:1,Glucose:120,BloodPressure:70,SkinThickness:20,Insulin:80,BMI:28,DiabetesPedigreeFunction:.4,Age:33};
  const ml=jest.fn();
  beforeAll(async()=>{
    const repository={create:(row:any)=>row,save:async(row:any)=>{const value={...row,id:randomUUID(),createdAt:new Date()};saved.push(value);return value;},findOne:async({where}:any)=>saved.find(row=>row.id===where.id&&row.userId===where.userId)};
    const service=new PredictionsService(repository as any,new ConfigService({ML_SERVICE_URL:'http://isolated-ml'}),{log:async()=>undefined} as any,{getActive:async()=>choices[0],findReleased:async()=>choices} as any);
    const module=await Test.createTestingModule({controllers:[PredictionsController],providers:[{provide:PredictionsService,useValue:service}]})
      .overrideGuard(JwtAuthGuard).useValue({canActivate(ctx:any){const req=ctx.switchToHttp().getRequest();if(!req.headers['x-isolated-owner'])throw new UnauthorizedException();req.user={id:req.headers['x-isolated-owner'],role:'patient'};return true;}}).compile();
    app=module.createNestApplication();app.setGlobalPrefix('api/v1');app.useGlobalPipes(new ValidationPipe({transform:true,whitelist:true,forbidNonWhitelisted:true}));await app.listen(0,'127.0.0.1');base=await app.getUrl();
    jest.spyOn(global,'fetch').mockImplementation(ml);
  });
  beforeEach(()=>{
    saved.length=0;ml.mockReset();
    ml.mockImplementation(async(_url,options)=>{const id=JSON.parse(options.body).model_id;const index=ids.indexOf(id),probability=.2+index*.2;
      return new Response(JSON.stringify({model_id:id,model_version:`v1-${id}`,model_type:choices[index].modelType,training_method:choices[index].trainingMethod,probability,prediction:probability>=.5?1:0,risk_level:probability<.3?'Low':probability<.6?'Moderate':'High',decision_threshold:.5,disclaimer:'Research estimate only'}),{status:200});});
  });
  afterAll(async()=>{jest.restoreAllMocks();await app.close();});
  const post=(body:any,owner='owner-a')=>request(`${base}/api/v1/predictions/compare`,{method:'POST',headers:{'Content-Type':'application/json',...(owner?{'x-isolated-owner':owner}:{})},body:JSON.stringify(body)});
  it('requires authentication',async()=>{expect((await post({inputProfile:'pima-v1',features,modelIds:ids},'')).status).toBe(401);expect(ml).not.toHaveBeenCalled();});
  it('allows a normal patient account to list four choices without artifact data',async()=>{
    const response=await request(`${base}/api/v1/predictions/model-info`,{headers:{'x-isolated-owner':'owner-a'}});
    expect(response.status).toBe(200);const body=await response.json();expect(body.models).toHaveLength(4);expect(JSON.stringify(body)).not.toContain('private-artifact');
  });
  it('compares four models and saves exact inputs, versions and cutoffs to the requesting account',async()=>{
    const response=await post({inputProfile:'pima-v1',features,modelIds:ids});expect(response.status).toBe(201);
    const body=await response.json();expect(body.results).toHaveLength(4);expect(body.agreement).toBe(false);
    expect(saved).toHaveLength(4);expect(saved.every(row=>row.userId==='owner-a'&&row.comparisonId===body.comparisonId&&row.decisionThreshold===.5)).toBe(true);
    expect(saved.map(row=>row.inputFeatures)).toEqual([features,features,features,features]);
    const other=await request(`${base}/api/v1/predictions/${saved[0].id}`,{headers:{'x-isolated-owner':'owner-b'}});expect(other.status).toBe(404);
  });
  it('rejects more than four models and extra nested measurements before inference',async()=>{
    expect((await post({inputProfile:'pima-v1',features,modelIds:[...ids,'fifth']})).status).toBe(400);
    expect((await post({inputProfile:'pima-v1',features:{...features,unexpected:1},modelIds:ids})).status).toBe(400);
    expect(ml).not.toHaveBeenCalled();expect(saved).toHaveLength(0);
  });
  it('keeps a failed model visible and does not claim agreement from one successful answer',async()=>{
    const success=ml.getMockImplementation()!;
    ml.mockImplementation(async(url,options)=>JSON.parse(options.body).model_id===ids[0]?success(url,options):new Response('',{status:503}));
    const response=await post({inputProfile:'pima-v1',features,modelIds:ids.slice(0,2)});expect(response.status).toBe(201);
    const body=await response.json();expect(body.agreement).toBeNull();expect(body.results[1].error).toBeTruthy();expect(saved).toHaveLength(1);
  });
});
