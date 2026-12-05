"""Build a source-only hospital client kit from an explicit safe allowlist.

No credentials, CSVs, models, .env files, Git history or research results are
included. Archives have fixed timestamps and a checksum manifest.
"""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    'backend/hospital-client/agent.py': 'backend/hospital-client/agent.py',
    'backend/hospital-client/requirements.txt': 'backend/hospital-client/requirements.txt',
    'backend/ml-service/app/__init__.py': 'backend/ml-service/app/__init__.py',
    'backend/ml-service/app/services/__init__.py': 'backend/ml-service/app/services/__init__.py',
    'backend/ml-service/app/services/clinical_profile.py': 'backend/ml-service/app/services/clinical_profile.py',
    'backend/ml-service/app/services/iraqi_profile.py': 'backend/ml-service/app/services/iraqi_profile.py',
    'backend/ml-service/app/services/iraqi_research_profile.py': 'backend/ml-service/app/services/iraqi_research_profile.py',
    'backend/ml-service/app/services/iraqi_research_protocol.json': 'backend/ml-service/app/services/iraqi_research_protocol.json',
    'scripts/start-hospital-client.ps1': 'scripts/start-hospital-client.ps1',
    'scripts/start-hospital-client.cmd': 'scripts/start-hospital-client.cmd',
    'scripts/setup-hospital-client.ps1': 'scripts/setup-hospital-client.ps1',
    'START_HERE.md': 'docs/HOSPITAL_OPERATOR_QUICKSTART.md',
}
GENERATED = {
    'SETUP_CLIENT.cmd': '@echo off\r\npowershell.exe -NoProfile -File "%~dp0scripts\\setup-hospital-client.ps1" %*\r\nif errorlevel 1 echo Setup failed. Read the message above and START_HERE.md.\r\npause\r\n',
    'START_CLIENT.cmd': '@echo off\r\npowershell.exe -NoProfile -STA -File "%~dp0scripts\\start-hospital-client.ps1" -Server "https://fedhealth-demo.onrender.com"\r\nif errorlevel 1 pause\r\n',
}


def build(destination):
    content = {name: (ROOT / source).read_bytes() for name, source in FILES.items()}
    content.update({name: value.encode('utf-8') for name, value in GENERATED.items()})
    manifest = {'schemaVersion': 1, 'name': 'FedHealth hospital client',
                'protocols': ['pima-logreg-fixed-v1', 'clinical-poly-logreg-v1', 'iraqi-mlp-fedavg-v1', 'iraqi-research-mlp-fedavg-v2'],
                'containsData': False, 'containsCredentials': False, 'containsTrainedModels': False,
                'files': {name: {'bytes': len(value), 'sha256': hashlib.sha256(value).hexdigest()}
                          for name, value in sorted(content.items())}}
    content['MANIFEST.json'] = (json.dumps(manifest, indent=2) + '\n').encode('utf-8')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, value in sorted(content.items()):
            info = zipfile.ZipInfo(f'FedHealth-Hospital-Client/{name}', date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, value)
    checksum = hashlib.sha256(destination.read_bytes()).hexdigest()
    destination.with_suffix('.sha256').write_text(f'{checksum}  {destination.name}\n', encoding='ascii')
    print(json.dumps({'archive': str(destination), 'sha256': checksum, 'files': len(content),
                      'containsData': False, 'containsCredentials': False, 'containsTrainedModels': False}))
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'output/hospital-client/FedHealth-Hospital-Client.zip')
    build(parser.parse_args().output.resolve())
