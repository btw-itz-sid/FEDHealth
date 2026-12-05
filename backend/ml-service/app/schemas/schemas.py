"""FedHealth ML Service — Pydantic Schemas for API validation"""

from pydantic import BaseModel, Field, ConfigDict
from typing import Any, Literal, Optional


# ---- Dataset Schemas ----

class DatasetValidationResponse(BaseModel):
    is_valid: bool
    errors: list[str]
    warnings: list[str]
    stats: dict[str, Any]


# ---- Training Schemas ----

class TrainRequest(BaseModel):
    """Request to train a centralized model."""
    dataset_path: Optional[str] = Field(
        None,
        description="Path to CSV file. If not provided, uses data/diabetes.csv"
    )
    random_seed: int = Field(42, ge=0, le=999999, description="Random seed for reproducibility")
    test_size: float = Field(0.2, gt=0.05, lt=0.5, description="Fraction of data for testing")
    balance_classes: bool = Field(False, description="Up-weight the minority (diabetes) class")
    optimize: bool = Field(False, description="Compare centralized predictors by development-only CV, then refit")
    experiment_id: Optional[str] = Field(None, description="Associated experiment ID")
    experiment_name: Optional[str] = Field(None, description="Experiment name")


class TrainResponse(BaseModel):
    model_id: str
    model_version: str
    model_type: str
    training_method: str
    feature_columns: list[str]
    dataset_fingerprint: str
    metrics: dict[str, Any]
    training_config: dict[str, Any]
    created_at: str
    status: str


class FederatedTrainRequest(BaseModel):
    """Request to run a federated (FedAvg) or local-only simulation."""
    hospital_dataset_paths: Optional[list[str]] = Field(None, min_length=4, max_length=4)
    hospital_names: Optional[list[str]] = Field(None, min_length=4, max_length=4)
    dataset_path: Optional[str] = Field(
        None,
        description="Dataset filename in data/uploads or data/. Defaults to diabetes.csv",
    )
    training_method: Literal["fedavg", "fedprox", "local_only"] = "fedavg"
    proximal_mu: float = Field(0.0, ge=0, le=10, description="FedProx proximal coefficient; 0 for FedAvg")
    model_family: Literal["logistic", "mlp"] = Field("logistic", description="Logistic regression or a one-hidden-layer network")
    hidden_units: int = Field(16, ge=2, le=64)
    dirichlet_alpha: float = Field(0.5, ge=0.01, le=100, description="Label-skew strength for non-IID partitions; smaller is more skewed")
    tune_threshold: bool = Field(False, description="Choose the decision cutoff on validation records by F1")
    partition_type: Literal["iid", "non_iid"] = "iid"
    num_clients: int = Field(5, ge=2, le=20)
    num_rounds: int = Field(10, ge=1, le=100)
    local_epochs: int = Field(5, ge=1, le=50)
    learning_rate: float = Field(0.1, gt=0, le=1)
    batch_size: int = Field(32, ge=8, le=256)
    random_seed: int = Field(42, ge=0, le=999999)
    test_size: float = Field(0.2, gt=0.05, lt=0.5)
    dp_enabled: bool = False
    dp_epsilon: float = Field(1.0, ge=0.05, le=100)
    dp_delta: float = Field(1e-5, gt=0, lt=0.1)
    dp_clip_norm: float = Field(1.0, gt=0, le=100)
    balance_classes: bool = False
    optimize: bool = Field(False, description="Training-only CV selection followed by full-development refit; IID FedAvg only")
    experiment_id: Optional[str] = None
    experiment_name: Optional[str] = None


class FederatedTrainResponse(BaseModel):
    model_id: Optional[str]
    model_version: Optional[str]
    model_type: str
    training_method: str
    feature_columns: list[str]
    dataset_fingerprint: str
    metrics: dict[str, Any]
    rounds: list[dict[str, Any]]
    clients: list[dict[str, Any]]
    training_config: dict[str, Any]
    created_at: str
    status: str


# ---- Prediction Schemas ----

class PredictionRequest(BaseModel):
    """Input features for diabetes risk prediction."""
    Pregnancies: float = Field(..., ge=0, le=20, description="Number of pregnancies")
    Glucose: float = Field(..., ge=0, le=300, description="Plasma glucose concentration (mg/dL)")
    BloodPressure: float = Field(..., ge=0, le=200, description="Diastolic blood pressure (mm Hg)")
    SkinThickness: float = Field(..., ge=0, le=100, description="Triceps skin fold thickness (mm)")
    Insulin: float = Field(..., ge=0, le=1000, description="2-Hour serum insulin (μU/mL)")
    BMI: float = Field(..., ge=0, le=80, description="Body mass index (kg/m²)")
    DiabetesPedigreeFunction: float = Field(
        ..., ge=0, le=3.0,
        description="Diabetes pedigree function"
    )
    Age: float = Field(..., ge=1, le=120, description="Age in years")
    model_id: Optional[str] = Field(None, description="Specific model ID. If null, uses latest.")


class ClinicalPredictionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    gender: Literal['Female', 'Male', 'Other']
    age: float = Field(ge=.01, le=120, allow_inf_nan=False)
    hypertension: Literal[0, 1]
    heart_disease: Literal[0, 1]
    smoking_history: Literal['No Info', 'never', 'former', 'current', 'not current', 'ever']
    bmi: float = Field(ge=10, le=100, allow_inf_nan=False)
    HbA1c_level: float = Field(ge=2, le=20, allow_inf_nan=False)
    blood_glucose_level: float = Field(ge=20, le=500, allow_inf_nan=False)
    model_id: str = Field(min_length=1, max_length=128)


class IraqiPredictionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    Gender: Literal['F','M']
    AGE: float = Field(gt=0, le=120, allow_inf_nan=False)
    Urea: float = Field(ge=0, le=1000, allow_inf_nan=False)
    Cr: float = Field(ge=0, le=10000, allow_inf_nan=False)
    HbA1c: float = Field(ge=0, le=100, allow_inf_nan=False)
    Chol: float = Field(ge=0, le=100, allow_inf_nan=False)
    TG: float = Field(ge=0, le=1000, allow_inf_nan=False)
    HDL: float = Field(ge=0, le=100, allow_inf_nan=False)
    LDL: float = Field(ge=0, le=1000, allow_inf_nan=False)
    VLDL: float = Field(ge=0, le=1000, allow_inf_nan=False)
    BMI: float = Field(ge=0, le=200, allow_inf_nan=False)
    model_id: str = Field(min_length=1, max_length=128)


class IraqiExplanationRequest(IraqiPredictionRequest):
    expected_version: str = Field(min_length=1,max_length=128)
    expected_probability: float = Field(ge=0,le=1,allow_inf_nan=False)
    expected_prediction: Literal[0,1]


class PredictionResponse(BaseModel):
    decision_threshold: Optional[float] = None
    prediction: int
    probability: float
    risk_level: str
    risk_label: str
    model_id: str
    model_version: str
    model_type: str
    training_method: str
    feature_columns: list[str]
    disclaimer: str


# ---- Model Schemas ----

class ModelSummary(BaseModel):
    model_id: str
    model_version: str
    model_type: str
    training_method: str
    created_at: str
    status: str
    metrics: Optional[dict[str, Any]] = None
    feature_columns: list[str] = []
    training_config: Optional[dict[str, Any]] = None


class ModelListResponse(BaseModel):
    models: list[ModelSummary]
    total: int
