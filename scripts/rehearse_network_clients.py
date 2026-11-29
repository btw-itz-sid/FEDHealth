"""Run four local public-data demo clients against the actual local app.

Requires an existing administrator via FEDHEALTH_ADMIN_EMAIL/PASSWORD.
Never saves credentials, changes account roles, activates a model, or targets a
remote server. Evidence is written under the gitignored tmp directory.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
API = 'http://127.0.0.1:3001/api/v1'
SOURCE = ROOT / 'tmp/four-hospital-demo'


def main():
    email = os.environ.pop('FEDHEALTH_ADMIN_EMAIL', '')
    password = os.environ.pop('FEDHEALTH_ADMIN_PASSWORD', '')
    if not email or not password:
        raise RuntimeError('Set the local administrator environment variables')
    manifest = json.loads((SOURCE / 'provenance.json').read_text())
    if manifest['mode'] != 'simulated_hospitals_from_one_public_dataset':
        raise RuntimeError('Only the prepared public-data demo is supported')
    import hashlib
    for source in manifest['sources']:
        if hashlib.sha256((SOURCE / source['file']).read_bytes()).hexdigest() != source['sha256']:
            raise RuntimeError('A demo source does not match its provenance manifest')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
    output = ROOT / 'tmp' / f'network-rehearsal-{stamp}'
    output.mkdir(exist_ok=False)
    processes = []
    with httpx.Client(timeout=60, trust_env=False, headers={'X-FedHealth-Client': 'web'}) as client:
        login = client.post(f'{API}/auth/login', json={'email': email, 'password': password})
        login.raise_for_status()
        del password
        if login.json()['user']['role'] != 'admin':
            raise RuntimeError('This rehearsal requires an existing administrator')
        hospitals = client.get(f'{API}/hospitals').raise_for_status().json()
        selected = []
        for letter in 'ABCD':
            hospital = next((h for h in hospitals if h['name'] == f'Hospital {letter} — public-data demo'), None)
            if hospital is None:
                raise RuntimeError('Create Hospital A–D — public-data demo in Administration first')
            selected.append(hospital['id'])
        created = client.post(f'{API}/federations', json={'name': f'Four local clients · public PIMA · {stamp}',
                              'hospitalIds': selected, 'numRounds': 20}).raise_for_status().json()
        session = created['session']['id']
        (output / 'session-id.txt').write_text(session, encoding='utf-8')
        print(f'SESSION {session}', flush=True)
        print(f'PAGE http://127.0.0.1:5173/federation?session={session}', flush=True)
        try:
            for index, credential in enumerate(created['credentials']):
                environment = {k: v for k, v in os.environ.items() if k.upper() in {
                    'PATH', 'SYSTEMROOT', 'WINDIR', 'SYSTEMDRIVE', 'COMSPEC', 'PATHEXT',
                    'TEMP', 'TMP', 'HOME', 'USERPROFILE', 'LOCALAPPDATA', 'APPDATA'}}
                environment.update(FEDHEALTH_CLIENT_KEY=credential['key'], OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
                log = (output / f'client-{index + 1}.log').open('w', encoding='utf-8')
                process = subprocess.Popen([sys.executable, str(ROOT / 'backend/hospital-client/agent.py'),
                    '--server', 'http://127.0.0.1:3001', '--session', session,
                    '--csv', str(SOURCE / f'hospital_{"abcd"[index]}_demo.csv')],
                    env=environment, stdout=log, stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
                processes.append((process, log))
            del created
            deadline = time.monotonic() + 600
            previous = None
            while time.monotonic() < deadline:
                state = client.get(f'{API}/federations/{session}').raise_for_status().json()
                progress = (state['status'], state['currentRound'], state['receivedCount'], state['evaluatedCount'])
                if progress != previous:
                    print(f'{progress[0]}: round {progress[1]}/20, updates {progress[2]}/4, evaluations {progress[3]}/4', flush=True)
                    previous = progress
                if state['status'] == 'completed':
                    break
                if state['status'] in ('cancelled', 'expired') or any(p.poll() not in (None, 0) for p, _ in processes):
                    raise RuntimeError('A client or session stopped; inspect the local client logs')
                time.sleep(2)
            else:
                raise RuntimeError('Local client rehearsal timed out')
            for process, _ in processes:
                if process.wait(timeout=40) != 0:
                    raise RuntimeError('A client did not exit successfully')
            for round_record in state['rounds']:
                trace = round_record['evalMetrics']['federation_trace']
                if len(trace['client_updates']) != 4:
                    raise RuntimeError('Round is missing a hospital')
                for index, after in enumerate(trace['global_after']):
                    rebuilt = trace['global_before'][index] + sum(c['num_samples'] / trace['total_train_samples'] * c['delta'][index] for c in trace['client_updates'])
                    if abs(rebuilt - after) > 1e-10:
                        raise RuntimeError('FedAvg arithmetic mismatch')
            candidate = client.post(f'{API}/federations/{session}/register', json={}).raise_for_status().json()
            evidence = {'mode': 'four_independent_processes_on_one_laptop', 'source': manifest,
                        'session': candidate, 'model_activated': False, 'arithmetic_verified': True}
            (output / 'evidence.json').write_text(json.dumps(evidence, indent=2), encoding='utf-8')
            print(json.dumps({'status': candidate['status'], 'rounds': len(candidate['rounds']),
                             'metrics': candidate['metrics'], 'candidate': candidate['modelId'],
                             'activated': False, 'evidence': str(output / 'evidence.json')}, indent=2), flush=True)
        finally:
            for process, log in processes:
                if process.poll() is None:
                    if os.name == 'nt':
                        subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True, check=False)
                    else:
                        process.terminate()
                    process.wait(timeout=10)
                log.close()
            client.post(f'{API}/auth/logout')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # Never print request bodies, cookies, client keys or administrator credentials.
        print(f'Rehearsal stopped ({type(error).__name__}). Check local health, demo inputs and client logs.', file=sys.stderr)
        sys.exit(1)
