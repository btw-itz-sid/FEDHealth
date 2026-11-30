/** Full private source snapshot -> encrypted bundle -> isolated loopback restore.
 * Never restores into the configured source DB or changes a source record.
 * Credentials and backup plaintext are not written to the evidence report.
 */
import 'reflect-metadata';
import { config } from 'dotenv';
import { DataSource } from 'typeorm';
import { createHash, randomBytes } from 'crypto';
import { rootCertificates } from 'tls';
import { spawn, ChildProcess } from 'child_process';
import { createServer } from 'net';
import { mkdtemp, mkdir, readFile, writeFile, rm, stat } from 'fs/promises';
import { join, resolve, dirname, basename, isAbsolute } from 'path';
import { tmpdir } from 'os';
import { databaseConnection } from './data-source';
import { sealBackup, openBackup } from '../config/backup-envelope';

const ROOT = resolve(__dirname, '../../../..');
const digest = (bytes: Buffer) => createHash('sha256').update(bytes).digest('hex');
const pause = (ms: number) => new Promise(resolvePause => setTimeout(resolvePause, ms));
const safeEnvironment = (): NodeJS.ProcessEnv => Object.fromEntries(Object.entries(process.env).filter(([name]) =>
  ['PATH','SYSTEMROOT','WINDIR','SYSTEMDRIVE','COMSPEC','PATHEXT','TEMP','TMP','HOME','USERPROFILE','LOCALAPPDATA','APPDATA'].includes(name.toUpperCase())));
async function freePort() {
  const server = createServer(); await new Promise<void>(resolveListen => server.listen(0, '127.0.0.1', resolveListen));
  const port = (server.address() as { port: number }).port;
  await new Promise<void>(resolveClose => server.close(() => resolveClose())); return port;
}
async function command(file: string, args: string[], env: NodeJS.ProcessEnv, input?: Buffer) {
  return new Promise<Buffer>((resolveResult, reject) => {
    const child = spawn(file, args, { env, windowsHide: true, stdio: ['pipe','pipe','pipe'] });
    const chunks: Buffer[] = []; let total = 0;
    child.stdout.on('data', (chunk: Buffer) => { total += chunk.length; if (total > 256 * 1024 * 1024) { child.kill(); reject(new Error('Backup command exceeded its output limit')); } else chunks.push(chunk); });
    child.stderr.resume(); // Never echo private connection details or SQL values.
    child.on('error', () => reject(new Error(`${basename(file)} could not start`)));
    child.on('exit', code => code === 0 ? resolveResult(Buffer.concat(chunks)) : reject(new Error(`${basename(file)} failed (${code})`)));
    child.stdin.on('error', () => {}); child.stdin.end(input);
  });
}
async function healthy(url: string, seconds = 60) {
  for (let attempt = 0; attempt < seconds; attempt++) {
    try { const response = await fetch(url, { signal: AbortSignal.timeout(1500) }); if (response.ok) return; } catch { /* startup */ }
    await pause(1000);
  }
  throw new Error('Isolated restore service did not become ready');
}
async function stopChild(child: ChildProcess) {
  if (child.exitCode !== null || !child.pid) return;
  if (process.platform === 'win32') await command('taskkill.exe', ['/PID', String(child.pid), '/T', '/F'], safeEnvironment()).catch(() => {});
  else child.kill('SIGTERM');
}
async function main() {
  if (!process.argv.includes('--rehearse')) throw new Error('Use --rehearse for an isolated local restore test');
  config({ path: join(ROOT, 'backend/api/.env'), quiet: true });
  config({ path: join(ROOT, '.env'), quiet: true });
  const sourceUrl = process.env.DATABASE_URL;
  if (!sourceUrl || !new URL(sourceUrl).hostname.endsWith('.neon.tech')) throw new Error('Expected the configured Neon source; no source writes are performed');
  const source = new DataSource({ type: 'postgres', ...databaseConnection(sourceUrl) });
  const tools = resolve(process.env.FEDHEALTH_PG_BIN || join(ROOT, 'tmp/tools/pgsql/bin'));
  const binary = (name: string) => join(tools, name + (process.platform === 'win32' ? '.exe' : ''));
  await stat(binary('pg_dump')); await stat(binary('initdb'));
  const folder = await mkdtemp(join(tmpdir(), 'fedhealth-restore-'));
  const cluster = join(folder, 'cluster'), models = join(folder, 'models'), uploads = join(folder, 'uploads');
  const children: ChildProcess[] = [];
  let clusterStarted = false, replica: DataSource | undefined;
  const pgPassword = randomBytes(32).toString('hex'), backupKey = randomBytes(32).toString('hex');
  const report: Record<string, any> = { sourceUntouched: true, target: 'new isolated loopback PostgreSQL', temporaryEncryptionKeyRetained: false };
  const base = safeEnvironment(); const port = await freePort();
  const localEnv = { ...base, PGPASSWORD: pgPassword, PGUSER: 'fedhealth_restore', PGHOST: '127.0.0.1', PGPORT: String(port), PGDATABASE: 'postgres', PGSSLMODE: 'disable' };
  try {
    console.log('Taking a consistent read-only database/artifact snapshot…');
    await source.initialize();
    const reader = source.createQueryRunner(); await reader.connect(); await reader.startTransaction('REPEATABLE READ');
    await reader.query('SET TRANSACTION READ ONLY');
    const [{ snapshot }] = await reader.query('SELECT pg_export_snapshot() AS snapshot');
    const tables: { tablename: string }[] = await reader.query("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename");
    const counts: Record<string, number> = {};
    for (const { tablename } of tables) {
      if (!/^[a-z_][a-z0-9_]*$/.test(tablename)) throw new Error('Unexpected table identifier');
      const [{ count }] = await reader.query(`SELECT count(*)::int AS count FROM "${tablename}"`); counts[tablename] = count;
    }
    const storedModels = await reader.query('SELECT "modelId", "artifactBytes", "artifactMetadata", "isActive" FROM ml_models');
    const storedDatasets = await reader.query('SELECT id, filepath, "csvBytes" FROM datasets');
    const ca = join(folder, 'root-ca.pem'); await writeFile(ca, rootCertificates.join('\n'));
    const connection = new URL(sourceUrl);
    const dumpEnv = { ...base, PGHOST: connection.hostname, PGPORT: connection.port || '5432', PGDATABASE: decodeURIComponent(connection.pathname.slice(1)),
      PGUSER: decodeURIComponent(connection.username), PGPASSWORD: decodeURIComponent(connection.password), PGSSLMODE: 'verify-full', PGSSLROOTCERT: ca };
    const dump = await command(binary('pg_dump'), ['--format=custom', '--no-owner', '--no-acl', `--snapshot=${snapshot}`], dumpEnv);
    const files: { path: string; data: string; sha256: string }[] = [];
    const unavailableHistoricalArtifacts: string[] = [];
    for (const model of storedModels) {
      if (!/^[A-Za-z0-9_-]{1,128}$/.test(model.modelId)) throw new Error('Invalid registered model path');
      const original = resolve(process.env.MODEL_ARTIFACT_DIR || join(ROOT, 'backend/ml-service/models'), model.modelId);
      let bytes: Buffer, metadata: Record<string, any>;
      try {
        bytes = model.artifactBytes || await readFile(join(original, 'pipeline.joblib'));
        metadata = model.artifactMetadata || JSON.parse(await readFile(join(original, 'metadata.json'), 'utf8'));
      } catch (error) {
        if (model.isActive || (error as NodeJS.ErrnoException).code !== 'ENOENT') throw error;
        // Preserve the registry row in the DB dump, and disclose the source gap.
        // Missing historical files cannot be reconstructed by a backup tool.
        unavailableHistoricalArtifacts.push(model.modelId); continue;
      }
      if (metadata.model_id !== model.modelId) throw new Error('Registered model metadata mismatch');
      for (const [name, content] of [['pipeline.joblib', bytes], ['metadata.json', Buffer.from(JSON.stringify(metadata))]] as [string, Buffer][]) {
        files.push({ path: `models/${model.modelId}/${name}`, data: content.toString('base64'), sha256: digest(content) });
      }
    }
    for (const dataset of storedDatasets) {
      let bytes = dataset.csvBytes as Buffer | null;
      if (!bytes) {
        const original = resolve(dataset.filepath);
        const allowed = resolve(process.env.DATASET_UPLOAD_DIR || join(ROOT, 'data/uploads'));
        if (!original.startsWith(allowed + require('path').sep)) throw new Error('Dataset path is outside the configured upload directory');
        bytes = await readFile(original);
      }
      files.push({ path: `uploads/${dataset.id}.csv`, data: bytes!.toString('base64'), sha256: digest(bytes!) });
    }
    await reader.commitTransaction(); await reader.release(); await source.destroy();
    const content = Buffer.from(JSON.stringify({ version: 1, dump: dump.toString('base64'), files, counts }));
    const encrypted = sealBackup(content, backupKey);
    const archive = join(folder, 'private-backup.fhbk'); await writeFile(archive, encrypted, { mode: 0o600 });
    const restored = JSON.parse(openBackup(await readFile(archive), backupKey).toString());
    if (digest(Buffer.from(restored.dump, 'base64')) !== digest(dump)) throw new Error('Database backup checksum mismatch');
    report.encryptedEnvelopeRoundTrip = true; report.databaseDumpSha256 = digest(dump); report.backupBytes = encrypted.length;
    report.tableCounts = counts; report.registeredModels = storedModels.length; report.uploadedDatasets = storedDatasets.length;
    report.unavailableHistoricalArtifacts = unavailableHistoricalArtifacts;
    report.archivedModelArtifacts = storedModels.length - unavailableHistoricalArtifacts.length;
    console.log('Restoring the encrypted bundle into a fresh local PostgreSQL cluster…');
    const passwordFile = join(folder, 'init-password');
    await writeFile(passwordFile, pgPassword + '\n', { mode: 0o600 });
    try {
      await command(binary('initdb'), ['-D', cluster, '-U', 'fedhealth_restore', '--auth=scram-sha-256', `--pwfile=${passwordFile}`, '--encoding=UTF8', '--locale=C'], base);
    } finally { await rm(passwordFile, { force: true }); }
    clusterStarted = true; // Also stop this cluster if startup times out after spawning it.
    await command(binary('pg_ctl'), ['-D', cluster, '-l', join(folder, 'postgres.log'), '-o', `-h 127.0.0.1 -p ${port}`, '-w', 'start'], base);
    await command(binary('createdb'), ['fedhealth_restore_test'], localEnv);
    await command(binary('pg_restore'), ['--exit-on-error', '--no-owner', '--no-acl', '-d', 'fedhealth_restore_test'], localEnv, Buffer.from(restored.dump, 'base64'));
    process.env.ALLOW_LOCAL_DATABASE = '1';
    const targetUrl = `postgresql://fedhealth_restore:${pgPassword}@127.0.0.1:${port}/fedhealth_restore_test`;
    replica = new DataSource({ type: 'postgres', ...databaseConnection(targetUrl) }); await replica.initialize();
    for (const [table, count] of Object.entries(counts)) {
      const [actual] = await replica.query(`SELECT count(*)::int AS count FROM "${table}"`);
      if (actual.count !== count) throw new Error(`Restored row count mismatch for ${table}`);
    }
    for (const file of restored.files) {
      const target = resolve(folder, file.path);
      if (!target.startsWith(folder + require('path').sep) || isAbsolute(file.path)) throw new Error('Unsafe backup file path');
      const bytes = Buffer.from(file.data, 'base64'); if (digest(bytes) !== file.sha256) throw new Error('Artifact checksum mismatch');
      await mkdir(dirname(target), { recursive: true }); await writeFile(target, bytes, { mode: 0o600 });
    }
    await mkdir(models, { recursive: true }); await mkdir(uploads, { recursive: true });
    for (const dataset of storedDatasets) await replica.query('UPDATE datasets SET filepath=$1 WHERE id=$2', [join(uploads, dataset.id + '.csv'), dataset.id]);
    report.allTableCountsMatched = true; report.allFileChecksumsMatched = true;
    const mlPort = await freePort(), apiPort = await freePort(), serviceKey = randomBytes(32).toString('hex');
    const mlEnv = { ...base, NODE_ENV:'test', ML_SERVICE_KEY:serviceKey, MODELS_DIR:models, DATA_DIR:folder, ARTIFACTS_DIR:join(folder,'artifacts'), OMP_NUM_THREADS:'1', OPENBLAS_NUM_THREADS:'1' };
    const ml = spawn(join(ROOT, 'backend/ml-service/.venv/Scripts/python.exe'), ['-m','uvicorn','app.main:app','--host','127.0.0.1','--port',String(mlPort)],
      { cwd:join(ROOT,'backend/ml-service'),env:mlEnv,windowsHide:true,stdio:'ignore' }); children.push(ml);
    const mlOrigin = `http://127.0.0.1:${mlPort}`; await healthy(`${mlOrigin}/api/v1/health`);
    const apiEnv = { ...base, NODE_ENV:'test', DATABASE_URL:targetUrl, ALLOW_LOCAL_DATABASE:'1', JWT_SECRET:randomBytes(32).toString('hex'), ML_SERVICE_KEY:serviceKey,
      ML_SERVICE_URL:mlOrigin, API_PORT:String(apiPort), ARTIFACT_STORAGE:'database', MODEL_ARTIFACT_DIR:models, DATASET_UPLOAD_DIR:uploads, SERVE_FRONTEND:'false' };
    const api = spawn(process.execPath, [join(ROOT,'backend/api/dist/main.js')], { cwd:folder,env:apiEnv,windowsHide:true,stdio:'ignore' }); children.push(api);
    const origin = `http://127.0.0.1:${apiPort}`; await healthy(`${origin}/api/v1/health/ready`); report.isolatedApiAndMlReady = true;
    const email = process.env.FEDHEALTH_ADMIN_EMAIL, password = process.env.FEDHEALTH_ADMIN_PASSWORD;
    if (!email || !password) throw new Error('Provide existing administrator credentials through the environment to verify restored login/history');
    const login = await fetch(`${origin}/api/v1/auth/login`, { method:'POST', headers:{'Content-Type':'application/json','X-FedHealth-Client':'web'}, body:JSON.stringify({email,password}) });
    if (!login.ok) throw new Error('Restored administrator login failed');
    const cookie = login.headers.getSetCookie().map(value=>value.split(';')[0]).join('; ');
    const headers = {Cookie:cookie,'Content-Type':'application/json','X-FedHealth-Client':'web'};
    const infoResponse = await fetch(`${origin}/api/v1/predictions/model-info`,{headers});
    if (!infoResponse.ok) throw new Error('Restored active model is unavailable');
    const info = await infoResponse.json(); report.restoredModelId=info.modelId; report.restoredInputProfile=info.inputProfile;
    const clinical = info.inputProfile==='clinical-demographic-v1';
    const features = clinical ? {gender:'Female',age:35,hypertension:0,heart_disease:0,smoking_history:'never',bmi:24,HbA1c_level:5,blood_glucose_level:110} :
      {Pregnancies:1,Glucose:89,BloodPressure:66,SkinThickness:23,Insulin:94,BMI:24.2,DiabetesPedigreeFunction:.167,Age:21};
    const predictionResponse = await fetch(`${origin}/api/v1/predictions${clinical?'/clinical':''}`,{method:'POST',headers,body:JSON.stringify({...features,modelId:info.modelId})});
    if (!predictionResponse.ok) throw new Error('Restored model could not serve a synthetic assessment');
    const assessment = await predictionResponse.json();
    const history = await fetch(`${origin}/api/v1/predictions/${assessment.id}`,{headers});
    if (!history.ok || (await history.json()).modelVersion !== info.modelVersion) throw new Error('Restored assessment version/history mismatch');
    report.loginRetained=true; report.syntheticAssessmentAndHistoryVerified=true; report.predictionProbability=assessment.probability;
    report.status=unavailableHistoricalArtifacts.length ? 'passed-with-source-artifact-gaps' : 'passed'; report.scope='Source read-only snapshot; all table rows and available files restored; actual isolated API/ML login, inference and history. Missing historical source artifacts are listed explicitly. Not a public failover or a durable retained backup.';
    const output=join(ROOT,'tmp',`database-restore-${new Date().toISOString().replace(/[:.]/g,'-')}`); await mkdir(output,{recursive:true});
    await writeFile(join(output,'evidence.json'),JSON.stringify(report,null,2)); console.log(JSON.stringify({status:report.status,evidence:join(output,'evidence.json'),tables:Object.keys(counts).length,models:storedModels.length,missingHistoricalArtifacts:unavailableHistoricalArtifacts.length}));
  } finally {
    for (const child of children.reverse()) await stopChild(child);
    if (replica?.isInitialized) await replica.destroy(); if (source.isInitialized) await source.destroy();
    if (clusterStarted) await command(binary('pg_ctl'),['-D',cluster,'-m','fast','-w','stop'],base);
    // Only this task-created directory under the OS temporary root is removed.
    if (dirname(resolve(folder)) !== resolve(tmpdir()) || !basename(folder).startsWith('fedhealth-restore-')) throw new Error('Temporary cleanup path is outside the restore workspace');
    await rm(folder,{recursive:true,force:true});
  }
}
main().catch(error=>{ console.error(`Restore rehearsal failed: ${error instanceof Error ? error.message.replace(/postgres(?:ql)?:\/\/\S+/g,'[redacted connection]') : 'unknown error'}`); process.exitCode=1; });
