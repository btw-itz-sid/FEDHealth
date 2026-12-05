"""Offline hospital checks must not send data, modify CSVs, or train."""
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

spec = importlib.util.spec_from_file_location('preflight_agent', Path(__file__).resolve().parents[2] / 'hospital-client/agent.py')
agent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent)


def make_csv(tmp_path, clinical=False):
    if clinical:
        frame = pd.DataFrame({'gender': ['Female', 'Male'] * 50,
            'age': np.linspace(20, 70, 100), 'hypertension': [0, 1] * 50,
            'heart_disease': [0] * 100, 'smoking_history': ['never'] * 100,
            'bmi': np.linspace(20, 35, 100), 'HbA1c_level': np.linspace(4, 8, 100),
            'blood_glucose_level': np.linspace(80, 220, 100), 'diabetes': [0, 1] * 50})
    else:
        frame = pd.DataFrame(np.random.default_rng(12).uniform(1, 100, (100, 8)), columns=agent.FEATURES)
        frame['Outcome'] = [0, 1] * 50
    path = tmp_path / 'hospital.csv'
    frame.to_csv(path, index=False)
    return path


@pytest.mark.parametrize('profile', ['pima', 'clinical'])
def test_offline_check_reports_disjoint_counts_without_network_or_training(tmp_path, monkeypatch, capsys, profile):
    path = make_csv(tmp_path, clinical=profile == 'clinical')
    original = path.read_bytes()
    def forbidden(*args, **kwargs):
        raise AssertionError('Preflight must not train or connect')
    monkeypatch.setattr(agent.httpx, 'Client', forbidden)
    monkeypatch.setattr(agent, 'local_update', forbidden)
    monkeypatch.setattr(agent.clinical_profile(), 'local_delta', forbidden)
    assert agent.main(['--check-csv', '--profile', profile, '--csv', str(path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['status'] == 'ready' and result['records'] == 100
    assert result['splits'] == {'train': {'records': 64, 'positive': 32, 'negative': 32},
                               'validation': {'records': 16, 'positive': 8, 'negative': 8},
                               'test': {'records': 20, 'positive': 10, 'negative': 10}}
    assert result['networkRequests'] == 0 and result['trainingPerformed'] is False
    assert path.read_bytes() == original
    assert str(path) not in json.dumps(result)


def test_preflight_rejects_wrong_schema_without_rewriting_file(tmp_path, capsys):
    path = make_csv(tmp_path)
    original = path.read_bytes()
    assert agent.main(['--check-csv', '--profile', 'clinical', '--csv', str(path)]) == 1
    assert 'Expected eight clinical-demographic features' in capsys.readouterr().err
    assert path.read_bytes() == original


def test_numeric_error_does_not_echo_raw_field_value(tmp_path, capsys):
    path = make_csv(tmp_path)
    text = path.read_text()
    lines = text.splitlines()
    row = lines[1].split(','); row[0] = 'private-record-value'; lines[1] = ','.join(row)
    path.write_text('\n'.join(lines))
    assert agent.main(['--check-csv', '--profile', 'pima', '--csv', str(path)]) == 1
    message = capsys.readouterr().err
    assert 'must be numeric' in message and 'private-record-value' not in message


def test_check_requires_explicit_profile_and_connection_requires_session(tmp_path):
    path = make_csv(tmp_path)
    with pytest.raises(SystemExit):
        agent.main(['--check-csv', '--csv', str(path)])
    with pytest.raises(SystemExit):
        agent.main(['--csv', str(path)])
