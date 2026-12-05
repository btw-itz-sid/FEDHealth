"""Independent research client: CSV stays on this machine. No patient rows leave it."""
import argparse
import ipaddress
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

FEATURES = ['Pregnancies', 'Glucose', 'BloodPressure', 'SkinThickness', 'Insulin', 'BMI', 'DiabetesPedigreeFunction', 'Age']
CENTERS = np.array([0, 100, 70, 20, 100, 25, .5, 40], dtype=float)
SCALES = np.array([5, 50, 30, 20, 100, 15, .5, 20], dtype=float)
PROTOCOL_ID = 'pima-logreg-fixed-v1'


def clinical_profile():
    package_path = str(Path(__file__).resolve().parents[1] / 'ml-service')
    if package_path not in sys.path:
        sys.path.insert(0, package_path)
    from app.services import clinical_profile as profile
    return profile


def iraqi_profile(protocol_id='iraqi-mlp-fedavg-v1'):
    package_path = str(Path(__file__).resolve().parents[1] / 'ml-service')
    if package_path not in sys.path: sys.path.insert(0, package_path)
    if protocol_id == 'iraqi-research-mlp-fedavg-v2':
        from app.services import iraqi_research_profile as profile
    else:
        from app.services import iraqi_profile as profile
    return profile


def load_iraqi(path, protocol_id='iraqi-mlp-fedavg-v1', split_manifest=None):
    from sklearn.model_selection import StratifiedGroupKFold
    profile=iraqi_profile();frame=pd.read_csv(path)
    expected=set(profile.FEATURES+['ID','No_Pation',profile.TARGET])
    if set(frame.columns)!=expected or not 40<=len(frame)<=100000:raise ValueError('Expected the Iraqi CSV schema including local ID, No_Pation and CLASS columns')
    frame['CLASS']=frame.CLASS.astype(str).str.strip().str.upper();frame['Gender']=frame.Gender.astype(str).str.strip().str.upper()
    profile.validate_frame(frame[profile.FEATURES+['CLASS']],labeled=True)
    y=frame.CLASS.eq('Y').to_numpy(dtype=int)
    parent=np.arange(len(frame))
    def root(i):
        while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
        return i
    keys=[frame.No_Pation.astype(str).str.strip().tolist(),list(frame[[c for c in profile.FEATURES if c!='HbA1c']].itertuples(index=False,name=None))]
    for values in keys:
        seen={}
        for i,key in enumerate(values):
            if key in seen:
                a,b=root(i),root(seen[key]);parent[max(a,b)]=min(a,b)
            else:seen[key]=i
    groups=np.array([root(i) for i in range(len(frame))])
    dev,test=next(StratifiedGroupKFold(5,shuffle=True,random_state=42).split(frame,y,groups))
    tr_rel,va_rel=next(StratifiedGroupKFold(5,shuffle=True,random_state=20261205).split(frame.iloc[dev],y[dev],groups[dev]))
    train,validation=dev[tr_rel],dev[va_rel]
    if split_manifest:
        import hashlib
        manifest=json.loads(Path(split_manifest).read_text())
        if manifest.get('csv_sha256') != hashlib.sha256(Path(path).read_bytes()).hexdigest():
            raise ValueError('Local partition manifest does not match this CSV')
        train,validation,test=[np.asarray(manifest[k],dtype=int) for k in ('train','validation','test')]
        all_indices=np.concatenate([train,validation,test])
        if len(all_indices)!=len(frame) or set(all_indices)!=set(range(len(frame))):
            raise ValueError('Local partitions must cover every CSV row once')
        partitions=[set(groups[idx]) for idx in (train,validation,test)]
        if any(partitions[i]&partitions[j] for i,j in ((0,1),(0,2),(1,2))):
            raise ValueError('Related patient/profile groups cross local partitions')
    for name,idx in [('train',train),('validation',validation),('test',test)]:
        if name=='validation' and len(idx)==0 and split_manifest and manifest.get('fixed_schedule_no_validation') is True:
            continue
        if set(np.unique(y[idx]))!={0,1}:raise ValueError(f'{name} split must contain both classes; provide more diverse local records')
    network_profile=iraqi_profile(protocol_id)
    encoder=network_profile.encoder() if protocol_id=='iraqi-research-mlp-fedavg-v2' else profile.IraqiEncoder().fit(None)
    x=encoder.transform(frame[profile.FEATURES])
    return x,y,train,validation,test


def load_clinical(path):
    profile = clinical_profile()
    frame = pd.read_csv(path)
    profile.validate_labeled(frame)
    x = profile.ClinicalEncoder().fit_transform(frame[profile.FEATURES])
    y = frame[profile.TARGET].to_numpy(dtype=int)
    indices = np.arange(len(y))
    development, test = train_test_split(indices, test_size=.2, random_state=42, stratify=y)
    train, validation = train_test_split(development, test_size=.2, random_state=42, stratify=y[development])
    return x, y, train, validation, test


def coordinator_url(value):
    parsed = urlsplit(value)
    try:
        loopback = ipaddress.ip_address(parsed.hostname or '').is_loopback
    except ValueError:
        loopback = parsed.hostname == 'localhost'
    if (parsed.scheme != 'https' and not (parsed.scheme == 'http' and loopback)) or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in ('', '/'):
        raise ValueError('Use an HTTPS server origin, or HTTP on loopback for local testing')
    return value.rstrip('/')


def load_local(path):
    frame = pd.read_csv(path)
    if set(frame.columns) != set(FEATURES + ['Outcome']) or len(frame) > 100000:
        raise ValueError('Expected the eight PIMA features and Outcome, at most 100,000 records')
    try:
        frame = frame.apply(pd.to_numeric, errors='raise')
    except (ValueError, TypeError):
        raise ValueError('PIMA measurements and Outcome must be numeric') from None
    if not frame['Outcome'].isin([0, 1]).all() or set(frame['Outcome'].unique()) != {0, 1} or frame['Outcome'].value_counts().min() < 20:
        raise ValueError('Both Outcome classes need at least 20 labeled records')
    if frame.duplicated(subset=FEATURES).any():
        raise ValueError('Remove duplicate local feature records before splitting')
    x = frame[FEATURES].to_numpy(dtype=float, copy=True)
    if np.isinf(x).any() or np.any(x[~np.isnan(x)] < 0):
        raise ValueError('Features must be nonnegative finite measurements or missing values')
    for index in [1, 2, 3, 4, 5]:
        x[x[:, index] == 0, index] = np.nan
    if np.isnan(x).all(axis=0).any():
        raise ValueError('Every feature needs at least one valid local measurement')
    # Fixed public constants: never fit pooled statistics or use local test data.
    x = (np.where(np.isnan(x), CENTERS, x) - CENTERS) / SCALES
    y = frame['Outcome'].to_numpy(dtype=int)
    indices = np.arange(len(y))
    development, test = train_test_split(indices, test_size=.2, random_state=42, stratify=y)
    train, validation = train_test_split(development, test_size=.2, random_state=42, stratify=y[development])
    return x, y, train, validation, test


def check_local_csv(path, protocol_id):
    """Validate the actual local split without a credential, HTTP or training.

    Return only aggregate counts. Never write, clean, upload or relabel the CSV.
    The connection still validates its coordinator's complete protocol later.
    """
    if Path(path).stat().st_size > 50 * 1024 * 1024:
        raise ValueError('Use a CSV smaller than 50 MB')
    if protocol_id not in (PROTOCOL_ID, 'clinical-poly-logreg-v1', 'iraqi-mlp-fedavg-v1'):
        raise ValueError('Choose the PIMA, clinical, or Iraqi neural input profile')
    if protocol_id == 'iraqi-mlp-fedavg-v1': _, y, train, validation, test = load_iraqi(path)
    else: _, y, train, validation, test = load_clinical(path) if protocol_id == 'clinical-poly-logreg-v1' else load_local(path)
    splits = {}
    for name, indices in (('train', train), ('validation', validation), ('test', test)):
        counts = np.bincount(y[indices], minlength=2)
        splits[name] = {'records': len(indices), 'negative': int(counts[0]), 'positive': int(counts[1])}
    assert not set(train) & set(validation) and not set(train) & set(test) and not set(validation) & set(test)
    return {'schemaVersion': 1, 'status': 'ready', 'protocolId': protocol_id, 'records': len(y),
            'splits': splits, 'networkRequests': 0, 'trainingPerformed': False,
            'notice': 'Local format/split check only. The file is unchanged. Counts do not establish data quality or model accuracy.'}


def local_update(parameters, x, y, train, round_number, client_id):
    current = np.array(parameters, dtype=float)
    start = current.copy()
    local_x, local_y = x[train], y[train]
    frequencies = np.bincount(local_y, minlength=2)
    weights = len(train) / (2 * frequencies[local_y])
    rng = np.random.default_rng(42 + client_id * 1000 + round_number)
    for _ in range(5):
        order = rng.permutation(len(train))
        for offset in range(0, len(train), 32):
            batch = order[offset:offset + 32]
            probability = 1 / (1 + np.exp(-np.clip(local_x[batch] @ current[:-1] + current[-1], -35, 35)))
            error = (probability - local_y[batch]) * weights[batch]
            current[:-1] -= .1 * (local_x[batch].T @ error) / len(batch)
            current[-1] -= .1 * error.mean()
    delta = current - start
    norm = np.linalg.norm(delta)
    if norm > 5:
        delta *= 5 / norm
    if not np.isfinite(delta).all():
        raise ValueError('Training produced a nonfinite update')
    return delta.tolist()


def final_counts(parameters, x, y, test, threshold=.5):
    parameters = np.array(parameters)
    probability = 1 / (1 + np.exp(-np.clip(x[test] @ parameters[:-1] + parameters[-1], -35, 35)))
    prediction = (probability >= threshold).astype(int)
    counts = np.bincount(2 * y[test] + prediction, minlength=4)
    return {'testCount': len(test), 'counts': counts.tolist()}


def final_counts_from_probability(probability, y, threshold):
    prediction=(np.asarray(probability)>=threshold).astype(int)
    return {'counts':np.bincount(2*np.asarray(y,dtype=int)+prediction,minlength=4).tolist()}


def run(server, session, csv, poll=3, split_manifest=None):
    server = coordinator_url(server)
    key = os.environ.pop('FEDHEALTH_CLIENT_KEY', '')
    if not key.startswith('fhc_') or len(key) != 68:
        raise ValueError('Set FEDHEALTH_CLIENT_KEY to this hospital’s session credential')
    local = None
    local_protocol_id = None
    prefix = f'{server}/api/v1/federation-clients/{session}'
    pending = None
    failures = 0
    with httpx.Client(headers={'Authorization': f'Bearer {key}'}, timeout=30, follow_redirects=False, trust_env=False) as client:
        while True:
            try:
                response = client.get(f'{prefix}/task')
                response.raise_for_status()
                task = response.json()
                if task['status'] in ('expired', 'cancelled', 'completed'):
                    print(f"Session {task['status']}.", flush=True)
                    return
                protocol = task['protocol']
                if local_protocol_id is not None and protocol.get('id') != local_protocol_id:
                    raise ValueError('Coordinator changed the input protocol within this session')
                clinical = protocol.get('id') == 'clinical-poly-logreg-v1'
                iraqi = protocol.get('id') in ('iraqi-mlp-fedavg-v1', 'iraqi-research-mlp-fedavg-v2')
                if iraqi:
                    profile=iraqi_profile(protocol['id'])
                    if protocol != profile.PROTOCOL: raise ValueError('Unsupported Iraqi neural protocol; update the client deliberately')
                    parameter_count=profile.PARAMETER_COUNT
                elif clinical:
                    profile = clinical_profile()
                    if protocol != profile.PROTOCOL:
                        raise ValueError('Unsupported clinical protocol; update the client deliberately')
                    parameter_count = len(profile.PARAMETERS)
                elif (protocol.get('id') != PROTOCOL_ID or protocol.get('features') != FEATURES or protocol.get('centers') != CENTERS.tolist() or protocol.get('scales') != SCALES.tolist()
                        or any(protocol.get(k) != v for k, v in {'localEpochs': 5, 'learningRate': .1, 'batchSize': 32, 'seed': 42, 'clipNorm': 5,
                                                               'testFraction': .2, 'validationFraction': .2, 'balanceClasses': True, 'decisionThreshold': .5}.items())):
                    raise ValueError('Unsupported training protocol; update the client deliberately')
                else:
                    parameter_count = 9
                if len(task['parameters']) != parameter_count or not np.isfinite(task['parameters']).all():
                    raise ValueError('Invalid global model parameters')
                if local is None:
                    local = load_iraqi(csv,protocol['id'],split_manifest) if iraqi else load_clinical(csv) if clinical else load_local(csv)
                    local_protocol_id = protocol['id']
                    x, y, train, validation, test = local
                    print(f'Local split: {len(train)} train / {len(validation)} validation / {len(test)} held-out test. CSV remains local.', flush=True)
                if task['status'] == 'training' and not task['submitted']:
                    if pending is None or pending['round'] != task['round'] or pending['baseModelHash'] != task['baseModelHash']:
                        pending = {'round': task['round'], 'baseModelHash': task['baseModelHash'], 'numSamples': len(train),
                                   'delta': profile.train_delta(task['parameters'], x[train], y[train], task['round'], task['clientId']).tolist() if iraqi else profile.local_delta(task['parameters'], x, y, train, task['round'], task['clientId'], balanced=False) if clinical else local_update(task['parameters'], x, y, train, task['round'], task['clientId'])}
                    result = client.post(f'{prefix}/updates', json=pending)
                    result.raise_for_status()
                    print(f"Round {task['round']}: sent {parameter_count} parameter changes and training count; no rows.", flush=True)
                    pending = None
                elif task['status'] == 'evaluating' and not task['evaluated']:
                    if iraqi:
                        probs=profile.positive_probability(task['parameters'],x[test])
                        payload={**final_counts_from_probability(probs,y[test],protocol['decisionThreshold']),'testCount':len(test)}
                    else: payload=final_counts(task['parameters'], x, y, test, protocol['decisionThreshold'])
                    result = client.post(f'{prefix}/evaluation', json=payload)
                    result.raise_for_status()
                    print('Final held-out confusion counts sent.', flush=True)
                failures = 0
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code not in (409, 429, 502, 503, 504):
                    # Do not echo server bodies or request headers containing credentials.
                    raise ValueError(f'Coordinator rejected the request (HTTP {exc.response.status_code})') from None
                failures += 1
            except httpx.TransportError:
                failures += 1
            if failures > 20:
                raise ValueError('Coordinator unavailable after repeated retries; check session status before restarting')
            time.sleep(min(30, poll * max(1, failures)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server')
    parser.add_argument('--session')
    parser.add_argument('--csv', required=True)
    parser.add_argument('--check-csv', action='store_true', help='Check a local CSV and split; no credentials, network requests or training')
    parser.add_argument('--split-manifest', help='Optional local-only frozen row-partition manifest; never uploaded')
    parser.add_argument('--profile', choices=['pima', 'clinical', 'iraqi'], help='Required for --check-csv; must match the collaboration input profile')
    parser.add_argument('--poll', type=float, default=3, help='Polling seconds, between 1 and 30')
    args = parser.parse_args(argv)
    if args.check_csv and not args.profile:
        parser.error('--check-csv requires --profile pima, clinical or iraqi')
    if not args.check_csv and (not args.server or not args.session):
        parser.error('--server and --session are required to connect; use --check-csv for an offline check')
    try:
        if args.check_csv:
            protocol_id = {'pima': PROTOCOL_ID, 'clinical': 'clinical-poly-logreg-v1', 'iraqi': 'iraqi-mlp-fedavg-v1'}[args.profile]
            print(json.dumps(check_local_csv(args.csv, protocol_id), indent=2), flush=True)
            return 0
        if not 1 <= args.poll <= 30:
            raise ValueError('Polling interval must be between 1 and 30 seconds')
        run(args.server, args.session, args.csv, args.poll, args.split_manifest)
    except KeyboardInterrupt:
        print('Client stopped; coordinator retains accepted updates.')
    except (ValueError, OSError, pd.errors.ParserError) as error:
        if args.check_csv:
            # Never echo parser fragments, paths, request headers or credentials.
            detail = ('CSV is unreadable or malformed' if isinstance(error, (OSError, pd.errors.ParserError)) else str(error))
            print(f'CSV check failed: {detail}', file=sys.stderr)
        else:
            print('Client stopped: check CSV format, session credential, protocol and coordinator connectivity. Use --check-csv with --profile pima, clinical or iraqi to validate the local file.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
