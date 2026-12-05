"""Internal authenticated conversion of global parameters to an inactive candidate artifact."""
import json
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

import numpy as np
import joblib
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler

from ..config import MODELS_DIR, PIMA_FEATURE_COLUMNS, PIMA_ZERO_INVALID_COLUMNS
from ..services.federated_service import _save_model
from ..services.clinical_profile import PROTOCOL as CLINICAL_PROTOCOL, FEATURES as CLINICAL_FEATURES, PARAMETERS as CLINICAL_PARAMETERS, ClinicalEncoder
from ..services.iraqi_profile import PROTOCOL as IRAQI_PROTOCOL, FEATURES as IRAQI_FEATURES, PARAMETER_COUNT as IRAQI_PARAMETER_COUNT, IraqiEncoder, IraqiMLPClassifier, IraqiResearchPipeline
from ..services.iraqi_research_profile import PROTOCOL as IRAQI_RESEARCH_PROTOCOL, encoder as research_encoder
from .training import training_slot
from fastapi import Depends

router = APIRouter(dependencies=[Depends(training_slot)])


class FederationArtifactRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    session_id: UUID
    protocol_id: Literal['pima-logreg-fixed-v1', 'clinical-poly-logreg-v1', 'iraqi-mlp-fedavg-v1', 'iraqi-research-mlp-fedavg-v2']
    parameters: Annotated[list[FiniteFloat], Field(min_length=9, max_length=7000)]
    num_rounds: Annotated[int, Field(ge=1, le=50)]
    metrics: dict

    @model_validator(mode='after')
    def check_parameter_schema(self):
        expected = IRAQI_RESEARCH_PROTOCOL['parameterCount'] if self.protocol_id == IRAQI_RESEARCH_PROTOCOL['id'] else IRAQI_PARAMETER_COUNT if self.protocol_id == IRAQI_PROTOCOL['id'] else len(CLINICAL_PARAMETERS) if self.protocol_id == CLINICAL_PROTOCOL['id'] else 9
        if len(self.parameters) != expected:
            raise ValueError('Parameter vector does not match the selected protocol')
        return self


@router.post('/models/from-federation')
def register_federation(request: FederationArtifactRequest):
    model_id = f'network_fedavg_{request.session_id.hex}'
    existing = MODELS_DIR / model_id / 'metadata.json'
    if existing.exists():
        metadata = json.loads(existing.read_text())
        if metadata['training_config']['final_parameters'] != request.parameters or metadata['training_config']['protocol_id'] != request.protocol_id:
            raise HTTPException(409, 'Session artifact already exists with different parameters')
        return metadata
    if request.protocol_id == CLINICAL_PROTOCOL['id']:
        classifier = LogisticRegression()
        classifier.coef_ = np.array(request.parameters[:-1]).reshape(1, -1)
        classifier.intercept_ = np.array([request.parameters[-1]])
        classifier.classes_ = np.array([0, 1])
        classifier.n_features_in_ = len(CLINICAL_PARAMETERS) - 1
        pipeline = Pipeline([('encoder', ClinicalEncoder().fit(None)), ('classifier', classifier)])
        metadata = {
            'model_id': model_id, 'model_version': f'network-clinical-v1-{request.session_id.hex[:12]}',
            'model_type': 'fixed_polynomial_logistic_regression', 'training_method': 'fedavg',
            'input_profile': 'clinical-demographic-v1', 'feature_columns': CLINICAL_FEATURES, 'target_column': 'diabetes',
            'dataset_fingerprint': None, 'preprocessing': {'zero_to_nan_columns': [], 'encoder': CLINICAL_PROTOCOL['encoder']},
            'training_config': {'hospital_data_mode': 'independent_network_clients', 'protocol_id': request.protocol_id,
                'federation_session_id': str(request.session_id), 'num_clients': 4, 'num_rounds': request.num_rounds,
                'final_parameters': request.parameters, 'decision_threshold': CLINICAL_PROTOCOL['decisionThreshold'],
                'protocol': CLINICAL_PROTOCOL, 'preprocessing_scope': 'fixed_shared_clinical_coordinates_v1'},
            'metrics': request.metrics, 'decision_threshold': CLINICAL_PROTOCOL['decisionThreshold'],
            'created_at': datetime.now(timezone.utc).isoformat(), 'status': 'ready',
            'research_context': 'Current-status classification using contemporaneous HbA1c/glucose. Not future-risk prediction or clinical validation.',
        }
        folder = MODELS_DIR / model_id
        folder.mkdir(parents=True, exist_ok=True)
        joblib.dump(pipeline, folder / 'pipeline.joblib')
        (folder / 'metadata.json').write_text(json.dumps(metadata, indent=2), encoding='utf8')
        return metadata
    if request.protocol_id in (IRAQI_PROTOCOL['id'], IRAQI_RESEARCH_PROTOCOL['id']):
        protocol = IRAQI_RESEARCH_PROTOCOL if request.protocol_id == IRAQI_RESEARCH_PROTOCOL['id'] else IRAQI_PROTOCOL
        classifier=IraqiMLPClassifier(protocol=protocol).set_parameters(request.parameters)
        pipeline=IraqiResearchPipeline(research_encoder() if protocol is IRAQI_RESEARCH_PROTOCOL else IraqiEncoder().fit(None),classifier)
        metadata={
            'model_id':model_id,'model_version':f'iraqi-network-{protocol["architecture"][0]}-{request.session_id.hex[:12]}',
            'model_type':'fedavg_iraqi_mlp','training_method':'fedavg','input_profile':'iraqi-clinical-v1',
            'feature_columns':IRAQI_FEATURES,'target_column':'CLASS','dataset_fingerprint':None,
            'preprocessing':{'encoder':protocol['encoder'],'centers':protocol['centers'],'scales':protocol['scales'],
                'hinge_knots':protocol.get('hingeKnots'), 'encoder_provenance':protocol.get('encoderProvenance'),
                'excluded_columns':IRAQI_PROTOCOL['excludedColumns'],'positive_label':'Y','negative_labels':['N','P']},
            'training_config':{'hospital_data_mode':'independent_network_clients','protocol_id':request.protocol_id,
                'federation_session_id':str(request.session_id),'num_clients':4,'num_rounds':request.num_rounds,
                'architecture':protocol['architecture'],'activation':protocol['activation'],
                'optimizer':protocol['optimizer'],'learning_rate':protocol['learningRate'],
                'batch_size':protocol['batchSize'],'local_epochs':protocol['localEpochs'],
                'final_parameters':request.parameters,'decision_threshold':protocol['decisionThreshold'],
                'protocol':protocol,'preprocessing_scope':protocol.get('encoderProvenance',{}).get('evaluationRestriction','fixed_shared_public_iraqi_coordinates_v1')},
            'metrics':request.metrics,'decision_threshold':IRAQI_PROTOCOL['decisionThreshold'],
            'created_at':datetime.now(timezone.utc).isoformat(),'status':'ready',
            'research_context':'Public Iraqi dataset profile. N and P are grouped as not currently classified diabetic; not a clinical diagnosis or future-risk forecast.'}
        folder=MODELS_DIR/model_id;folder.mkdir(parents=True,exist_ok=True)
        joblib.dump(pipeline,folder/'pipeline.joblib');(folder/'metadata.json').write_text(json.dumps(metadata,indent=2),encoding='utf8')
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
