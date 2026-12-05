"""Prepare a private, inactive candidate locally. Does not connect to a database."""
import sys,json,hashlib,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend/ml-service'))
from app.services import prediction_service,iraqi_explainability as xai

def main():
    evidence=json.loads((ROOT/'backend/ml-service/research/runs/iraqi-shap-v1-20261206/results.json').read_text(encoding='utf8'))
    mid=evidence['model_id'];source=ROOT/'tmp/iraqi-real-stack-EPO6ti/models'/mid
    out=ROOT/'output/private-release/iraqi-20261206'
    if out.exists():raise SystemExit('Refusing to overwrite a private release candidate')
    target=out/mid;target.mkdir(parents=True)
    digest=hashlib.sha256((source/'pipeline.joblib').read_bytes()).hexdigest()
    assert digest==evidence['model_sha256']
    shutil.copy2(source/'pipeline.joblib',target/'pipeline.joblib')
    meta=json.loads((source/'metadata.json').read_text(encoding='utf8'))
    refs=ROOT/'backend/ml-service/app/resources/explainability'
    meta['explainability_reference']=json.loads((refs/'iraqi-network-v2-reference.json').read_text(encoding='utf8'))
    meta['explainability_summary']=json.loads((refs/'iraqi-network-v2-summary.json').read_text(encoding='utf8'))
    (target/'metadata.json').write_text(json.dumps(meta,indent=2),encoding='utf8')
    prediction_service.MODELS_DIR=out;xai.REFERENCE_DIR=out/'no-static-reference'
    case=evidence['examples']['false_negative']
    explanation=xai.explain(case['features'],mid,meta['model_version'],round(case['probability'],6),case['prediction'])
    assert explanation['additivity_error']<1e-7 and len(explanation['contributions'])==11
    manifest={'model_id':mid,'model_version':meta['model_version'],'pipeline_sha256':digest,'status':'inactive_private_candidate',
        'database_contacted':False,'static_reference_required':False,'metadata_reference_reload_verified':True,
        'explanation_additivity_error':explanation['additivity_error'],
        'files':[{'path':str(p.relative_to(ROOT)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in target.iterdir()],
        'warning':'Contains public clinical reference rows and trusted pickle checkpoint. Keep out of Git and publication ZIP. Registration/release requires separate owner approval and verified production backup.'}
    (out/'candidate-manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')
    print(json.dumps({k:v for k,v in manifest.items() if k!='files'},indent=2))

if __name__=='__main__':main()
