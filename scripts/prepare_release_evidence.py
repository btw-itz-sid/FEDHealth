"""Copy immutable publication evidence into a Git-safe documentation directory.

No fitting, metric recalculation, checkpoint copying or database access.
"""
from pathlib import Path
import hashlib,json,shutil

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'output/FedHealth-Final-Publication-Package'
DEST=ROOT/'docs/publication/final-20261206'
RUNS=ROOT/'backend/ml-service/research/runs'
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    if DEST.exists():raise SystemExit('Refusing to overwrite published evidence')
    manifest=json.loads((SOURCE/'PACKAGE_MANIFEST.json').read_text(encoding='utf8'))
    for item in manifest['files']:
        path=SOURCE/item['path']
        assert digest(path)==item['sha256'] and path.stat().st_size==item['bytes']
    for path in SOURCE.rglob('*'):
        if not path.is_file():continue
        assert path.suffix.lower() in {'.md','.json','.csv','.pdf','.svg','.png','.jpg'}
        assert path.stat().st_size<5*1024*1024
        target=DEST/path.relative_to(SOURCE);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,target)
    mapping=[
        ('iraqi-matched-v1-20261206/results.json','iraqi-matched-v1-20261206.json'),
        ('iraqi-matched-v1-20261206/metrics.csv','iraqi-matched-v1-20261206.csv'),
        ('iraqi-dp-v1-20261206/results.json','iraqi-dp-v1-20261206.json'),
        ('iraqi-dp-v1-20261206/convergence.json','iraqi-dp-convergence-20261206.json'),
        ('iraqi-shap-v1-20261206/shap-values.csv','iraqi-shap-attributions-20261206.csv')]
    copied=[]
    for source,name in mapping:
        src=RUNS/source;target=ROOT/'docs/benchmarks'/name
        if target.exists():raise FileExistsError(target)
        shutil.copy2(src,target);copied.append({'source':source,'destination':str(target.relative_to(ROOT)),'sha256':digest(target)})
    shap=json.loads((RUNS/'iraqi-shap-v1-20261206/results.json').read_text(encoding='utf8'))
    # Raw clinical input fields are omitted; attribution vectors are research output.
    for example in shap['examples'].values():example.pop('features',None)
    shap['publication_filter']='Clinical input fields omitted; original immutable research artifact retained locally. SHAP CSV contains attributions, not patient measurements.'
    (ROOT/'docs/benchmarks/iraqi-shap-results-20261206.json').write_text(json.dumps(shap,indent=2),encoding='utf8')
    (DEST/'README.md').write_text('''# Final FedHealth publication evidence

This directory preserves the verified publication package prepared at commit `fc5a2e3`.
It is research evidence, not a clinically validated diagnostic product or a superiority certificate.

- [Research overview](FINAL_RESEARCH_EVIDENCE.md)
- [Complete metrics CSV](COMPLETE_RESULTS.csv) and [JSON](COMPLETE_RESULTS.json)
- [Methodology](MODEL_METHODOLOGY.md), [dataset/preprocessing](DATASET_AND_PREPROCESSING.md)
- [DP/noise-utility scope and negative results](DIFFERENTIAL_PRIVACY_RESULTS.md)
- [Statistical uncertainty](STATISTICAL_ANALYSIS.md) and [limitations](LIMITATIONS.md)
- [22-page figure PDF](PUBLICATION_FIGURES.pdf), plus PNG/JPG/SVG files in `figures/`
- [Reproducibility commands](REPRODUCIBILITY_GUIDE.md)
- [Preserved model paths/hashes](PRESERVED_MODEL_MANIFEST.json)

The original package files are unchanged and their SHA-256 manifest is retained. Its status documents are frozen snapshots from preparation, so consult [the current release report](../../releases/final-20261206.md) for later regression, Linux CI, backup and deployment status. The original local ZIP is preserved; another duplicate ZIP is deliberately not stored in Git.

No raw CSV datasets, model checkpoints, clinical SHAP background records, secrets or database dumps are included. Source-row indices in the public evaluation score tables are positional research identifiers, not patient IDs. `docs/benchmarks/iraqi-shap-attributions-20261206.csv` contains SHAP contributions (probability units), not the corresponding raw measurements. Sanitized SHAP example JSON omits raw clinical input fields.

The primary IID row and HTTP row refer to the same checkpoint. Five-fold procedure scores, exported fold-0 scores and actual HTTP network scores must stay distinct. All three DP candidates failed minority classification at the frozen cutoff; their RDP numbers are reference-accountant outputs, not an established end-to-end privacy guarantee.
''',encoding='utf8')
    (DEST/'PUBLICATION_COPY_PROVENANCE.json').write_text(json.dumps({'preserved_commit':'fc5a2e3e972007d864581dbb2b376f6568d3af15','original_manifest_sha256':digest(SOURCE/'PACKAGE_MANIFEST.json'),'benchmark_copies':copied,'research_metrics_changed':False,'models_retrained':False},indent=2),encoding='utf8')
    print(json.dumps({'publication_files':sum(p.is_file() for p in DEST.rglob('*')),'publication_bytes':sum(p.stat().st_size for p in DEST.rglob('*') if p.is_file()),'metrics_changed':False,'retrained':False}))
if __name__=='__main__':main()
