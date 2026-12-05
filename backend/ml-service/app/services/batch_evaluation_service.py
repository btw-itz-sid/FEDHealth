"""Bounded, in-memory CSV/ZIP evaluation. Never fits or changes a saved model."""
import csv
import io
import re
import stat
import zipfile
import zlib
from typing import Any

import numpy as np
import pandas as pd

from ..config import PIMA_FEATURE_COLUMNS
from .clinical_profile import FEATURES as CLINICAL_FEATURES, validate_features
from .iraqi_profile import FEATURES as IRAQI_FEATURES, TARGET as IRAQI_TARGET, validate_frame as validate_iraqi_frame
from .prediction_service import load_model

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_EXPANDED_BYTES = 10 * 1024 * 1024
MAX_FILES = 12
MAX_ROWS = 10000
SAFE_FILENAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9 _().-]{0,179}\.csv', re.IGNORECASE)
PIMA_BOUNDS = {'Pregnancies': (0, 20), 'Glucose': (0, 300), 'BloodPressure': (0, 200),
               'SkinThickness': (0, 100), 'Insulin': (0, 1000), 'BMI': (0, 80),
               'DiabetesPedigreeFunction': (0, 3), 'Age': (1, 120)}


def read_csv_bundle(payload: bytes, filename: str) -> list[tuple[str, bytes]]:
    if not payload or len(payload) > MAX_UPLOAD_BYTES:
        raise ValueError('Choose a non-empty CSV or ZIP no larger than 5 MB')
    if filename.lower().endswith('.csv'):
        return [('uploaded.csv', payload)]
    if not filename.lower().endswith('.zip'):
        raise ValueError('Only CSV files or ZIP archives containing CSV files are supported')
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            members = archive.infolist()
            if not 1 <= len(members) <= MAX_FILES:
                raise ValueError(f'A ZIP must contain 1-{MAX_FILES} CSV files, with no folders or other files')
            total = 0
            seen = set()
            for info in members:
                if not SAFE_FILENAME.fullmatch(info.filename) or stat.S_ISLNK(info.external_attr >> 16):
                    raise ValueError('Use flat CSV-only ZIPs: no folders, paths, links or nested archives')
                if info.filename.casefold() in seen:
                    raise ValueError('Duplicate CSV filenames in ZIP are not allowed')
                seen.add(info.filename.casefold())
                if info.flag_bits & 1:
                    raise ValueError('Encrypted ZIP files are not supported')
                if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise ValueError('Use a standard stored or deflated ZIP archive')
                total += info.file_size
                if info.file_size > MAX_UPLOAD_BYTES or total > MAX_EXPANDED_BYTES:
                    raise ValueError('ZIP expands beyond the 5 MB per-file or 10 MB total limit')
                if info.file_size > max(info.compress_size, 1) * 100:
                    raise ValueError('ZIP compression ratio is too high')
            result = []
            for info in members:
                with archive.open(info) as member:
                    body = member.read(MAX_UPLOAD_BYTES + 1)
                if len(body) != info.file_size or len(body) > MAX_UPLOAD_BYTES:
                    raise ValueError('Invalid or oversized ZIP member')
                result.append((info.filename, body))
            return result
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, OSError, zlib.error) as exc:
        raise ValueError('The ZIP cannot be read; recreate a standard CSV-only ZIP') from exc


def parse_csv(body: bytes, features: list[str], target: str, profile: str) -> pd.DataFrame:
    try:
        text = body.decode('utf-8-sig')
        reader = csv.reader(io.StringIO(text, newline=''), strict=True)
        header = next(reader)
        if len(header) != len(set(header)) or set(header) not in (set(features), set(features + [target])):
            raise ValueError(f'Expected exactly {", ".join(features)}, optionally with {target}')
        rows = []
        for row in reader:
            if len(row) != len(header):
                raise ValueError('Every CSV row must have exactly the same number of columns as its header')
            rows.append(row)
            if len(rows) > MAX_ROWS:
                raise ValueError(f'At most {MAX_ROWS:,} rows can be tested in one request')
        if not rows:
            raise ValueError('CSV contains no data rows')
        frame = pd.DataFrame(rows, columns=header)
        iraqi=profile=='iraqi';clinical=profile=='clinical'
        categorical=('gender','smoking_history') if clinical else ('Gender',) if iraqi else ()
        numeric = [column for column in features if column not in categorical]
        for column in numeric + ([target] if target in frame and not iraqi else []):
            frame[column] = pd.to_numeric(frame[column], errors='raise')
        if frame.isna().any().any():
            raise ValueError('All cells must be filled for batch testing')
        if clinical:
            validate_features(frame[features])
        elif iraqi:
            # Inference batches may legitimately contain only one known class.
            # Training validation keeps its stricter both-class requirement.
            validate_iraqi_frame(frame[features+([target] if target in frame else [])],labeled=target in frame,minimum_rows=1,minimum_per_class=0)
            if target in frame: frame[target]=frame[target].astype(str).str.strip().str.upper().eq('Y').astype(int)
        else:
            for column, (low, high) in PIMA_BOUNDS.items():
                values = frame[column].to_numpy(dtype=float)
                if not np.isfinite(values).all() or np.any((values < low) | (values > high)):
                    raise ValueError(f'{column} must be finite and in [{low}, {high}]')
        if target in frame and not frame[target].isin([0, 1]).all():
            raise ValueError(f'{target} must contain only 0 or 1')
        return frame
    except (UnicodeError, csv.Error, StopIteration) as exc:
        raise ValueError('Use a valid, non-empty UTF-8 CSV with one header row') from exc


def summarize(probabilities: np.ndarray, predictions: np.ndarray, labels: np.ndarray | None) -> dict[str, Any]:
    n = len(predictions)
    result = {'rows': n, 'predicted_positive': int(predictions.sum()),
              'mean_probability': float(probabilities.mean()), 'metrics': None}
    if labels is not None:
        tn, fp, fn, tp = np.bincount(2 * labels + predictions, minlength=4).tolist()
        precision=tp/(tp+fp) if tp+fp else 0.;recall=tp/(tp+fn) if tp+fn else 0.
        specificity=tn/(tn+fp) if tn+fp else 0.;negative_precision=tn/(tn+fn) if tn+fn else 0.
        f1=2*precision*recall/(precision+recall) if precision+recall else 0.
        negative_f1=2*negative_precision*specificity/(negative_precision+specificity) if negative_precision+specificity else 0.
        result['metrics'] = {'accuracy': (tn + tp) / n,
                             'precision': precision if tp+fp else None,
                             'recall': recall if tp+fn else None,
                             'specificity': specificity if tn+fp else None,'balanced_accuracy':(specificity+recall)/2 if tn+fp and tp+fn else None,
                             'f1_score': f1 if 2*tp+fp+fn else None,
                             'negative_precision':negative_precision if tn+fn else None,'negative_f1':negative_f1 if 2*tn+fn+fp else None,'macro_f1':(f1+negative_f1)/2 if tn+fp and tp+fn else None,
                             'always_negative_accuracy': (tn + fp) / n,
                             'positive_labels': tp + fn,
                             'confusion_matrix': [[tn, fp], [fn, tp]]}
    return result


def evaluate_batch(payload: bytes, filename: str, model_id: str) -> dict[str, Any]:
    pipeline, metadata = load_model(model_id)
    features = metadata.get('feature_columns')
    if features == CLINICAL_FEATURES:
        profile, target = 'clinical', 'diabetes'
    elif features==IRAQI_FEATURES:
        profile,target='iraqi',IRAQI_TARGET
    elif features == PIMA_FEATURE_COLUMNS:
        profile, target = 'pima', 'Outcome'
    else:
        raise ValueError('Saved model uses an unsupported input schema')
    files = read_csv_bundle(payload, filename)
    frames, total, labeled = [], 0, None
    for name, body in files:
        try:
            frame = parse_csv(body, features, target, profile)
        except ValueError as exc:
            raise ValueError(f'{name}: {exc}') from exc
        total += len(frame)
        if total > MAX_ROWS:
            raise ValueError(f'At most {MAX_ROWS:,} total rows can be tested in one request')
        has_labels = target in frame
        if labeled is not None and labeled != has_labels:
            raise ValueError('All files in one ZIP must either include labels or all omit labels')
        labeled = has_labels
        frames.append((name, frame))
    combined = pd.concat([frame[features] for _, frame in frames], ignore_index=True)
    if combined.duplicated(subset=features).any():
        raise ValueError('Duplicate feature records within or across files would double-count results; remove duplicates')
    threshold = metadata.get('decision_threshold')
    if threshold is not None and not 0 <= float(threshold) <= 1:
        raise ValueError('Saved model has an invalid decision threshold')
    all_probability, all_predictions, all_labels, groups, records = [], [], [], [], []
    for name, frame in frames:
        x = frame[features].to_numpy(dtype=object if profile in ('clinical','iraqi') else float)
        for i, column in enumerate(features):
            if column in metadata.get('preprocessing', {}).get('zero_to_nan_columns', []):
                x[x[:, i] == 0, i] = np.nan
        classes = list(pipeline.classes_)
        if set(classes) != {0, 1}:
            raise ValueError('Saved model must use binary 0/1 classes')
        probability = np.asarray(pipeline.predict_proba(x))[:, classes.index(1)]
        if not np.isfinite(probability).all() or np.any((probability < 0) | (probability > 1)):
            raise ValueError('Saved model returned invalid probabilities')
        predictions = (probability >= float(threshold)).astype(int) if threshold is not None else np.asarray(pipeline.predict(x), dtype=int)
        if not np.isin(predictions, [0, 1]).all():
            raise ValueError('Saved model returned invalid classes')
        labels = frame[target].to_numpy(dtype=int) if labeled else None
        groups.append({'file': name, **summarize(probability, predictions, labels)})
        all_probability.extend(probability.tolist()); all_predictions.extend(predictions.tolist())
        if labeled:
            all_labels.extend(labels.tolist())
        for index in range(len(frame)):
            records.append({'file': name, 'row': index + 2, 'probability': float(probability[index]),
                            'prediction': int(predictions[index]), 'actual': int(labels[index]) if labeled else None})
    return {'model_id': model_id, 'model_version': metadata.get('model_version', 'unknown'),
            'training_method': metadata.get('training_method', 'unknown'),
            'input_profile': 'clinical-demographic-v1' if profile=='clinical' else 'iraqi-clinical-v1' if profile=='iraqi' else 'pima-v1',
            'decision_threshold': threshold, 'has_labels': bool(labeled),
            'evaluation_scope': 'uploaded_records_only_no_training',
            'overall': summarize(np.array(all_probability), np.array(all_predictions), np.array(all_labels) if labeled else None),
            'groups': groups, 'records': records,
            'notice': 'Research demo evaluation of uploaded records. No training or threshold selection occurred. Synthetic results do not establish clinical accuracy. Raw uploads are processed temporarily and are not retained in dataset storage or assessment history.'}
