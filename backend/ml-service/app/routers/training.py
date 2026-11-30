"""FedHealth ML Service — Training router"""

import os
from threading import Lock
from fastapi import APIRouter, Depends, HTTPException
import pandas as pd

from ..schemas.schemas import (
    FederatedTrainRequest,
    FederatedTrainResponse,
    TrainRequest,
    TrainResponse,
)
from ..services.dataset_service import load_csv, resolve_dataset_path, validate_dataset
from ..services.federated_service import train_federated
from ..services.training_service import train_centralized

training_lock = Lock()


def training_slot():
    if not training_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Another training run is still in progress. Try again after it finishes.")
    try:
        yield
    finally:
        training_lock.release()


router = APIRouter(dependencies=[Depends(training_slot)])


def _load_validated_dataset(dataset_path: str | None) -> pd.DataFrame:
    try:
        df = load_csv(resolve_dataset_path(dataset_path))
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    if len(df) > int(os.getenv("MAX_TRAINING_ROWS", "10000")):
        raise HTTPException(status_code=400, detail="Dataset exceeds this deployment's training row limit")
    if "Outcome" in df and df["Outcome"].value_counts().min() < 20:
        raise HTTPException(status_code=400, detail="Training requires at least 20 labeled records per Outcome class")
    validation = validate_dataset(df)
    if not validation.is_valid:
        raise HTTPException(
            status_code=400,
            detail=f"Dataset validation failed: {validation.errors}",
        )
    return df


@router.post(
    "/train/centralized",
    response_model=TrainResponse,
    summary="Train a centralized baseline or CV-selected predictor",
)
def train_centralized_model(request: TrainRequest):
    """Train a logistic regression model on the full dataset (centralized baseline).

    Steps:
    1. Load and validate the dataset
    2. Preprocess (zero→NaN for PIMA columns)
    3. Split train/test with stratification
    4. Train logistic regression pipeline
    5. Evaluate on held-out test set
    6. Save model artifact and metadata

    Returns the model ID, metrics, and training configuration.
    """
    df = _load_validated_dataset(request.dataset_path)

    try:
        result = train_centralized(
            df=df,
            random_seed=request.random_seed,
            test_size=request.test_size,
            balance_classes=request.balance_classes,
            optimize=request.optimize,
            experiment_id=request.experiment_id,
            experiment_name=request.experiment_name,
        )

        return TrainResponse(
            model_id=result["model_id"],
            model_version=result["model_version"],
            model_type=result["model_type"],
            training_method=result["training_method"],
            feature_columns=result["feature_columns"],
            dataset_fingerprint=result["dataset_fingerprint"],
            metrics=result["metrics"],
            training_config=result["training_config"],
            created_at=result["created_at"],
            status=result["status"],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Training failed: {type(exc).__name__}: {str(exc)}",
        )


@router.post(
    "/train/federated",
    response_model=FederatedTrainResponse,
    summary="Run a FedAvg or local-only simulation",
)
def train_federated_model(request: FederatedTrainRequest):
    """Simulate federated training across partitioned clients.

    - fedavg: clients train locally from the global weights each round and the
      server averages their updates (optionally with differential privacy).
    - local_only: clients never share anything; metrics are averaged across clients.

    Rounds use validation data. Test data is evaluated only after training.
    This synchronous route runs in FastAPI's thread pool so training does not
    block the event loop used by health checks and prediction requests.
    """
    hospitals = [_load_validated_dataset(path) for path in request.hospital_dataset_paths] if request.hospital_dataset_paths else None
    df = hospitals[0] if hospitals else _load_validated_dataset(request.dataset_path)
    if hospitals and sum(map(len, hospitals)) > int(os.getenv("MAX_TRAINING_ROWS", "10000")):
        raise HTTPException(status_code=400, detail="Combined hospital records exceed this deployment's training row limit")

    try:
        result = train_federated(
            df=df,
            hospital_datasets=hospitals,
            hospital_names=request.hospital_names,
            training_method=request.training_method,
            partition_type=request.partition_type,
            num_clients=request.num_clients,
            num_rounds=request.num_rounds,
            local_epochs=request.local_epochs,
            learning_rate=request.learning_rate,
            batch_size=request.batch_size,
            random_seed=request.random_seed,
            test_size=request.test_size,
            dp_enabled=request.dp_enabled,
            dp_epsilon=request.dp_epsilon,
            dp_delta=request.dp_delta,
            dp_clip_norm=request.dp_clip_norm,
            balance_classes=request.balance_classes,
            optimize=request.optimize,
            experiment_id=request.experiment_id,
            experiment_name=request.experiment_name,
            proximal_mu=request.proximal_mu,
            model_family=request.model_family,
            hidden_units=request.hidden_units,
            dirichlet_alpha=request.dirichlet_alpha,
            tune_threshold=request.tune_threshold,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Training failed: {type(exc).__name__}: {str(exc)}",
        )

    return FederatedTrainResponse(**result)
