from pathlib import Path
from uuid import uuid4
import importlib.util

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.clinical_profile import FEATURES, PARAMETERS, PROTOCOL, ClinicalEncoder, validate_labeled, local_delta
from app.services.evaluation_service import make_evaluation_split
from app.services.prediction_service import load_model, predict


def fixture_frame(n=160):
    rng = np.random.default_rng(17)
    return pd.DataFrame({'gender': rng.choice(['Female', 'Male', 'Other'], n), 'age': rng.uniform(20, 80, n),
        'hypertension': rng.integers(0, 2, n), 'heart_disease': rng.integers(0, 2, n),
        'smoking_history': rng.choice(['never', 'former', 'No Info'], n), 'bmi': rng.uniform(18, 45, n),
        'HbA1c_level': rng.uniform(4, 9, n), 'blood_glucose_level': rng.uniform(80, 300, n),
        'diabetes': np.tile([0, 1], n // 2)})


def test_fixed_encoder_and_update_preserve_holdout_isolation():
    frame = fixture_frame()
    validate_labeled(frame)
    encoded = ClinicalEncoder().fit_transform(frame[FEATURES])
    assert encoded.shape == (len(frame), len(PARAMETERS) - 1)
    split = make_evaluation_split(frame.diabetes.to_numpy(), .2, 42)
    labels = frame.diabetes.to_numpy()
    first = local_delta(np.zeros(len(PARAMETERS)), encoded, labels, split.train, 1, 0, balanced=False)
    changed_x, changed_y = encoded.copy(), labels.copy()
    changed_x[split.test] = 1000
    changed_y[split.test] = 1 - changed_y[split.test]
    assert local_delta(np.zeros(len(PARAMETERS)), changed_x, changed_y, split.train, 1, 0, balanced=False) == first
    assert np.linalg.norm(first) <= 5 + 1e-12
    np.testing.assert_array_equal(ClinicalEncoder().fit(np.zeros((1, 8))).transform(frame[FEATURES]), encoded)


@pytest.mark.parametrize('bad', ['category', 'negative', 'nan', 'duplicate', 'single_class', 'wrong_schema'])
def test_invalid_clinical_csv_is_rejected(bad):
    frame = fixture_frame()
    if bad == 'category': frame.loc[0, 'gender'] = 'unknown-category'
    elif bad == 'negative': frame.loc[0, 'HbA1c_level'] = -1
    elif bad == 'nan': frame.loc[0, 'bmi'] = np.nan
    elif bad == 'duplicate': frame = pd.concat([frame, frame.iloc[:1]], ignore_index=True)
    elif bad == 'single_class': frame['diabetes'] = 0
    else: frame = frame.drop(columns=['gender'])
    with pytest.raises(ValueError):
        validate_labeled(frame)


def test_clinical_artifact_client_and_endpoint_predictions_match(tmp_path):
    frame = fixture_frame()
    path = tmp_path / 'clinical.csv'
    frame.to_csv(path, index=False)
    spec = importlib.util.spec_from_file_location('clinical_agent_test', Path(__file__).resolve().parents[2] / 'hospital-client/agent.py')
    agent = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(agent)
    x, y, train, validation, test = agent.load_clinical(path)
    parameters = np.linspace(-.1, .5, len(PARAMETERS))
    request = {'session_id': str(uuid4()), 'protocol_id': PROTOCOL['id'], 'parameters': parameters.tolist(), 'num_rounds': 40, 'metrics': {}}
    client = TestClient(app)
    response = client.post('/api/v1/ml/models/from-federation', json=request)
    assert response.status_code == 200
    model_id = response.json()['model_id']
    pipeline, metadata = load_model(model_id)
    expected = 1 / (1 + np.exp(-(x @ parameters[:-1] + parameters[-1])))
    np.testing.assert_allclose(pipeline.predict_proba(frame[FEATURES].to_numpy())[:, 1], expected, atol=1e-12)
    counts = agent.final_counts(parameters, x, y, test, PROTOCOL['decisionThreshold'])
    assert counts['testCount'] == len(test) and sum(counts['counts']) == len(test)
    row = frame.iloc[0][FEATURES].to_dict()
    served = predict(row, model_id)
    assert served['prediction'] == int(expected[0] >= .35)
    assert 'Current-status' in served['disclaimer']
    endpoint = client.post('/api/v1/ml/predict/clinical', json={**row, 'model_id': model_id})
    assert endpoint.status_code == 200 and endpoint.json()['prediction'] == served['prediction']
    batch = client.post('/api/v1/ml/predict/batch', data={'model_id': model_id},
                        files={'file': ('isolated_fixture.csv', frame.to_csv(index=False).encode(), 'text/csv')})
    assert batch.status_code == 200
    np.testing.assert_allclose([record['probability'] for record in batch.json()['records']], expected, atol=1e-12)
    assert [record['prediction'] for record in batch.json()['records']] == (expected >= .35).astype(int).tolist()
    assert client.post('/api/v1/ml/predict/clinical', json={**row, 'model_id': model_id, 'Outcome': 1}).status_code == 422
    assert client.post('/api/v1/ml/models/from-federation', json={**request, 'parameters': [0] * 9}).status_code == 422
    assert client.post('/api/v1/ml/models/from-federation', json=request).json()['model_id'] == model_id
    assert metadata['training_config']['protocol'] == PROTOCOL
