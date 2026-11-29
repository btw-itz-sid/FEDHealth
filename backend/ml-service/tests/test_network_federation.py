import importlib.util
from pathlib import Path
from uuid import uuid4

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.prediction_service import load_model

spec = importlib.util.spec_from_file_location('hospital_agent', Path(__file__).resolve().parents[2] / 'hospital-client' / 'agent.py')
agent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent)


def local_csv(tmp_path):
    rng = np.random.default_rng(12)
    frame = pd.DataFrame(rng.uniform(1, 100, (100, 8)), columns=agent.FEATURES)
    frame['Outcome'] = np.tile([0, 1], 50)
    frame.loc[0, 'Glucose'] = 0
    path = tmp_path / 'hospital.csv'
    frame.to_csv(path, index=False)
    return path


def test_split_and_training_never_use_held_out_records(tmp_path):
    x, y, train, validation, test = agent.load_local(local_csv(tmp_path))
    assert not set(train) & set(test) and not set(train) & set(validation) and not set(test) & set(validation)
    assert len(train) + len(validation) + len(test) == len(y)
    first = agent.local_update(np.zeros(9), x, y, train, 1, 0)
    changed_x, changed_y = x.copy(), y.copy()
    changed_x[test] = 1000
    changed_y[test] = 1 - changed_y[test]
    assert agent.local_update(np.zeros(9), changed_x, changed_y, train, 1, 0) == first
    assert np.linalg.norm(first) <= 5 + 1e-10
    assert len(agent.final_counts(np.zeros(9), x, y, test)['counts']) == 4


@pytest.mark.parametrize('url', ['http://example.org', 'https://user:password@example.org', 'https://example.org?secret=x', 'https://example.org/api', 'file:///tmp/x'])
def test_client_rejects_unsafe_coordinator_origins(url):
    with pytest.raises(ValueError):
        agent.coordinator_url(url)


def test_fixed_protocol_artifact_matches_client_predictions_and_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setenv('ML_SERVICE_KEY', 'test-only-network-service-key')
    client = TestClient(app)
    parameters = [.1, .3, -.2, .01, .02, .4, .1, -.1, -.25]
    body = {'session_id': str(uuid4()), 'protocol_id': agent.PROTOCOL_ID, 'parameters': parameters, 'num_rounds': 3,
            'metrics': {'accuracy': .6, 'evaluation_source': 'client_reported_counts'}}
    path = '/api/v1/ml/models/from-federation'
    assert client.post(path, json=body).status_code == 401
    headers = {'X-ML-Service-Key': 'test-only-network-service-key'}
    response = client.post(path, json=body, headers=headers)
    assert response.status_code == 200
    metadata = response.json()
    assert metadata['dataset_fingerprint'] is None
    assert metadata['training_config']['hospital_data_mode'] == 'independent_network_clients'
    pipeline, _ = load_model(metadata['model_id'])
    csv = local_csv(tmp_path)
    raw = pd.read_csv(csv)[agent.FEATURES].to_numpy(copy=True)
    raw[raw[:, 1] == 0, 1] = np.nan
    x, _, _, _, _ = agent.load_local(csv)
    expected = 1 / (1 + np.exp(-(x @ np.array(parameters[:-1]) + parameters[-1])))
    np.testing.assert_allclose(pipeline.predict_proba(raw)[:, 1], expected, atol=1e-12)
    assert client.post(path, json=body, headers=headers).json()['model_id'] == metadata['model_id']
    assert client.post(path, json={**body, 'parameters': [0] * 9}, headers=headers).status_code == 409
    assert client.post(path, json={**body, 'parameters': [0]}, headers=headers).status_code == 422
    assert client.post(path, json={**body, 'patientRows': []}, headers=headers).status_code == 422
