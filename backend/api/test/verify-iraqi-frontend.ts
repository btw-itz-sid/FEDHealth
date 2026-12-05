/** Resume frontend verification on a retained, stopped isolated test cluster.
 * Does not retrain, change the dataset, reset passwords, or touch external DBs.
 */
import {spawn,ChildProcess} from 'node:child_process';
import {createServer} from 'node:net';
import {createWriteStream} from 'node:fs';
import {readFile,writeFile} from 'node:fs/promises';
import {join,resolve,sep} from 'node:path';
import {randomBytes,createHash} from 'node:crypto';
import {Client} from 'pg';
import {JwtService} from '@nestjs/jwt';
import assert = require('node:assert/strict');
import * as bcrypt from 'bcryptjs';
const root=resolve(__dirname,'../../..'),apiDir=join(root,'backend/api'),out=resolve(process.argv[2]||'');
assert(out.startsWith(join(root,'tmp','iraqi-real-stack-')) && out!==root);
const cluster=join(out,'postgres'),pgBin=join(root,'tmp/tools/pgsql/bin');
const xaiOnly=process.argv.includes('--xai-only');
const completionOnly=process.argv.includes('--completion-only');
const processes:ChildProcess[]=[];
const delay=(ms:number)=>new Promise(r=>setTimeout(r,ms));
async function port(){const s=createServer();await new Promise<void>(r=>s.listen(0,'127.0.0.1',r));const p=(s.address() as any).port;await new Promise<void>(r=>s.close(()=>r()));return p;}
async function waitFor(fn:()=>Promise<any>,label:string){for(let i=0;i<120;i++){try{if(await fn())return;}catch{}await delay(500);}throw Error('Timed out: '+label);}
function start(cmd:string,args:string[],cwd:string,env:any,log:string){const p=spawn(cmd,args,{cwd,env,windowsHide:true,stdio:['ignore','pipe','pipe']});processes.push(p);const f=createWriteStream(join(out,log),{flags:'a'});p.stdout!.pipe(f);p.stderr!.pipe(f);p.on('close',()=>f.end());return p;}
async function done(p:ChildProcess){const code=p.exitCode!==null?p.exitCode:await new Promise(r=>{p.on('exit',r);p.on('error',()=>r(-1));});assert.equal(code,0);}
async function stop(p:ChildProcess){if(p.exitCode!==null)return;await new Promise<void>(r=>{p.once('exit',()=>r());p.kill();setTimeout(r,3000).unref();});}
async function serviceMemory(){
 const ids=processes.filter(p=>p.exitCode===null&&p.pid).map(p=>p.pid!);
 if(process.platform!=='win32'||!ids.length)return null;
 // Windows venv python.exe is a launcher; include its actual Python child.
 const ps=`$taskIds=@(${ids.join(',')}); $taskProcesses=Get-CimInstance Win32_Process; do { $taskNew=@($taskProcesses | Where-Object { $_.ParentProcessId -in $taskIds -and $_.ProcessId -notin $taskIds } | ForEach-Object ProcessId); $taskIds+= $taskNew } while ($taskNew.Count -gt 0); Get-Process -Id $taskIds | Select-Object Id,ProcessName,WorkingSet64,PeakWorkingSet64 | ConvertTo-Json -Compress`;
 const probe=spawn('powershell.exe',['-NoProfile','-Command',ps],{windowsHide:true,stdio:['ignore','pipe','ignore']});
 let output='';probe.stdout.on('data',v=>output+=v);await done(probe);return JSON.parse(output);
}
async function main(){
 const previous=JSON.parse(await readFile(join(out,'result.json'),'utf8'));
 assert(previous.checks.postgres_ml_api_restart_prediction_parity && previous.network_metrics);
 const result:any={status:'running',source_run:'result.json',no_retraining:true,checks:{}};let browser:any,pgStarted=false;
 // Read the isolated cluster role offline, without printing or persisting credentials.
 const single=spawn(join(pgBin,'postgres.exe'),['--single','-D',cluster,'template1'],{windowsHide:true,stdio:['pipe','pipe','pipe']});
 let roleOutput='';single.stdout.on('data',v=>roleOutput+=v);single.stderr.resume();
 single.stdin.end("SELECT rolname FROM pg_roles WHERE rolname LIKE 'integration_%';\n");await done(single);
 const match=roleOutput.match(/integration_[0-9a-f]{12}/);assert(match);const dbUser=match[0];roleOutput='';
 const pgPort=await port(),apiPort=await port(),mlPort=await port(),origin=`http://127.0.0.1:${apiPort}`;
 const secret=randomBytes(32).toString('hex');const databaseUrl=`postgresql://${dbUser}@127.0.0.1:${pgPort}/fedhealth_iraqi_integration`;
 const env={...process.env,NODE_ENV:'test',DATABASE_URL:databaseUrl,ALLOW_LOCAL_DATABASE:'1',JWT_SECRET:secret,ML_SERVICE_KEY:randomBytes(32).toString('hex'),
  ML_SERVICE_URL:`http://127.0.0.1:${mlPort}`,API_PORT:String(apiPort),ARTIFACT_STORAGE:'database',MODEL_ARTIFACT_DIR:join(out,'models'),MODELS_DIR:join(out,'models'),
  DATA_DIR:out,DATASET_UPLOAD_DIR:join(out,'uploads'),ARTIFACTS_DIR:join(out,'artifacts'),SERVE_FRONTEND:'true',CORS_ORIGINS:origin,OMP_NUM_THREADS:'1',OPENBLAS_NUM_THREADS:'1'};
 let db:Client|undefined;
 try{
  await done(start(join(pgBin,'pg_ctl.exe'),['-D',cluster,'-l',join(out,'postgres-resume.log'),'-o',`-h 127.0.0.1 -p ${pgPort}`,'-w','start'],apiDir,env,'resume-setup.log'));pgStarted=true;
  db=new Client({connectionString:databaseUrl});await db.connect();
  const {rows:[admin]}=await db.query('SELECT id,email,"passwordHash" FROM users WHERE role=$1',['admin']);
  const token=new JwtService({secret}).sign({sub:admin.id,credentialVersion:createHash('sha256').update(admin.passwordHash).digest('hex')});
  start(join(root,'backend/ml-service/.venv/Scripts/python.exe'),['-m','uvicorn','app.main:app','--host','127.0.0.1','--port',String(mlPort)],join(root,'backend/ml-service'),env,'resume-ml.log');
  await waitFor(async()=> (await fetch(env.ML_SERVICE_URL+'/api/v1/health')).ok,'FastAPI');
  start(process.execPath,['dist/main.js'],apiDir,env,'resume-api.log');await waitFor(async()=> (await fetch(origin+'/api/v1/health/ready')).ok,'Nest');
  const {chromium}=require(join(process.env.USERPROFILE!,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
  browser=await chromium.launch({channel:'msedge',headless:true});const context=await browser.newContext({viewport:{width:1440,height:1000}});
  await context.addCookies([{name:'fedhealth_session',value:token,url:origin+'/api/v1',httpOnly:true,sameSite:'Strict'}]);
  const page=await context.newPage(),errors:string[]=[];page.on('pageerror',(e:Error)=>errors.push(e.message));
  const snap=async(name:string)=>page.screenshot({path:join(out,name),fullPage:true});
  if(completionOnly){
    // New test-only accounts; credentials remain in memory and never enter argv/logs.
    const email=`completion-${randomBytes(5).toString('hex')}@example.test`,password=randomBytes(24).toString('base64url');
    await db.query('INSERT INTO users(email,"passwordHash","firstName","lastName",role) VALUES ($1,$2,$3,$4,$5)',[email,await bcrypt.hash(password,10),'Completion','Test','admin']);
    const request=async(path:string,method='GET',body?:any,cookie?:string)=>fetch(origin+'/api/v1'+path,{method,headers:{Origin:origin,'X-FedHealth-Client':'web',...(cookie?{Cookie:cookie}:{}),...(body&&!(body instanceof FormData)?{'Content-Type':'application/json'}:{})},body:body instanceof FormData?body:body?JSON.stringify(body):undefined});
    const login=async()=>{const r=await request('/auth/login','POST',{email,password});assert.equal(r.status,201);return r.headers.get('set-cookie')!.split(';')[0];};
    let cookie=await login();result.checks.real_login=true;
    assert.equal((await request('/datasets')).status,401);
    const schema='Pregnancies,Glucose,BloodPressure,SkinThickness,Insulin,BMI,DiabetesPedigreeFunction,Age,Outcome';
    const csv=schema+'\n'+Array.from({length:40},(_,i)=>`${i%4},${90+i},72,22,80,${23+i/10},0.4,${25+i},${i%2}`).join('\n');
    const upload=async(contents:string,name:string)=>{const form=new FormData();form.set('file',new Blob([contents],{type:'text/csv'}),name+'.csv');form.set('name',name);form.set('description','Fictional completion-test records');const r=await request('/datasets','POST',form,cookie);assert.equal(r.status,201);return (await r.json()).id;};
    const valid=await upload(csv,'fictional-completion'),invalid=await upload('wrong,header\n1,2','invalid-completion');
    const getDataset=async(id:string)=>(await request('/datasets/'+id,'GET',undefined,cookie)).json();
    await waitFor(async()=> (await getDataset(valid)).status==='valid','valid CSV');
    await waitFor(async()=> (await getDataset(invalid)).status==='invalid','invalid CSV');
    const stored=await db.query('SELECT "csvBytes" FROM datasets WHERE id=$1',[valid]);assert(Buffer.from(stored.rows[0].csvBytes).equals(Buffer.from(csv)));
    result.checks.valid_invalid_csv_and_preserved_bytes=true;
    assert.equal((await request('/auth/logout','POST',undefined,cookie)).status,201);cookie=await login();
    assert.equal((await getDataset(valid)).status,'valid');result.checks.dataset_after_logout_login=true;
    const personal={email:`personal-${randomBytes(5).toString('hex')}@example.test`,password:randomBytes(24).toString('base64url'),firstName:'Personal',lastName:'Test'};
    const rejected=await request('/auth/register','POST',{...personal,role:'admin'});assert.equal(rejected.status,400);
    const registered=await request('/auth/register','POST',personal);assert.equal(registered.status,201);
    const personalCookie=registered.headers.get('set-cookie')!.split(';')[0];
    for(const path of ['/datasets','/models','/federations'])assert.equal((await request(path,'GET',undefined,personalCookie)).status,403);
    result.checks.personal_role_isolation_and_no_self_promotion=true;
    // Verify a real custom-format backup in a NEW isolated restore DB. No drops.
    const runTag=Date.now().toString(),dump=join(out,`completion-backup-${runTag}.dump`),restoreName='fedhealth_completion_restore_'+randomBytes(4).toString('hex');
    const pgEnv={...env,PGHOST:'127.0.0.1',PGPORT:String(pgPort),PGUSER:dbUser};
    await done(start(join(pgBin,'pg_dump.exe'),['-Fc','--no-owner','--no-acl','-f',dump,'fedhealth_iraqi_integration'],apiDir,pgEnv,'backup-restore.log'));
    await done(start(join(pgBin,'createdb.exe'),[restoreName],apiDir,pgEnv,'backup-restore.log'));
    await done(start(join(pgBin,'pg_restore.exe'),['--exit-on-error','--no-owner','--no-acl','-d',restoreName,dump],apiDir,pgEnv,'backup-restore.log'));
    const restored=new Client({connectionString:`postgresql://${dbUser}@127.0.0.1:${pgPort}/${restoreName}`});await restored.connect();
    const counts:any={};for(const table of ['users','datasets','ml_models','federation_sessions','predictions','migrations']){
      const a=await db.query(`SELECT count(*)::int AS n FROM ${table}`),b=await restored.query(`SELECT count(*)::int AS n FROM ${table}`);assert.equal(a.rows[0].n,b.rows[0].n);counts[table]=a.rows[0].n;
    }
    const recovered=await restored.query('SELECT "csvBytes" FROM datasets WHERE id=$1',[valid]);assert(Buffer.from(recovered.rows[0].csvBytes).equals(Buffer.from(csv)));
    const originalRounds=await db.query('SELECT rounds FROM federation_sessions ORDER BY id'),restoredRounds=await restored.query('SELECT rounds FROM federation_sessions ORDER BY id');assert.deepEqual(originalRounds.rows,restoredRounds.rows);await restored.end();
    result.checks.isolated_custom_backup_restore={counts,dump_sha256:createHash('sha256').update(await readFile(dump)).digest('hex'),verified_csv_bytes:true,production_backup:false};
    result.status='passed';
    try{await writeFile(join(out,`completion-preserved-${runTag}.json`),await readFile(join(out,'completion-20261206-result.json')));}catch{}
    await writeFile(join(out,'completion-20261206-result.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result,null,2));return;
  }
  if(xaiOnly){
    // Test-only activation of the retained candidate. No federation is rerun.
    await db.query('UPDATE ml_models SET "isActive"=true,"isReleased"=true WHERE "modelId"=$1',[previous.model_id]);
    await page.goto(origin+'/assess');await page.getByText('Iraqi dataset measurements',{exact:true}).waitFor();
    await page.locator('form').getByRole('button').first().click();
    const prediction=page.waitForResponse((r:any)=>r.url().endsWith('/api/v1/predictions/iraqi')&&r.request().method()==='POST');
    await page.locator('form button[type=submit]').click();assert.equal((await prediction).status(),201);
    const request=page.waitForResponse((r:any)=>/\/predictions\/[^/]+\/explanation$/.test(r.url())&&r.request().method()==='POST');
    await page.getByRole('button',{name:'Explain prediction',exact:true}).click();const response=await request;
    assert.equal(response.status(),201);const explanation=await response.json();assert.equal(explanation.model_id,previous.model_id);
    assert.equal(explanation.contributions.length,11);assert(explanation.additivity_error<1e-7);assert.equal(explanation.background_size,16);
    await page.getByText('Global importance on the frozen held-out cohort',{exact:true}).click();
    await page.getByText('Explanation provenance and numerical check',{exact:true}).click();
    await page.getByText(explanation.model_sha256,{exact:false}).waitFor();
    await snap('xai-assessment-20261206.png');
    const download=page.waitForEvent('download');await page.getByRole('button',{name:'Download explanation',exact:true}).click();
    await (await download).saveAs(join(out,'xai-browser-download-20261206.json'));
    assert.deepEqual(errors,[]);
    await db.query('UPDATE ml_models SET "isActive"=false,"isReleased"=false WHERE "modelId"=$1',[previous.model_id]);
    result.status='passed';result.checks={saved_assessment_shap_http:true,eleven_raw_clinical_groups:true,training_reference_size:16,
      additivity_error:explanation.additivity_error,model_sha256:explanation.model_sha256,browser_export:true,browser_uncaught_errors:0,
      candidate_returned_inactive:true,no_retraining:true};
    result.windows_service_memory=await serviceMemory();
    await writeFile(join(out,'xai-browser-20261206-result.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result,null,2));return;
  }
  await page.goto(origin+'/federation?session='+previous.session_id);
  await page.getByRole('heading',{name:'Final held-out results'}).waitFor();await page.getByText('All 6081 parameters verified',{exact:false}).waitFor();
  await snap('06-resumed-federation.png');result.checks.frontend_all_parameter_inspector=true;
  await page.goto(origin+'/models');await page.getByRole('table').getByText(previous.model_id,{exact:true}).waitFor();
  await page.getByText('Model and evaluation provenance',{exact:true}).click();await snap('07-model-provenance.png');result.checks.frontend_registry_provenance=true;
  await page.goto(origin+'/assess');await page.getByText('Iraqi dataset measurements',{exact:true}).waitFor();
  await page.locator('form').getByRole('button').first().click();
  const assessment=page.waitForResponse((r:any)=>r.url().endsWith('/api/v1/predictions/iraqi')&&r.request().method()==='POST');
  await page.locator('form button[type=submit]').click();assert.equal((await assessment).status(),201);await page.getByText('Research estimate',{exact:true}).waitFor();
  await snap('08-iraqi-assessment.png');result.checks.frontend_iraqi_assessment=true;
  await page.goto(origin+'/batch-test');
  for(const mode of ['csv','zip']){
   if(mode==='zip')await page.getByRole('radio',{name:'Grouped CSVs in a ZIP'}).check();
   await page.locator('#batch-file').setInputFiles(join(out,mode==='csv'?'batch.csv':'groups.zip'));
   const response=page.waitForResponse((r:any)=>r.url().endsWith('/api/v1/predictions/batch')&&r.request().method()==='POST');
   await page.getByRole('button',{name:'Run batch test',exact:true}).click();const r=await response;assert.equal(r.status(),201);const content=await r.json();
   assert.equal(content.overall.rows,24);assert.equal(content.input_profile,'iraqi-clinical-v1');assert('negative_f1' in content.overall.metrics);
   await page.getByRole('heading',{name:'Results for these uploaded records'}).waitFor();await page.getByText('Minority F1',{exact:true}).waitFor();
   await snap(`09-${mode}-predictions.png`);result.checks[`frontend_${mode}_batch_classwise_metrics`]=true;
  }
  assert.deepEqual(errors,[]);result.checks.browser_uncaught_errors=0;result.status='passed';
  // Browser serving checks are finished. Keep this research candidate inactive.
  await db.query('UPDATE ml_models SET "isActive"=false,"isReleased"=false WHERE "modelId"=$1',[previous.model_id]);
  const {rows:[candidate]}=await db.query('SELECT "isActive","isReleased" FROM ml_models WHERE "modelId"=$1',[previous.model_id]);
  assert.equal(candidate.isActive,false);assert.equal(candidate.isReleased,false);result.checks.final_candidate_inactive=true;
  await writeFile(join(out,'frontend-resume-result.json'),JSON.stringify(result,null,2));
  const {error,...prior}=previous;const combined={...prior,status:'passed',checks:{...previous.checks,...result.checks},
    provenance_note:'Initial end-to-end run completed training/registration/restarts. Remaining UI checks resumed from the same retained database/checkpoint; no retraining.',
    frontend_verification:'frontend-resume-result.json'};
  await writeFile(join(out,'combined-final-result.json'),JSON.stringify(combined,null,2));console.log(JSON.stringify({status:'passed',checks:result.checks,evidence:out},null,2));
 }catch(e){result.status='failed';result.error=(e as Error).message;await writeFile(join(out,xaiOnly?'xai-browser-20261206-result.json':'frontend-resume-result.json'),JSON.stringify(result,null,2));console.error(result.error);process.exitCode=1;}
 finally{if(xaiOnly&&db)await db.query('UPDATE ml_models SET "isActive"=false,"isReleased"=false WHERE "modelId"=$1',[previous.model_id]).catch(()=>{});await browser?.close();await db?.end();for(const p of processes)await stop(p);if(pgStarted)await done(start(join(pgBin,'pg_ctl.exe'),['-D',cluster,'-m','fast','-w','stop'],apiDir,env,'resume-setup.log'));}
}
main().catch(e=>{console.error(e.message);process.exitCode=1;});
