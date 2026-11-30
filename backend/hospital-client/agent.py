"""Independent research client: CSV stays on this machine. No patient rows leave it."""
import argparse
import ipaddress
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
    frame = frame.apply(pd.to_numeric, errors='raise')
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


def run(server, session, csv, poll=3):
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
                if clinical:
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
                    local = load_clinical(csv) if clinical else load_local(csv)
                    local_protocol_id = protocol['id']
                    x, y, train, validation, test = local
                    print(f'Local split: {len(train)} train / {len(validation)} validation / {len(test)} held-out test. CSV remains local.', flush=True)
                if task['status'] == 'training' and not task['submitted']:
                    if pending is None or pending['round'] != task['round'] or pending['baseModelHash'] != task['baseModelHash']:
                        pending = {'round': task['round'], 'baseModelHash': task['baseModelHash'], 'numSamples': len(train),
                                   'delta': profile.local_delta(task['parameters'], x, y, train, task['round'], task['clientId'], balanced=False) if clinical else local_update(task['parameters'], x, y, train, task['round'], task['clientId'])}
                    result = client.post(f'{prefix}/updates', json=pending)
                    result.raise_for_status()
                    print(f"Round {task['round']}: sent {parameter_count} parameter changes and training count; no rows.", flush=True)
                    pending = None
                elif task['status'] == 'evaluating' and not task['evaluated']:
                    result = client.post(f'{prefix}/evaluation', json=final_counts(task['parameters'], x, y, test, protocol['decisionThreshold']))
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


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server', required=True)
    parser.add_argument('--session', required=True)
    parser.add_argument('--csv', required=True)
    parser.add_argument('--poll', type=float, default=3, help='Polling seconds, between 1 and 30')
    args = parser.parse_args()
    try:
        if not 1 <= args.poll <= 30:
            raise ValueError('Polling interval must be between 1 and 30 seconds')
        run(args.server, args.session, args.csv, args.poll)
    except KeyboardInterrupt:
        print('Client stopped; coordinator retains accepted updates.')
    except (ValueError, OSError, pd.errors.ParserError):
        print('Client stopped: check CSV format, session credential, protocol and coordinator connectivity.', file=sys.stderr)
        sys.exit(1)
