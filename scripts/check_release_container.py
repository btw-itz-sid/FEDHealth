"""Exercise the actual Linux API/ML/isolated PostgreSQL stack within 512 MiB.

Only an untrained fictional checkpoint is created. No research training or scores.
CI generates ephemeral credentials; neither credentials nor patient rows are logged.
"""
import csv, hashlib, io, json, math, os, time, uuid, zipfile
from pathlib import Path
from urllib.parse import urlparse
import httpx

def main():
    started=time.perf_counter()
    database=urlparse(os.environ['DATABASE_URL'])
    assert database.hostname in ('127.0.0.1','localhost') and database.path=='/fedhealth_container_release'
    headers={'Origin':'https://release-smoke.invalid','X-FedHealth-Client':'web'}
    client=httpx.Client(base_url='http://127.0.0.1:10000/api/v1',headers=headers,timeout=120)
    def request(method,path,expected=200,**kwargs):
        response=client.request(method,path,**kwargs)
        assert response.status_code==expected, (method,path,response.status_code,response.text[:500])
        return response
    request('GET','/health/ready');request('GET','/models',expected=401)
    assert httpx.get('http://127.0.0.1:10000/login').status_code==200
    login=request('POST','/auth/login',expected=201,json={'email':os.environ['ADMIN_EMAIL'],'password':os.environ['ADMIN_PASSWORD']})
    # Secure production cookies are sent explicitly on this loopback HTTP test only.
    client.headers['Cookie']='fedhealth_session='+login.cookies['fedhealth_session']
    parameters=[.03*math.sin(i*.17) for i in range(6081)]
    response=httpx.post('http://127.0.0.1:8000/api/v1/ml/models/from-federation',
        headers={'X-ML-Service-Key':os.environ['ML_SERVICE_KEY']},timeout=60,
        json={'session_id':str(uuid.uuid4()),'protocol_id':'iraqi-research-mlp-fedavg-v2','parameters':parameters,'num_rounds':13,
              'metrics':{'evaluation_protocol':'fictional_untrained_container_fixture_no_research_scores'}})
    assert response.status_code==200, response.text[:500]
    meta=response.json();model_id=meta['model_id'];folder=Path(os.environ['MODELS_DIR'])/model_id
    digest=hashlib.sha256((folder/'pipeline.joblib').read_bytes()).hexdigest()
    features={'Gender':'F','AGE':46,'Urea':4.2,'Cr':60,'HbA1c':5.3,'Chol':4.5,'TG':1.3,'HDL':1.2,'LDL':2.4,'VLDL':.5,'BMI':25}
    rows=[{**features,'Gender':'M' if i%2 else 'F','AGE':35+i,'HbA1c':4.5+i*.15,'BMI':22+i*.3} for i in range(16)]
    meta['research_context']='CI-only fictional untrained checkpoint; no performance evidence'
    meta['training_config']['ci_fixture']=True
    meta['explainability_reference']={'model_sha256':digest,'protocol_id':'iraqi-research-mlp-fedavg-v2',
        'feature_names':list(features),'training_test_group_overlap':0,
        'background':[[float(row[key]=='M') if key=='Gender' else row[key] for key in features] for row in rows],
        'fixture_notice':'Entirely fictional background for transport/additivity checks; no clinical evidence'}
    (folder/'metadata.json').write_text(json.dumps(meta),encoding='utf8')
    request('POST','/models/sync',expected=201)
    models=request('GET','/models?limit=100').json()
    model=next(m for m in models['items'] if m['modelId']==model_id)
    assert not model['isActive'] and not model['isReleased']
    identifier=model['id']
    request('POST',f'/models/{identifier}/release',expected=201,json={'released':True,'reason':'Isolated CI fictional checkpoint smoke test'})
    # Only the loopback disposable CI database is affected, never a research or production model.
    request('POST',f'/models/{identifier}/activate',expected=201,json={'reason':'Isolated CI untrained fictional default; no production activation'})
    assessment=request('POST','/predictions/iraqi',expected=201,json={**features,'modelId':model_id}).json()
    explanation=request('POST',f'/predictions/{assessment["id"]}/explanation',expected=201).json()
    assert explanation['model_sha256']==digest and len(explanation['contributions'])==11
    assert explanation['additivity_error']<1e-7
    buffer=io.StringIO();writer=csv.DictWriter(buffer,fieldnames=[*features,'CLASS']);writer.writeheader()
    writer.writerows([{**rows[0],'CLASS':'N'},{**rows[1],'CLASS':'Y'}]);content=buffer.getvalue().encode()
    archive=io.BytesIO()
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('hospital-a.csv',content);z.writestr('hospital-b.csv',content)
    for filename,payload,kind in [('fictional.csv',content,'text/csv'),('fictional.zip',archive.getvalue(),'application/zip')]:
        batch=request('POST','/predictions/batch',expected=201,data={'modelId':model_id},files={'file':(filename,payload,kind)}).json()
        assert batch['input_profile']=='iraqi-clinical-v1' and 'negative_f1' in batch['overall']['metrics']
    cgroup=Path('/sys/fs/cgroup/memory.peak')
    print(json.dumps({'status':'passed','scope':'Actual Linux NestJS/FastAPI/PostgreSQL; fictional untrained checkpoint only',
        'architecture':[61,64,32,1],'parameters':6081,'auth':True,'migrations_on_isolated_database':True,
        'registry_and_release':True,'schema_specific_prediction':True,'csv_zip_predictions':True,
        'shap_model_hash_verified':True,'shap_additivity_max_error':explanation['additivity_error'],
        'cgroup_peak_bytes':int(cgroup.read_text()) if cgroup.exists() else None,
        'duration_seconds':time.perf_counter()-started,'research_models_retrained':False},indent=2))
if __name__=='__main__':main()
