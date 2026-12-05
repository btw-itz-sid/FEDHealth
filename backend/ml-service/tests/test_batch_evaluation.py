"""Own in-memory test fixtures; never reads/uploads the delivered demo pack."""
import io
import stat
import zipfile

import numpy as np
import pytest

from app.services import batch_evaluation_service as batch

HEADER = 'gender,age,hypertension,heart_disease,smoking_history,bmi,HbA1c_level,blood_glucose_level'
NEG = 'Female,35,0,0,never,24,5,110'
POS = 'Male,55,1,0,former,32,8,210'


def csv_bytes(rows, labels=True):
    return ((HEADER + (',diabetes' if labels else '') + '\n') + '\n'.join(rows) + '\n').encode()


def zip_bytes(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, body in files:
            archive.writestr(name, body)
    return stream.getvalue()


class FixedPipeline:
    classes_ = np.array([0, 1])

    def predict_proba(self, x):
        p = np.where(x[:, 6].astype(float) < 6, .2, .4)
        return np.column_stack([1-p,p])

    def fit(self, *_args):
        raise AssertionError('A saved-model batch test must never fit a model')

    def predict(self, x):
        return (self.predict_proba(x)[:, 1] >= .5).astype(int)


@pytest.fixture(autouse=True)
def saved_model(monkeypatch):
    monkeypatch.setattr(batch, 'load_model', lambda model: (FixedPipeline(), {
        'feature_columns': batch.CLINICAL_FEATURES, 'model_version': 'fixed-v1',
        'decision_threshold': .35, 'training_method': 'fedavg'}))


def test_saved_threshold_applied_without_training():
    result = batch.evaluate_batch(csv_bytes([NEG+',0', POS+',1']), 'demo.csv', 'saved')
    assert [row['prediction'] for row in result['records']] == [0,1]
    assert result['overall']['metrics']['confusion_matrix'] == [[1,0],[0,1]]
    assert result['overall']['metrics']['f1_score'] == 1
    assert result['model_version'] == 'fixed-v1'


def test_group_overall_uses_counts_not_average_percentages():
    more = POS.replace('55','56')
    payload = zip_bytes([('A.csv', csv_bytes([NEG+',0'])), ('B.csv', csv_bytes([POS+',0',more+',1']))])
    result = batch.evaluate_batch(payload,'demo.zip','saved')
    assert [group['metrics']['accuracy'] for group in result['groups']] == [1,.5]
    assert result['overall']['metrics']['accuracy'] == pytest.approx(2/3)
    assert result['overall']['metrics']['confusion_matrix'] == [[1,1],[0,1]]
    assert result['overall']['metrics']['recall'] == 1


def test_without_labels_predictions_only():
    result = batch.evaluate_batch(csv_bytes([NEG,POS],labels=False),'demo.csv','saved')
    assert result['has_labels'] is False
    assert result['overall']['metrics'] is None
    assert result['overall']['predicted_positive'] == 1
    assert all(row['actual'] is None for row in result['records'])


def test_undefined_metrics_are_not_fabricated():
    result = batch.evaluate_batch(csv_bytes([NEG+',0']),'demo.csv','saved')
    assert result['overall']['metrics']['recall'] is None
    assert result['overall']['metrics']['precision'] is None


@pytest.mark.parametrize('name', ['../A.csv','C:\\A.csv','folder/A.csv','README.txt','other.zip','/A.csv'])
def test_zip_unsafe_or_non_csv_members_rejected(name):
    with pytest.raises(ValueError,match='flat CSV-only'):
        batch.read_csv_bundle(zip_bytes([(name,b'x')]),'demo.zip')


def test_zip_symlink_rejected():
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w') as archive:
        info=zipfile.ZipInfo('A.csv');info.create_system=3
        info.external_attr=(stat.S_IFLNK | 0o777)<<16
        archive.writestr(info,'elsewhere')
    with pytest.raises(ValueError,match='links'):
        batch.read_csv_bundle(stream.getvalue(),'demo.zip')


def test_zip_bomb_and_file_count_rejected():
    with pytest.raises(ValueError,match='compression ratio'):
        batch.read_csv_bundle(zip_bytes([('A.csv',b'a'*100000)]),'demo.zip')
    with pytest.raises(ValueError,match='1-12'):
        batch.read_csv_bundle(zip_bytes([(f'{i}.csv',b'x') for i in range(13)]),'demo.zip')


def test_case_duplicate_members_rejected():
    with pytest.raises(ValueError,match='Duplicate CSV filenames'):
        batch.read_csv_bundle(zip_bytes([('A.csv',b'a'),('a.csv',b'b')]),'demo.zip')


def test_duplicate_records_across_groups_rejected():
    with pytest.raises(ValueError,match='Duplicate feature'):
        batch.evaluate_batch(zip_bytes([('A.csv',csv_bytes([NEG+',0'])),('B.csv',csv_bytes([NEG+',1']))]),'demo.zip','saved')


def test_mixed_labels_rejected():
    with pytest.raises(ValueError,match='either include labels'):
        batch.evaluate_batch(zip_bytes([('A.csv',csv_bytes([NEG+',0'])),('B.csv',csv_bytes([POS],False))]),'demo.zip','saved')


@pytest.mark.parametrize('payload', [
    csv_bytes([NEG+',2']), csv_bytes([NEG.replace('Female','Unknown')+',0']),
    csv_bytes([NEG.replace(',35,',',inf,')+',0']),
    csv_bytes([NEG+',0']).replace(b'bmi,',b'age,'),
    csv_bytes([NEG+',0']).replace(b',24,',b',,'),
    csv_bytes([NEG+',0']).replace(b',24,',b',24,25,'),
    (HEADER+'\n').encode(),
])
def test_invalid_csv_is_rejected_without_partial_results(payload):
    with pytest.raises(ValueError):
        batch.evaluate_batch(payload,'demo.csv','saved')


def test_total_row_limit_enforced(monkeypatch):
    monkeypatch.setattr(batch,'MAX_ROWS',1)
    with pytest.raises(ValueError,match='total rows'):
        batch.evaluate_batch(zip_bytes([('A.csv',csv_bytes([NEG+',0'])),('B.csv',csv_bytes([POS+',1']))]),'demo.zip','saved')


def test_corrupt_zip_rejected():
    with pytest.raises(ValueError,match='cannot be read'):
        batch.read_csv_bundle(b'not-a-zip','demo.zip')

def test_absent_positive_class_has_undefined_positive_f1():
    result=batch.summarize(np.array([.1,.2]),np.array([0,0]),np.array([0,0]))
    assert result['metrics']['f1_score'] is None
    assert result['metrics']['recall'] is None
    assert result['metrics']['balanced_accuracy'] is None
    assert result['metrics']['negative_f1']==1
