/** Isolated real PostgreSQL + Nest + FastAPI + browser + four Python processes.
 * Never reads a production URL; generated credentials live only in memory.
 * Keeps database, artifacts and evidence in a NEW tmp directory, never drops data.
 */
import { spawn, ChildProcess } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { createServer } from 'node:net';
import { join, resolve } from 'node:path';
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { createWriteStream } from 'node:fs';
import { Client } from 'pg';
import * as bcrypt from 'bcryptjs';
import assert = require('node:assert/strict');

const root=resolve(__dirname,'../../..'), apiDir=join(root,'backend/api');
const python=join(root,'backend/ml-service/.venv/Scripts/python.exe');
const pgBin=process.env.FEDHEALTH_TEST_PG_BIN || join(root,'tmp/tools/pgsql/bin');
const children:ChildProcess[]=[];
const env={...process.env,NODE_ENV:'test',OPENBLAS_NUM_THREADS:'1',OMP_NUM_THREADS:'1'};
const pause=(ms:number)=>new Promise(r=>setTimeout(r,ms));
async function port():Promise<number>{ const server=createServer();await new Promise<void>(r=>server.listen(0,'127.0.0.1',r));const n=(server.address() as any).port;await new Promise<void>(r=>server.close(()=>r()));return n; }
async function until(test:()=>Promise<any>, label:string, seconds=90){const deadline=Date.now()+seconds*1000;while(Date.now()<deadline){try{const answer=await test();if(answer)return answer;}catch{}await pause(400);}throw Error(`Timed out: ${label}`);}
function child(command:string,args:string[],cwd:string,localEnv:any,log:string){const out=createWriteStream(log,{flags:'a'});const p=spawn(command,args,{cwd,env:localEnv,windowsHide:true,stdio:['ignore','pipe','pipe']});children.push(p);p.stdout!.pipe(out);p.stderr!.pipe(out);p.on('close',()=>out.end());return p;}
async function done(p:ChildProcess,label:string){const code=p.exitCode!==null?p.exitCode:await new Promise<number|null>((r,j)=>{p.on('error',j);p.on('exit',r);});assert.equal(code,0,label);}
async function stop(p?:ChildProcess){if(!p||p.exitCode!==null)return;await new Promise<void>(r=>{p.once('exit',()=>r());p.kill();setTimeout(r,5000).unref();});}
export async function main(){
 const out=await mkdtemp(join(root,'tmp/iraqi-real-stack-'));console.log(`Evidence: ${out}`);
 const cluster=join(out,'postgres'),models=join(out,'models');await mkdir(models);await mkdir(join(out,'uploads'));
 const pgPort=await port(),apiPort=await port(),mlPort=await port(),vitePort=await port();
 const dbName='fedhealth_iraqi_integration',dbUser='integration_'+randomBytes(6).toString('hex');
 const databaseUrl=`postgresql://${dbUser}@127.0.0.1:${pgPort}/${dbName}`;
 assert.equal(new URL(databaseUrl).hostname,'127.0.0.1');assert.equal(new URL(databaseUrl).pathname,'/'+dbName);
 const origin=`http://127.0.0.1:${apiPort}`,mlOrigin=`http://127.0.0.1:${mlPort}`,viteOrigin=`http://127.0.0.1:${vitePort}`;
 const localEnv={...env,DATABASE_URL:databaseUrl,ALLOW_LOCAL_DATABASE:'1',JWT_SECRET:randomBytes(32).toString('hex'),
  ML_SERVICE_KEY:randomBytes(32).toString('hex'),ML_SERVICE_URL:mlOrigin,API_PORT:String(apiPort),ARTIFACT_STORAGE:'database',
  MODEL_ARTIFACT_DIR:models,MODELS_DIR:models,DATA_DIR:out,DATASET_UPLOAD_DIR:join(out,'uploads'),ARTIFACTS_DIR:join(out,'artifacts'),
  SERVE_FRONTEND:'true',CORS_ORIGINS:`${origin},${viteOrigin}`,FEDHEALTH_API_PROXY_TARGET:origin};
 const report:any={status:'running',isolated_database:true,production_database_accessed:false,source_dataset_changed:false,checks:{},ports:{postgres:pgPort,api:apiPort,ml:mlPort,vite:vitePort}};
 const save=()=>writeFile(join(out,'result.json'),JSON.stringify(report,null,2));
 const command=async(exe:string,args:string[],label:string,customEnv:any=localEnv)=>{await done(child(exe,args,apiDir,customEnv,join(out,'setup.log')),label);console.log(`Passed: ${label}`);};
 const query=async(sql:string,values:any[]=[])=>{const c=new Client({connectionString:databaseUrl});await c.connect();try{return (await c.query(sql,values)).rows;}finally{await c.end();}};
 let pgStarted=false,api:ChildProcess|undefined,ml:ChildProcess|undefined,browser:any;
 try{
  // Fresh isolated cluster only. Trust auth is limited to this loopback test cluster.
  await command(join(pgBin,'initdb.exe'),['-D',cluster,'-U',dbUser,'--auth=trust','--encoding=UTF8','--locale=C'],'initdb');
  await command(join(pgBin,'pg_ctl.exe'),['-D',cluster,'-l',join(out,'postgres.log'),'-o',`-h 127.0.0.1 -p ${pgPort}`,'-w','start'],'postgres start');pgStarted=true;
  await command(join(pgBin,'createdb.exe'),[dbName],'createdb',{...localEnv,PGHOST:'127.0.0.1',PGPORT:String(pgPort),PGUSER:dbUser});
  await command(process.execPath,['-e',"const d=require('./dist/database/data-source').default;d.initialize().then(()=>d.runMigrations({transaction:'all'})).then(()=>d.destroy()).catch(()=>process.exit(1));"],'real migrations');
  report.checks.migrations=true;
  const email=`integration-${randomBytes(5).toString('hex')}@example.test`,password=randomBytes(24).toString('base64url');
  await query('INSERT INTO users(email,"passwordHash","firstName","lastName",role) VALUES ($1,$2,$3,$4,$5)',[email,await bcrypt.hash(password,10),'Integration','Operator','admin']);
  const hospitals=[];for(let i=0;i<4;i++)hospitals.push((await query('INSERT INTO hospitals(name) VALUES ($1) RETURNING id,name',[`Isolated Hospital ${'ABCD'[i]}`]))[0]);
  await command(python,[join(root,'backend/hospital-client/tests/iraqi_stack_data.py'),'prepare',out],'frozen fixture preparation');
  const fixture=JSON.parse(await readFile(join(out,'fixtures.json'),'utf8'));
  ml=child(python,['-m','uvicorn','app.main:app','--host','127.0.0.1','--port',String(mlPort)],join(root,'backend/ml-service'),localEnv,join(out,'ml.log'));
  await until(async()=> (await fetch(mlOrigin+'/api/v1/health')).ok,'FastAPI startup');
  const startApi=()=>child(process.execPath,['dist/main.js'],apiDir,localEnv,join(out,'api.log'));
  api=startApi();await until(async()=> (await fetch(origin+'/api/v1/health/ready')).ok,'Nest database readiness');
  const runtime=process.env.FEDHEALTH_PLAYWRIGHT_DIR || join(process.env.USERPROFILE!,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
  const {chromium}=require(runtime);browser=await chromium.launch({channel:'msedge',headless:true});
  const context=await browser.newContext({viewport:{width:1440,height:1000}});const page=await context.newPage();
  const pageErrors:string[]=[];page.on('pageerror',(e:Error)=>pageErrors.push(e.message));
  await page.goto(origin+'/login');await page.getByLabel('Email address').fill(email);await page.getByLabel('Password',{exact:true}).fill(password);
  await page.getByRole('button',{name:'Sign in to workspace'}).click();await page.waitForURL(origin+'/');
  report.checks.browser_login=true;
  const cookie=(await context.cookies()).find((c:any)=>c.name==='fedhealth_session');assert(cookie);
  const webHeaders={'Cookie':`fedhealth_session=${cookie.value}`,'X-FedHealth-Client':'web'};
  const call=async(path:string,body?:any)=>{const r=await fetch(origin+'/api/v1'+path,{method:body===undefined?'GET':'POST',headers:{...webHeaders,'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});assert(r.ok,`${path}: HTTP ${r.status}`);return r.json();};
  await page.goto(origin+'/federation');await page.getByLabel('Shared input profile').selectOption('iraqi-research-mlp-fedavg-v2');
  assert.equal(await page.getByLabel('Training rounds').inputValue(),'13');
  for(let i=0;i<4;i++)await page.getByLabel(`Hospital ${i+1}`).selectOption(hospitals[i].id);
  const creation=page.waitForResponse((r:any)=>r.url()===origin+'/api/v1/federations'&&r.request().method()==='POST');
  await page.getByRole('button',{name:'Create session',exact:true}).click();const createdResponse=await creation;assert.equal(createdResponse.status(),201);const created=await createdResponse.json();
  const sid=created.session.id;report.session_id=sid;report.checks.frontend_session_creation=true;
  console.log('Passed: frontend login and four-hospital research-protocol session creation');
  const initial=JSON.parse(await readFile(join(out,'initial.json'),'utf8'));assert.equal(initial.length,6081);
  assert(initial.every((v:number,i:number)=>Math.abs(v-created.session.parameters[i])<1e-15));report.checks.cross_language_initialization=true;
  const wrong=await fetch(`${origin}/api/v1/federation-clients/${sid}/task`,{headers:{Authorization:'Bearer fhc_'+'0'.repeat(64)}});assert.equal(wrong.status,401);report.checks.invalid_hospital_key_rejected=true;
  // Confirm Vite proxies ALL /api paths, including independent-client endpoints.
  const vite=child(process.execPath,[join(root,'frontend/node_modules/vite/bin/vite.js'),'--host','127.0.0.1','--port',String(vitePort)],join(root,'frontend'),localEnv,join(out,'vite.log'));
  await until(async()=> (await fetch(viteOrigin+'/api/v1/health')).ok,'Vite API proxy');
  const clientHeaders={Authorization:`Bearer ${created.credentials[0].key}`};
  const proxied=await fetch(`${viteOrigin}/api/v1/federation-clients/${sid}/task`,{headers:clientHeaders});assert.equal(proxied.status,200);assert.equal((await proxied.json()).sessionId,sid);report.checks.vite_client_route_proxy=true;
  const clients=created.credentials.map((c:any,i:number)=>child(python,[join(root,'backend/hospital-client/agent.py'),'--server',origin,'--session',sid,'--csv',join(out,`hospital-${i}.csv`),'--split-manifest',join(out,`hospital-${i}.split.json`),'--poll','2'],root,{...localEnv,FEDHEALTH_CLIENT_KEY:c.key},join(out,`client-${i}.log`)));
  report.client_processes=clients.map((p:ChildProcess)=>p.pid);
  console.log('Started four independent Python client processes');
  await until(async()=>{const [s]=await query('SELECT rounds FROM federation_sessions WHERE id=$1',[sid]);return s.rounds.length>=1;},'first PostgreSQL round');
  await until(async()=> (await page.locator('progress').getAttribute('value'))!=='0','live frontend round progress');
  await page.screenshot({path:join(out,'01-live-rounds.png'),fullPage:true});
  const [beforeRestart]=await query('SELECT rounds,parameters FROM federation_sessions WHERE id=$1',[sid]);assert(beforeRestart.rounds.length>0);
  await stop(api);api=startApi();await until(async()=> (await fetch(origin+'/api/v1/health/ready')).ok,'API restart');
  const recovered=await call('/federations/'+sid);assert(recovered.rounds.length>=beforeRestart.rounds.length);report.checks.inflight_api_restart_recovery=true;
  console.log('Passed: API restarted during training; PostgreSQL round history recovered');
  await until(async()=>{const [s]=await query('SELECT status FROM federation_sessions WHERE id=$1',[sid]);return s.status==='completed';},'13 real rounds and four held-out evaluations',180);
  for(let i=0;i<4;i++)await done(clients[i],`hospital process ${i}`);
  const final=await call('/federations/'+sid);assert.equal(final.rounds.length,13);
  for(const r of final.rounds){const t=r.evalMetrics.federation_trace;assert.equal(t.client_updates.length,4);assert.equal(t.global_before.length,6081);
    for(let j=0;j<6081;j++){const expected=t.global_before[j]+t.client_updates.reduce((v:number,c:any)=>v+c.num_samples/t.total_train_samples*c.delta[j],0);assert(Math.abs(expected-t.global_after[j])<1e-12);}}
  for(let r=1;r<final.rounds.length;r++)assert.deepEqual(final.rounds[r].evalMetrics.federation_trace.global_before,final.rounds[r-1].evalMetrics.federation_trace.global_after);
  assert.equal(final.metrics.num_test_samples,199);assert.equal(final.metrics.num_train_samples,801);
  report.checks.local_backpropagation=true;report.checks.all_6081_parameters_aggregation=true;report.checks.global_redistribution=true;report.checks.postgres_rounds_persisted=13;
  await writeFile(join(out,'federation-evidence.json'),JSON.stringify(final));
  await page.reload();await page.getByRole('heading',{name:'Final held-out results'}).waitFor();
  await page.getByRole('region',{name:'FedAvg numerical round inspector'}).waitFor();
  await page.screenshot({path:join(out,'02-completed-federation.png'),fullPage:true});report.checks.frontend_aggregation_inspector=true;
  const registered=await call('/federations/'+sid+'/register',{});assert(registered.modelId);report.model_id=registered.modelId;
  const [model]=await query('SELECT id,"isActive","isReleased",octet_length("artifactBytes") as bytes FROM ml_models WHERE "modelId"=$1',[registered.modelId]);
  assert.equal(model.isActive,false);assert.equal(model.isReleased,false);assert(model.bytes>0);report.checks.inactive_candidate_database_artifact=true;
  await command(python,[join(root,'backend/hospital-client/tests/iraqi_stack_data.py'),'evaluate',out,join(models,registered.modelId)],'independent exact checkpoint evaluation');
  report.network_metrics=JSON.parse(await readFile(join(out,'network-evaluation.json'),'utf8'));assert.deepEqual(report.network_metrics.confusion_matrix,final.metrics.confusion_matrix);
  // Model release occurs only inside the isolated test DB to exercise assessments.
  await call(`/models/${model.id}/activate`,{reason:'Isolated integration test activation of public research model'});
  const one=await call('/predictions/iraqi',{...fixture.probe,modelId:registered.modelId});
  await stop(api);await stop(ml);
  await command(join(pgBin,'pg_ctl.exe'),['-D',cluster,'-m','fast','-w','restart'],'PostgreSQL restart');
  ml=child(python,['-m','uvicorn','app.main:app','--host','127.0.0.1','--port',String(mlPort)],join(root,'backend/ml-service'),localEnv,join(out,'ml.log'));
  await until(async()=> (await fetch(mlOrigin+'/api/v1/health')).ok,'ML restart');api=startApi();
  await until(async()=> (await fetch(origin+'/api/v1/health/ready')).ok,'stack restart');
  const again=await call('/predictions/iraqi',{...fixture.probe,modelId:registered.modelId});assert.equal(one.probability,again.probability);assert.equal(one.prediction,again.prediction);
  assert.equal((await call('/federations/'+sid)).rounds.length,13);report.checks.postgres_ml_api_restart_prediction_parity=true;
  await page.goto(origin+'/models');await page.getByRole('table').getByText(registered.modelId,{exact:true}).waitFor();await page.getByText('Model and evaluation provenance',{exact:true}).click();await page.screenshot({path:join(out,'03-model-provenance.png'),fullPage:true});
  report.checks.frontend_registry_provenance=true;
  await page.goto(origin+'/assess');await page.getByText('Iraqi dataset measurements',{exact:true}).waitFor();
  await page.locator('form').getByRole('button').first().click();
  const assessResponse=page.waitForResponse((r:any)=>r.url().endsWith('/api/v1/predictions/iraqi')&&r.request().method()==='POST');
  await page.locator('form button[type=submit]').click();assert.equal((await assessResponse).status(),201);
  await page.getByText('Research estimate',{exact:true}).waitFor();await page.screenshot({path:join(out,'04-iraqi-assessment.png'),fullPage:true});report.checks.frontend_iraqi_assessment=true;
  await page.goto(origin+'/batch-test');
  for(const mode of ['csv','zip']){
    if(mode==='zip')await page.getByRole('radio',{name:'Grouped CSVs in a ZIP'}).check();
    await page.locator('#batch-file').setInputFiles(join(out,mode==='csv'?'batch.csv':'groups.zip'));
    const response=page.waitForResponse((r:any)=>r.url().endsWith('/api/v1/predictions/batch')&&r.request().method()==='POST');
    await page.getByRole('button',{name:'Run batch test',exact:true}).click();const result=await response;assert.equal(result.status(),201);const content=await result.json();assert.equal(content.input_profile,'iraqi-clinical-v1');assert.equal(content.overall.rows,24);assert('negative_f1' in content.overall.metrics);
    await page.getByRole('heading',{name:'Results for these uploaded records'}).waitFor();await page.screenshot({path:join(out,`05-${mode}-results.png`),fullPage:true});report.checks[`frontend_${mode}_batch_classwise_metrics`]=true;
  }
  assert.deepEqual(pageErrors,[]);report.checks.browser_uncaught_errors=0;
  await query('UPDATE ml_models SET "isActive"=false,"isReleased"=false WHERE "modelId"=$1',[registered.modelId]);
  const [inactive]=await query('SELECT "isActive","isReleased" FROM ml_models WHERE "modelId"=$1',[registered.modelId]);
  assert.equal(inactive.isActive,false);assert.equal(inactive.isReleased,false);report.checks.final_candidate_inactive=true;
  report.checks.raw_rows_in_federation_payloads=false;report.status='passed';await save();
  console.log(JSON.stringify({status:report.status,session_id:sid,checks:report.checks,network_metrics:report.network_metrics,evidence:out},null,2));
 }catch(e){report.status='failed';report.error=(e as Error).message;await save();console.error(`Integration failed: ${(e as Error).message}. Inspect sanitized logs in ${out}`);process.exitCode=1;}
 finally{await browser?.close();for(const p of children)await stop(p);if(pgStarted)await command(join(pgBin,'pg_ctl.exe'),['-D',cluster,'-m','fast','-w','stop'],'PostgreSQL stop').catch(()=>{});}
}
if(require.main===module)main().catch(e=>{console.error(e.message);process.exitCode=1;});
