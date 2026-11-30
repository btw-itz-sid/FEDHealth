"""Prepare the frozen, deduplicated public Kaggle cohort for four local clients."""
import hashlib
import json
from pathlib import Path
from benchmark_kaggle_federation import prepare, ROOT


if __name__ == '__main__':
    source, raw, clean, hospitals, conflicts = prepare()
    output = ROOT / 'tmp/kaggle-four-hospital'
    output.mkdir(exist_ok=True, parents=True)
    files = []
    for index, frame in enumerate(hospitals):
        target = output / f'hospital_{"abcd"[index]}_clinical.csv'
        frame.to_csv(target, index=False)
        files.append({'file': target.name, 'rows': len(frame), 'sha256': hashlib.sha256(target.read_bytes()).hexdigest()})
    manifest = {'mode': 'kaggle_clinical_disjoint_public_partitions', 'protocol': 'clinical-poly-logreg-v1',
                'sourceSha256': hashlib.sha256(source.read_bytes()).hexdigest(), 'rawRows': len(raw),
                'uniqueNonconflictingRows': len(clean), 'conflictingRowsRemoved': conflicts, 'seed': 42,
                'note': 'Four simulated hospitals from one public source. No redistribution of CSVs in Git.', 'files': files}
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf8')
    print(json.dumps(manifest, indent=2))
