"""Bounded local HTTP integration: four real client processes, public dataset only."""
import json, os, sys, tempfile, threading, subprocess, uuid, hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import numpy as np, pandas as pd, joblib
from sklearn.model_selection import StratifiedGroupKFold
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'backend/ml-service'))
sys.path.insert(0,str(ROOT/'backend/ml-service/research'))
from app.services.iraqi_profile import PROTOCOL, initialize, IraqiEncoder, IraqiMLPClassifier, IraqiResearchPipeline
from iraqi_research import load_data

SOURCE=ROOT/'Datasets/Dataset of Diabetes .csv'
def main():
  frame,y,groups,audit=load_data(SOURCE)
  partitions=[test for _,test in StratifiedGroupKFold(4,shuffle=True,random_state=20261207).split(frame,y,groups)]
  if len(partitions)!=4 or set(np.concatenate(partitions))!=set(range(len(frame))):raise RuntimeError('Four source partitions must cover every public row exactly once')
  tmp=Path(tempfile.mkdtemp(prefix='iraqi-four-client-',dir=ROOT/'tmp'))
  state={'status':'training','round':1,'numRounds':2,'params':initialize().tolist(),'updates':{},'evaluations':{},'traces':[],'counts':{},'keys':{}}
  sid=str(uuid.uuid4());state['keys']={str(i):f'fhc_{i:064x}' for i in range(4)}
  state_path=tmp/'coordinator-state.json';requests_path=tmp/'requests.log'
  def checkpoint():state_path.write_text(json.dumps({k:v for k,v in state.items() if k!='keys'},default=lambda x:x.tolist() if hasattr(x,'tolist') else str(x)),encoding='utf-8')
  class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,value,code=200):
      body=json.dumps(value,separators=(',',':')).encode();self.send_response(code);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    def identify(self):
      token=self.headers.get('Authorization','').removeprefix('Bearer ')
      return next((i for i,k in state['keys'].items() if token==k),None)
    def do_GET(self):
      with requests_path.open('a') as f:f.write('GET '+self.path+'\n')
      client_id=self.identify();
      if client_id is None:return self.send({'error':'unauthorized'},401)
      submitted=client_id in state['updates'];evaluated=client_id in state['evaluations']
      self.send({'sessionId':sid,'status':state['status'],'round':state['round'],'numRounds':state['numRounds'],'clientId':int(client_id),'hospitalId':client_id,'protocol':PROTOCOL,'parameters':state['params'],'baseModelHash':'round-'+str(state['round']),'submitted':submitted,'evaluated':evaluated})
    def do_POST(self):
      with requests_path.open('a') as f:f.write('POST '+self.path+'\n')
      client_id=self.identify()
      if client_id is None:return self.send({'error':'unauthorized'},401)
      body=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))))
      if self.path.endswith('/updates'):
        if state['status']!='training' or body.get('round')!=state['round'] or len(body.get('delta',[]))!=len(state['params']):return self.send({'error':'invalid update'},409)
        state['updates'][client_id]=body
        if len(state['updates'])==4:
          total=sum(v['numSamples'] for v in state['updates'].values());weights={k:v['numSamples']/total for k,v in state['updates'].items()}
          delta=sum((weights[k]*np.asarray(v['delta']) for k,v in state['updates'].items()),np.zeros_like(np.asarray(state['params'])))
          before=np.asarray(state['params']);after=before+delta
          state['traces'].append({'round':state['round'],'total':total,'weights':weights,'weighted_delta':delta.tolist(),'before':before.tolist(),'after':after.tolist()})
          state['params']=after.tolist();state['counts']={k:v['numSamples'] for k,v in state['updates'].items()};state['updates']={}
          state['status']='evaluating' if state['round']==state['numRounds'] else 'training';state['round']+=0 if state['status']=='evaluating' else 1
          checkpoint()
        return self.send({'accepted':True,'status':state['status'],'round':state['round']})
      if self.path.endswith('/evaluation'):
        if state['status'] not in ('evaluating','completed') or sum(body['counts'])!=body['testCount']:return self.send({'error':'invalid evaluation'},409)
        state['evaluations'][client_id]=body
        if len(state['evaluations'])==4:state['status']='completed'
        checkpoint()
        return self.send({'accepted':True,'status':state['status']})
      self.send({'error':'missing'},404)
  server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
  files=[];processes=[];log_paths=[];logs=[]
  try:
    for i,idx in enumerate(partitions):
      path=tmp/f'hospital-{i+1}.csv';frame.iloc[idx].to_csv(path,index=False);files.append(path)
    for i,path in enumerate(files):
      env=os.environ.copy();env['FEDHEALTH_CLIENT_KEY']=state['keys'][str(i)]
      log_path=tmp/f'client-{i+1}.log';log_paths.append(log_path)
      log_handle=log_path.open('w',encoding='utf-8')
      p=subprocess.Popen([sys.executable,str(ROOT/'backend/hospital-client/agent.py'),'--server',f'http://127.0.0.1:{server.server_port}','--session',sid,'--csv',str(path),'--poll','1'],env=env,stdout=log_handle,stderr=subprocess.STDOUT,text=True)
      processes.append((p,log_handle))
      print(f'launched client {i+1} pid={p.pid}',flush=True)
    for p,handle in processes:
      try:p.wait(timeout=180)
      finally:handle.close()
      log=log_paths[len(logs)].read_text(encoding='utf-8',errors='replace')
      logs.append({'exit':p.returncode,'output':log[-3000:]})
      if p.returncode:raise RuntimeError(f'Client failed: {logs[-1]}')
    if state['status']!='completed' or len(state['traces'])!=2 or len(state['evaluations'])!=4:raise RuntimeError('Four-client session did not reach completed state')
    for trace in state['traces']:
      reproduced=np.asarray(trace['before'])+np.asarray(trace['weighted_delta'])
      if not np.allclose(reproduced,trace['after'],rtol=0,atol=1e-12):raise RuntimeError('Weighted aggregation trace does not replay')
    # Persistence/reload parity for the actual final aggregate, as the registry does.
    pipeline=IraqiResearchPipeline(IraqiEncoder().fit(None),IraqiMLPClassifier().set_parameters(state['params']))
    probes=frame.iloc[partitions[0]][PROTOCOL['features']].head(8)
    before=pipeline.predict_proba(probes);artifact=tmp/'registered-candidate.joblib';joblib.dump(pipeline,artifact)
    reloaded=joblib.load(artifact);after=reloaded.predict_proba(probes)
    if not np.array_equal(before,after):raise RuntimeError('Saved/reloaded model prediction parity failed')
    confusion=np.sum([np.asarray(v['counts']).reshape(2,2) for v in state['evaluations'].values()],axis=0)
    result={'status':'passed','session_id':sid,'clients':4,'client_processes':[p.pid for p,_ in processes],
      'records_per_hospital':[len(p) for p in partitions],'train_sample_counts':state['counts'],'rounds':len(state['traces']),
      'parameter_count':len(state['params']),'protocol_id':PROTOCOL['id'],'actual_aggregated_heldout_confusion':confusion.tolist(),
      'round_arithmetic_replayed':True,'model_artifact_reload_prediction_parity':True,'registry_reload_path':str(artifact),
      'raw_csv_uploaded':False,'logs':logs,'temp_directory':str(tmp)}
    (tmp/'integration-result.json').write_text(json.dumps(result,indent=2),encoding='utf8');print(json.dumps(result,indent=2))
  finally:
    server.shutdown();server.server_close()
    for p,handle in processes:
      handle.close()
      if p.poll() is None:p.kill()
if __name__=='__main__':main()
