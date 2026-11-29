"""Internal authenticated conversion of global parameters to an inactive candidate artifact."""
import json
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler

from ..config import MODELS_DIR, PIMA_FEATURE_COLUMNS, PIMA_ZERO_INVALID_COLUMNS
from ..services.federated_service import _save_model
from .training import training_slot
from fastapi import Depends

router = APIRouter(dependencies=[Depends(training_slot)])


class FederationArtifactRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    session_id: UUID
    protocol_id: Literal['pima-logreg-fixed-v1']
    parameters: Annotated[list[FiniteFloat], Field(min_length=9, max_length=9)]
    num_rounds: Annotated[int, Field(ge=1, le=50)]
    metrics: dict


@router.post('/models/from-federation')
def register_federation(request: FederationArtifactRequest):
    model_id = f'network_fedavg_{request.session_id.hex}'
    existing = MODELS_DIR / model_id / 'metadata.json'
    if existing.exists():
        metadata = json.loads(existing.read_text())
        if metadata['training_config']['final_parameters'] != request.parameters:
            raise HTTPException(409, 'Session artifact already exists with different parameters')
        return metadata
    centers = np.array([0., 100., 70., 20., 100., 25., .5, 40.])
    scales = np.array([5., 50., 30., 20., 100., 15., .5, 20.])
    imputer = SimpleImputer(strategy='median').fit(centers.reshape(1, -1))
    scaler = StandardScaler().fit(np.stack([centers - scales, centers + scales]))
    metadata = {
        'model_id': model_id, 'model_version': f'network-v1-{request.session_id.hex[:12]}',
        'model_type': 'logistic_regression', 'training_method': 'fedavg',
        'feature_columns': PIMA_FEATURE_COLUMNS, 'target_column': 'Outcome',
        'dataset_fingerprint': None,  # No dataset was received by the coordinator.
        'preprocessing': {'zero_to_nan_columns': PIMA_ZERO_INVALID_COLUMNS, 'imputer_strategy': 'fixed_demo_values',
                          'scaler': 'fixed_demo_centers_scales', 'fixed_centers': centers.tolist(), 'fixed_scales': scales.tolist()},
        'training_config': {'hospital_data_mode': 'independent_network_clients', 'protocol_id': request.protocol_id,
                            'federation_session_id': str(request.session_id), 'num_clients': 4,
                            'num_rounds': request.num_rounds, 'final_parameters': request.parameters,
                            'decision_threshold': .5, 'preprocessing_scope': 'fixed_public_demo_constants_v1'},
        'metrics': request.metrics, 'decision_threshold': .5,
        'created_at': datetime.now(timezone.utc).isoformat(), 'status': 'ready',
    }
    _save_model(np.array(request.parameters[:-1]), request.parameters[-1], imputer, scaler, metadata)
    return metadata
