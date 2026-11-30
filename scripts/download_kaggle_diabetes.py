"""Download the public Kaggle source, without credentials or redistributing CSVs."""
import hashlib
import json
from pathlib import Path
import urllib.request
import zipfile
import io

ROOT = Path(__file__).resolve().parents[1]
SLUG = 'iammustafatz/diabetes-prediction-dataset'
URL = f'https://www.kaggle.com/api/v1/datasets/download/{SLUG}?datasetVersionNumber=1'


def main():
    request = urllib.request.Request(URL, headers={'User-Agent': 'FedHealth-Research/1.0'})
    with urllib.request.urlopen(request, timeout=90) as response:
        payload = response.read(50 * 1024 * 1024 + 1)
    if len(payload) > 50 * 1024 * 1024:
        raise ValueError('Unexpected download size')
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = archive.namelist()
        if names != ['diabetes_prediction_dataset.csv']:
            raise ValueError('Unexpected archive files; inspect before using this version')
        if archive.getinfo(names[0]).file_size > 50 * 1024 * 1024:
            raise ValueError('Unexpected CSV size')
        csv = archive.read(names[0])
    target = ROOT / 'data' / 'kaggle_diabetes_prediction.csv'
    if target.exists() and target.read_bytes() != csv:
        raise ValueError('Existing source differs; preserve and review it before replacing')
    target.write_bytes(csv)
    metadata_url = f'https://www.kaggle.com/api/v1/datasets/view/{SLUG}'
    with urllib.request.urlopen(metadata_url, timeout=40) as response:
        metadata = json.load(response)
    provenance = {'source': f'https://www.kaggle.com/datasets/{SLUG}', 'version': 1,
                  'downloadUrl': URL, 'sha256': hashlib.sha256(csv).hexdigest(),
                  'bytes': len(csv), 'licenseLabel': metadata.get('licenseName'),
                  'sourceLastUpdated': metadata.get('lastUpdated'),
                  'note': 'Source description is not independent clinical validation. CSV excluded from Git. Redistribution rights require separate review.'}
    (target.with_suffix('.json')).write_text(json.dumps(provenance, indent=2) + '\n', encoding='utf8')
    print(json.dumps(provenance))


if __name__ == '__main__':
    main()
