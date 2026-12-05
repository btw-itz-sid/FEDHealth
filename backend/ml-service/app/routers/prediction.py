"""FedHealth ML Service — Prediction router"""

from fastapi import APIRouter, HTTPException, File, Form, UploadFile

from ..schemas.schemas import (
    ModelListResponse,
    ModelSummary,
    PredictionRequest,
    PredictionResponse,
    ClinicalPredictionRequest,
    IraqiPredictionRequest,
    IraqiExplanationRequest,
)
from ..services.prediction_service import get_available_models, predict

router = APIRouter()

@router.post('/predict/iraqi/explain')
def explain_iraqi_prediction(request:IraqiExplanationRequest):
    from ..services.iraqi_explainability import explain
    try:
        features=request.model_dump(exclude={'model_id','expected_version','expected_probability','expected_prediction'})
        return explain(features,request.model_id,request.expected_version,request.expected_probability,request.expected_prediction)
    except FileNotFoundError as exc:raise HTTPException(503,'This model has no installed training-only explanation reference') from exc
    except ImportError as exc:raise HTTPException(503,'The SHAP runtime is unavailable') from exc
    except ValueError as exc:raise HTTPException(409,str(exc)) from exc


@router.post('/predict/batch')
def make_batch_prediction(file: UploadFile = File(...), model_id: str = Form(...)):
    from ..services.batch_evaluation_service import evaluate_batch, MAX_UPLOAD_BYTES
    try:
        payload = file.file.read(MAX_UPLOAD_BYTES + 1)
        return evaluate_batch(payload, file.filename or '', model_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, 'The saved model artifact is unavailable') from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    finally:
        file.file.close()


@router.post('/predict/clinical', response_model=PredictionResponse)
def make_clinical_prediction(request: ClinicalPredictionRequest):
    from ..services.prediction_service import load_model
    from ..services.clinical_profile import FEATURES
    try:
        _, metadata = load_model(request.model_id)
        if metadata.get('feature_columns') != FEATURES:
            raise ValueError('Selected model does not use the clinical-demographic input profile')
        return PredictionResponse(**predict(request.model_dump(exclude={'model_id'}), request.model_id))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post('/predict/iraqi', response_model=PredictionResponse)
def make_iraqi_prediction(request: IraqiPredictionRequest):
    from ..services.prediction_service import load_model
    from ..services.iraqi_profile import FEATURES
    try:
        _,metadata=load_model(request.model_id)
        if metadata.get('feature_columns')!=FEATURES or metadata.get('input_profile')!='iraqi-clinical-v1':
            raise ValueError('Selected model does not use the Iraqi clinical profile')
        return PredictionResponse(**predict(request.model_dump(exclude={'model_id'}),request.model_id))
    except ValueError as exc: raise HTTPException(400,str(exc)) from exc
    except FileNotFoundError as exc: raise HTTPException(404,str(exc)) from exc


@router.post(
    "/predict",
    response_model=PredictionResponse,
    summary="Get diabetes risk prediction",
)
def make_prediction(request: PredictionRequest):
    """Submit patient features for diabetes risk prediction.

    Uses the specified model or the latest available model.
    Returns the binary prediction, probability, risk level,
    and an explicit research disclaimer.

    This is a RESEARCH ESTIMATE, not a clinical diagnosis.
    """
    features = {
        "Pregnancies": request.Pregnancies,
        "Glucose": request.Glucose,
        "BloodPressure": request.BloodPressure,
        "SkinThickness": request.SkinThickness,
        "Insulin": request.Insulin,
        "BMI": request.BMI,
        "DiabetesPedigreeFunction": request.DiabetesPedigreeFunction,
        "Age": request.Age,
    }

    try:
        result = predict(features=features, model_id=request.model_id)
        return PredictionResponse(**result)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get(
    "/models",
    response_model=ModelListResponse,
    summary="List available trained models",
)
def list_models():
    """List all trained models that are ready for inference."""
    models_data = get_available_models()
    models = [
        ModelSummary(
            model_id=m["model_id"],
            model_version=m["model_version"],
            model_type=m["model_type"],
            training_method=m["training_method"],
            created_at=m["created_at"],
            status=m["status"],
            metrics=m.get("metrics"),
            feature_columns=m.get('feature_columns', []),
            training_config=m.get('training_config'),
        )
        for m in models_data
    ]
    return ModelListResponse(models=models, total=len(models))
