"""FedHealth ML Service — Federated Learning Service

Simulated federated training on PIMA, with logistic regression or a small network:
- Client partitioning: IID (uniform) or non-IID (Dirichlet label skew, configurable alpha)
- Local training: mini-batch SGD starting from the current global weights
- Aggregation: FedAvg (sample-weighted mean of client weights)
- FedProx: the same aggregation with a proximal term in every client's objective
- Optional differential privacy: per-client update clipping + Gaussian noise
- Local-only baseline: every client trains alone, no aggregation
- Optional class balancing: per-sample weights that up-weight the minority class

Simulation assumptions (documented for the research report):
- Single-CSV mode fits imputer/scaler statistics on the pooled training split.
  Separate-hospital mode uses fixed educational constants shared by every client;
  these constants have no established clinical validity.
- Separate-hospital mode computes class weights only from each client's training
  labels; legacy single-CSV comparisons use pooled training prevalence.
- Validation monitors rounds; test is evaluated only after the final round.
- Clients are logical partitions in one process, not isolated remote hospitals.
- Seeded clipping/noise is educational and does not certify differential privacy.
"""

import json
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

import joblib
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ..config import (
    MODELS_DIR,
    PIMA_FEATURE_COLUMNS,
    PIMA_TARGET_COLUMN,
    PIMA_ZERO_INVALID_COLUMNS,
)
from .training_service import compute_dataset_fingerprint, compute_metrics, preprocess_pima
from .aggregation_service import ClientUpdate, aggregate_updates
from .evaluation_service import EVALUATION_PROTOCOL, VALIDATION_FRACTION, EvaluationSplit, make_evaluation_split
from .feature_service import SharedFeatureMap
from .optimization_service import (select_configuration, select_decision_threshold, OPTIMIZATION_PROTOCOL,
    OPTIMIZED_ROUNDS, OPTIMIZED_EPOCHS, OPTIMIZED_LR, OPTIMIZED_BATCH)
from . import neural_model

DIRICHLET_ALPHA = 0.5
MIN_CLIENT_SAMPLES = 10
L2_PENALTY = 1e-4


# ---- Partitioning ----

def partition_iid(y: np.ndarray, num_clients: int, rng: np.random.Generator) -> list[np.ndarray]:
    return [np.sort(s) for s in np.array_split(rng.permutation(len(y)), num_clients)]


def partition_non_iid(
    y: np.ndarray,
    num_clients: int,
    rng: np.random.Generator,
    alpha: float = DIRICHLET_ALPHA,
) -> list[np.ndarray]:
    """Dirichlet label-skew partition (Hsu et al., 2019).

    For each class, client shares are drawn from Dir(alpha). Smaller alpha
    means more skew. Retries until every client has MIN_CLIENT_SAMPLES.
    """
    classes = np.unique(y)
    for _ in range(100):
        buckets: list[list[int]] = [[] for _ in range(num_clients)]
        for cls in classes:
            idx = rng.permutation(np.where(y == cls)[0])
            shares = rng.dirichlet([alpha] * num_clients)
            cuts = (np.cumsum(shares) * len(idx)).astype(int)[:-1]
            for client_id, part in enumerate(np.split(idx, cuts)):
                buckets[client_id].extend(part.tolist())
        if min(len(b) for b in buckets) >= MIN_CLIENT_SAMPLES:
            return [np.sort(np.array(b, dtype=int)) for b in buckets]
    raise ValueError(
        f"Could not build a non-IID partition with at least {MIN_CLIENT_SAMPLES} "
        f"samples per client. Use fewer clients."
    )


# ---- Model primitives ----

def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def _predict_proba(w: np.ndarray, b: float, X: np.ndarray) -> np.ndarray:
    return _sigmoid(X @ w + b)


def _probability_loss(proba: np.ndarray, y: np.ndarray) -> float:
    p = np.clip(proba, 1e-12, 1 - 1e-12)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def _log_loss(w: np.ndarray, b: float, X: np.ndarray, y: np.ndarray) -> float:
    return _probability_loss(_predict_proba(w, b, X), y)


def local_sgd(
    w: np.ndarray,
    b: float,
    X: np.ndarray,
    y: np.ndarray,
    epochs: int,
    learning_rate: float,
    batch_size: int,
    rng: np.random.Generator,
    sample_weight: Optional[np.ndarray] = None,
    l2_penalty: float = L2_PENALTY,
    proximal_mu: float = 0.0,
) -> tuple[np.ndarray, float]:
    """Mini-batch SGD on (optionally weighted) logistic loss with a small L2 penalty.

    FedProx (Li et al., 2020) adds mu/2 * ||theta - theta_global||^2, where the
    global model is this call's starting point. mu = 0 is plain FedAvg.
    """
    global_w, global_b = w, b
    w = w.copy()
    n = len(y)
    for _ in range(epochs):
        order = rng.permutation(n)
        for start in range(0, n, batch_size):
            batch = order[start:start + batch_size]
            Xb, yb = X[batch], y[batch]
            err = _predict_proba(w, b, Xb) - yb
            if sample_weight is not None:
                err = err * sample_weight[batch]
            grad_w = Xb.T @ err / len(batch) + l2_penalty * w
            grad_b = float(err.mean())
            if proximal_mu:
                grad_w += proximal_mu * (w - global_w)
                grad_b += proximal_mu * (b - global_b)
            w -= learning_rate * grad_w
            b -= learning_rate * grad_b
    return w, b


def evaluate_probabilities(proba: np.ndarray, y: np.ndarray, threshold: float = 0.5) -> dict[str, Any]:
    metrics = compute_metrics(y_true=y, y_pred=(proba >= threshold).astype(int), y_proba=proba)
    metrics["loss"] = round(_probability_loss(proba, y), 6)
    return metrics


def evaluate(w: np.ndarray, b: float, X: np.ndarray, y: np.ndarray, threshold: float = 0.5) -> dict[str, Any]:
    return evaluate_probabilities(_predict_proba(w, b, X), y, threshold)


# ---- Differential privacy ----

def gaussian_sigma(epsilon: float, delta: float, clip_norm: float) -> float:
    """Gaussian mechanism: sigma = C * sqrt(2 ln(1.25/delta)) / epsilon."""
    return clip_norm * float(np.sqrt(2 * np.log(1.25 / delta))) / epsilon


def privatize_update(
    delta_w: np.ndarray,
    delta_b: float,
    clip_norm: float,
    sigma: float,
    rng: np.random.Generator,
) -> tuple[np.ndarray, float, float]:
    """Clip a client update to L2 norm <= clip_norm, then add N(0, sigma^2) noise.

    Returns (noisy_delta_w, noisy_delta_b, pre_clip_norm).
    """
    flat = np.concatenate([delta_w, [delta_b]])
    norm = float(np.linalg.norm(flat))
    if norm > clip_norm:
        flat = flat * (clip_norm / norm)
    flat = flat + rng.normal(0.0, sigma, size=flat.shape)
    return flat[:-1], float(flat[-1]), norm


# ---- Persistence ----

def _save_model(
    w: np.ndarray,
    b: float,
    imputer: SimpleImputer,
    scaler: StandardScaler,
    metadata: dict[str, Any],
    feature_map: Optional[SharedFeatureMap] = None,
    classifier: Any = None,
) -> None:
    if classifier is None:
        classifier = LogisticRegression()
        classifier.coef_ = w.reshape(1, -1)
        classifier.intercept_ = np.array([b])
        classifier.classes_ = np.array([0, 1])
        classifier.n_features_in_ = len(w)

    steps = [("imputer", imputer), ("scaler", scaler)]
    if feature_map is not None:
        steps.append(("feature_map", feature_map))
    pipeline = Pipeline([*steps, ("classifier", classifier)])

    model_dir = MODELS_DIR / metadata["model_id"]
    model_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = model_dir / "pipeline.joblib"
    joblib.dump(pipeline, artifact_path)
    metadata["artifact_path"] = str(artifact_path)
    with open(model_dir / "metadata.json", "w") as f:
        json.dump(metadata, f, indent=2, default=str)


# ---- Runner ----

def train_federated(
    df: pd.DataFrame,
    training_method: str = "fedavg",
    partition_type: str = "iid",
    num_clients: int = 5,
    num_rounds: int = 10,
    local_epochs: int = 5,
    learning_rate: float = 0.1,
    batch_size: int = 32,
    random_seed: int = 42,
    test_size: float = 0.2,
    dp_enabled: bool = False,
    dp_epsilon: float = 1.0,
    dp_delta: float = 1e-5,
    dp_clip_norm: float = 1.0,
    balance_classes: bool = False,
    experiment_id: Optional[str] = None,
    experiment_name: Optional[str] = None,
    optimize: bool = False,
    hospital_datasets: Optional[list[pd.DataFrame]] = None,
    hospital_names: Optional[list[str]] = None,
    proximal_mu: float = 0.0,
    model_family: str = "logistic",
    hidden_units: int = 16,
    dirichlet_alpha: float = DIRICHLET_ALPHA,
    tune_threshold: bool = False,
) -> dict[str, Any]:
    if num_clients < 2 or num_rounds < 1 or local_epochs < 1 or batch_size < 1:
        raise ValueError("Use at least two clients and positive rounds, epochs and batch size")
    if not 0 < learning_rate <= 1:
        raise ValueError("Learning rate must be in (0, 1]")
    if training_method not in ("fedavg", "fedprox", "local_only"):
        raise ValueError(f"Unsupported training method: {training_method}")
    if partition_type not in ("iid", "non_iid"):
        raise ValueError(f"Unsupported partition type: {partition_type}")
    if model_family not in ("logistic", "mlp"):
        raise ValueError(f"Unsupported model family: {model_family}")
    is_mlp = model_family == "mlp"
    federated = training_method in ("fedavg", "fedprox")
    if training_method == "fedprox" and not 0 < proximal_mu <= 10:
        raise ValueError("FedProx needs a proximal coefficient mu in (0, 10]")
    if training_method != "fedprox" and proximal_mu:
        raise ValueError("The proximal coefficient mu is only used by FedProx")
    if is_mlp and (not federated or not 2 <= hidden_units <= 64):
        raise ValueError("The federated network requires FedAvg or FedProx and 2-64 hidden units")
    if not 0.01 <= dirichlet_alpha <= 100:
        raise ValueError("Dirichlet alpha must be in [0.01, 100]")
    if dp_enabled and (training_method != "fedavg" or is_mlp):
        raise ValueError("Differential privacy is only supported for FedAvg logistic regression")
    if tune_threshold and (not federated or dp_enabled or optimize):
        raise ValueError("Validation cutoff selection supports FedAvg or FedProx without added noise or automatic tuning")

    if optimize and (training_method != "fedavg" or dp_enabled or partition_type != "iid" or is_mlp):
        raise ValueError("Automatic optimization supports IID FedAvg logistic regression without added noise")

    started = time.time()
    rng = np.random.default_rng(random_seed)

    source_profiles = None
    hospital_partitions = None
    if hospital_datasets is not None:
        if len(hospital_datasets) != 4 or num_clients != 4:
            raise ValueError("Four-hospital mode requires exactly four datasets and four clients")
        if hospital_names is not None and len(hospital_names) != 4:
            raise ValueError("Provide exactly four hospital source names")
        if not federated or optimize or partition_type != "iid":
            raise ValueError("Separate hospital datasets require fixed FedAvg or FedProx settings without repartitioning or tuning")
        from .dataset_service import validate_dataset
        frames = []
        source_profiles = []
        local_splits = []
        offset = 0
        for cid, frame in enumerate(hospital_datasets):
            validation = validate_dataset(frame)
            if not validation.is_valid:
                raise ValueError(f"Hospital {cid + 1}: {validation.errors}")
            frame = frame[PIMA_FEATURE_COLUMNS + [PIMA_TARGET_COLUMN]].reset_index(drop=True)
            if frame[PIMA_TARGET_COLUMN].value_counts().min() < 20:
                raise ValueError(f"Hospital {cid + 1} needs at least 20 records per Outcome class")
            local_split = make_evaluation_split(frame[PIMA_TARGET_COLUMN].to_numpy(), test_size, random_seed)
            local_splits.append(EvaluationSplit(local_split.train + offset, local_split.validation + offset, local_split.test + offset))
            source_profiles.append({
                "hospital_name": f"Hospital {'ABCD'[cid]}",
                "source_name": hospital_names[cid] if hospital_names else f"hospital_{'abcd'[cid]}.csv",
                "source_fingerprint": compute_dataset_fingerprint(preprocess_pima(frame)),
                "source_records": len(frame),
                "num_validation_samples": len(local_split.validation),
                "num_test_samples": len(local_split.test),
                "evaluation_manifest": local_split.manifest(),
            })
            frames.append(frame)
            offset += len(frame)
        df = pd.concat(frames, ignore_index=True)
        # Check features as well as labels: a changed label must not hide an overlapping record.
        if preprocess_pima(df).duplicated(subset=PIMA_FEATURE_COLUMNS).any():
            raise ValueError("Hospital datasets contain overlapping measurements; remove duplicate records across sources")
        split = EvaluationSplit(*(np.concatenate([getattr(s, key) for s in local_splits]) for key in ("train", "validation", "test")))
        hospital_partitions = []
        train_offset = 0
        for s in local_splits:
            hospital_partitions.append(np.arange(train_offset, train_offset + len(s.train)))
            train_offset += len(s.train)

    df = preprocess_pima(df)
    dataset_fingerprint = compute_dataset_fingerprint(df)
    X = df[PIMA_FEATURE_COLUMNS].values.astype(np.float64)
    y = df[PIMA_TARGET_COLUMN].values.astype(np.int32)

    # Hold test out before any preprocessing, partitioning or round evaluation.
    if hospital_datasets is None:
        split = make_evaluation_split(y, test_size, random_seed)
    optimization = None
    decision_threshold = 0.5
    feature_map = None
    parameter_names = list(PIMA_FEATURE_COLUMNS)
    l2_penalty = L2_PENALTY
    if optimize:
        development = np.sort(np.concatenate([split.train, split.validation]))
        optimization = select_configuration(X[development], y[development], random_seed, num_clients)
        selected = optimization["selected"]
        balance_classes = selected["balanced"]
        decision_threshold = selected["decision_threshold"]
        num_rounds, local_epochs = OPTIMIZED_ROUNDS, OPTIMIZED_EPOCHS
        learning_rate, batch_size = OPTIMIZED_LR, OPTIMIZED_BATCH
        # Refit the selected configuration on all development rows; the test
        # indices remain untouched. There is no separate holdout validation here.
        split = EvaluationSplit(development, np.array([], dtype=int), split.test)
        if selected["features"] == "rbf":
            feature_map = SharedFeatureMap(gamma=selected["gamma"], n_components=selected["components"], random_state=random_seed)
            l2_penalty = 0.001
    X_train, y_train = X[split.train], y[split.train]
    X_validation, y_validation = X[split.validation], y[split.validation]
    X_test, y_test = X[split.test], y[split.test]
    if len(y_train) < num_clients * MIN_CLIENT_SAMPLES:
        raise ValueError(f"Need at least {MIN_CLIENT_SAMPLES} training samples per client; use fewer clients")

    if hospital_datasets is not None:
        # Published demo constants, not learned from any hospital's records.
        # Common coordinates are necessary for averaging model parameters.
        centers = np.array([0., 100., 70., 20., 100., 25., .5, 40.])
        scales = np.array([5., 50., 30., 20., 100., 15., .5, 20.])
        imputer = SimpleImputer(strategy="median").fit(centers.reshape(1, -1))
        scaler = StandardScaler().fit(np.stack([centers - scales, centers + scales]))
    else:
        imputer = SimpleImputer(strategy="median").fit(X_train)
        scaler = StandardScaler().fit(imputer.transform(X_train))
    X_train = scaler.transform(imputer.transform(X_train))
    X_test = scaler.transform(imputer.transform(X_test))
    if len(y_validation):
        X_validation = scaler.transform(imputer.transform(X_validation))
    if feature_map is not None:
        feature_map.fit(X_train)
        X_train, X_test = feature_map.transform(X_train), feature_map.transform(X_test)
        if len(y_validation):
            X_validation = feature_map.transform(X_validation)
        parameter_names += [f"RBF feature {i + 1}" for i in range(feature_map.n_components)]

    if hospital_partitions is not None:
        partitions = hospital_partitions
    elif partition_type == "non_iid":
        partitions = partition_non_iid(y_train, num_clients, rng, dirichlet_alpha)
    else:
        partitions = partition_iid(y_train, num_clients, rng)
    clients = [(X_train[idx], y_train[idx]) for idx in partitions]

    if balance_classes:
        # Same formula as sklearn's class_weight="balanced" on the training split
        if hospital_datasets is not None:
            client_sample_weights = [len(cy) / (2 * np.bincount(cy, minlength=2))[cy] for _, cy in clients]
        else:
            class_weights = len(y_train) / (2 * np.bincount(y_train, minlength=2))
            client_sample_weights = [class_weights[cy] for _, cy in clients]
    else:
        client_sample_weights = [None for _ in clients]

    client_profiles = [
        {
            "client_id": cid,
            **(source_profiles[cid] if source_profiles else {}),
            "num_samples": int(len(cy)),
            "class_distribution": {
                "0": int((cy == 0).sum()),
                "1": int((cy == 1).sum()),
            },
        }
        for cid, (_, cy) in enumerate(clients)
    ]

    num_features = X_train.shape[1]
    sigma = gaussian_sigma(dp_epsilon, dp_delta, dp_clip_norm) if dp_enabled else 0.0
    parameter_total = neural_model.parameter_count(num_features, hidden_units) if is_mlp else num_features + 1
    bytes_per_model = parameter_total * 8

    rounds: list[dict[str, Any]] = []
    threshold_tuning = None

    if federated:
        # One flat vector per model: logistic weights then bias, or every network weight.
        if is_mlp:
            global_theta = neural_model.init_parameters(num_features, hidden_units, random_seed)
            vector_names = neural_model.parameter_names(parameter_names, hidden_units)
        else:
            global_theta = np.zeros(num_features + 1)
            vector_names = [*parameter_names, "bias"]

        def predict_global(theta: np.ndarray, features: np.ndarray) -> np.ndarray:
            if is_mlp:
                return neural_model.predict_proba(theta, features, hidden_units)
            return _predict_proba(theta[:-1], float(theta[-1]), features)

        def train_client(theta: np.ndarray, cx: np.ndarray, cy: np.ndarray, weights) -> np.ndarray:
            if is_mlp:
                return neural_model.local_sgd(theta, cx, cy, local_epochs, learning_rate, batch_size, rng,
                                              hidden_units, weights, l2_penalty, proximal_mu)
            w, b = local_sgd(theta[:-1], float(theta[-1]), cx, cy, local_epochs,
                             learning_rate, batch_size, rng, weights,
                             l2_penalty=l2_penalty, proximal_mu=proximal_mu)
            return np.concatenate([w, [b]])

        for round_num in range(1, num_rounds + 1):
            round_start = time.time()
            updates: list[ClientUpdate] = []
            client_round_metrics = []

            for cid, (cx, cy) in enumerate(clients):
                local_theta = train_client(global_theta, cx, cy, client_sample_weights[cid])
                delta = local_theta - global_theta
                update_norm = float(np.linalg.norm(delta))
                if dp_enabled:
                    dw, db, update_norm = privatize_update(delta[:-1], float(delta[-1]), dp_clip_norm, sigma, rng)
                    delta = np.concatenate([dw, [db]])

                # This is the complete server input: deltas + count, no X or y.
                updates.append(ClientUpdate(cid, len(cy), delta))

                local_proba = predict_global(local_theta, cx)
                client_round_metrics.append({
                    **client_profiles[cid],
                    "train_accuracy": round(float(((local_proba >= 0.5).astype(int) == cy).mean()), 6),
                    "train_loss": round(_probability_loss(local_proba, cy), 6),
                    "update_norm": round(update_norm, 6),
                })

            global_theta, trace = aggregate_updates(
                global_theta, updates, vector_names, round_number=round_num, noisy=dp_enabled,
                initialization="seeded_public_weights" if is_mlp else None,
            )

            eval_metrics = evaluate_probabilities(
                predict_global(global_theta, X_train if optimize else X_validation),
                y_train if optimize else y_validation, decision_threshold)
            eval_metrics["evaluation_split"] = "train" if optimize else "validation"
            eval_metrics["federation_trace"] = trace
            train_eval = evaluate_probabilities(predict_global(global_theta, X_train), y_train)
            if dp_enabled:
                eval_metrics["privacy"] = {
                    "epsilon_per_round": dp_epsilon,
                    "cumulative_epsilon": round(dp_epsilon * round_num, 6),
                    "cumulative_delta": dp_delta * round_num,
                }

            rounds.append({
                "round_number": round_num,
                "train_metrics": {
                    "accuracy": train_eval["accuracy"],
                    "loss": train_eval["loss"],
                    "mean_client_accuracy": round(float(np.mean(
                        [c["train_accuracy"] for c in client_round_metrics])), 6),
                },
                "eval_metrics": eval_metrics,
                "client_metrics": client_round_metrics,
                "participating_clients": len(clients),
                "duration_seconds": round(time.time() - round_start, 4),
                # Each client downloads and uploads one parameter vector
                "communication_bytes": 2 * len(clients) * bytes_per_model,
            })

        if tune_threshold:
            # The cutoff is chosen on validation records only, before test is scored.
            threshold_tuning = {**select_decision_threshold(y_validation, predict_global(global_theta, X_validation), "f1"),
                                "selection_split": "validation"}
            decision_threshold = threshold_tuning["decision_threshold"]

        # Test is evaluated once, after the fixed training schedule has finished.
        final_metrics = evaluate_probabilities(predict_global(global_theta, X_test), y_test, decision_threshold)
        final_theta = global_theta
        # The exact parameter vector exchanged each round, in standardised feature space
        if is_mlp:
            final_metrics["global_model"] = {
                "architecture": f"{num_features} inputs, {hidden_units} tanh units, 1 output",
                "parameter_count": parameter_total,
                "bytes_per_transfer": bytes_per_model,
            }
        else:
            final_metrics["global_model"] = {
                "weights": {col: round(float(v), 6) for col, v in zip(parameter_names, final_theta[:-1])},
                "bias": round(float(final_theta[-1]), 6),
                "bytes_per_transfer": bytes_per_model,
            }

    else:
        client_weights = [(np.zeros(num_features), 0.0) for _ in clients]
        for round_num in range(1, num_rounds + 1):
            round_start = time.time()
            client_round_metrics = []
            for cid, (cx, cy) in enumerate(clients):
                w, b = local_sgd(*client_weights[cid], cx, cy, local_epochs,
                                 learning_rate, batch_size, rng,
                                 client_sample_weights[cid], l2_penalty=l2_penalty)
                client_weights[cid] = (w, b)
                validation_m = evaluate(w, b, X_validation, y_validation)
                client_round_metrics.append({
                    **client_profiles[cid],
                    "validation_accuracy": validation_m["accuracy"],
                    "validation_f1_score": validation_m["f1_score"],
                    "validation_roc_auc": validation_m["roc_auc"],
                })

            eval_metrics = _mean_client_metrics(client_weights, X_validation, y_validation)
            eval_metrics["evaluation_split"] = "validation"
            rounds.append({
                "round_number": round_num,
                "train_metrics": {},
                "eval_metrics": eval_metrics,
                "client_metrics": client_round_metrics,
                "participating_clients": len(clients),
                "duration_seconds": round(time.time() - round_start, 4),
                "communication_bytes": 0,
            })

        final_metrics = _mean_client_metrics(client_weights, X_test, y_test)
        final_theta = None

    duration = round(time.time() - started, 3)
    final_metrics["num_train_samples"] = int(len(y_train))
    final_metrics["num_validation_samples"] = int(len(y_validation))
    final_metrics["num_test_samples"] = int(len(y_test))
    final_metrics["evaluation_protocol"] = OPTIMIZATION_PROTOCOL if optimize else EVALUATION_PROTOCOL
    final_metrics["evaluation_manifest"] = split.manifest()
    if source_profiles:
        final_metrics["hospital_data_mode"] = "separate_csv_simulation"
        final_metrics["evaluation_protocol"] = "per_hospital_stratified_v1"
        final_metrics["evaluation_manifest"].update(
            protocol="per_hospital_stratified_v1", preprocessing_fit_split="none_fixed_constants",
            hospitals=source_profiles,
        )
    final_metrics["validation_metrics"] = {
        key: value for key, value in rounds[-1]["eval_metrics"].items()
        if key not in ("federation_trace", "privacy")
    }
    if threshold_tuning:
        final_metrics["decision_threshold"] = decision_threshold
        final_metrics["threshold_tuning"] = threshold_tuning
        final_metrics["validation_metrics"] = {
            **evaluate_probabilities(predict_global(final_theta, X_validation), y_validation, decision_threshold),
            "evaluation_split": "validation", "selection_estimate_only": True,
        }
    if optimize:
        manifest = final_metrics["evaluation_manifest"]
        manifest.update(protocol=OPTIMIZATION_PROTOCOL, round_metrics_split="train",
            validation_fraction_of_development=0, selection="3-fold CV within development; refit on development")
        selected_score = next(row for row in optimization["candidates"]
            if all(row[key] == value for key, value in optimization["selected"].items()))
        final_metrics["optimization"] = optimization
        final_metrics["decision_threshold"] = decision_threshold
        final_metrics["validation_metrics"] = {"accuracy": selected_score["selection_accuracy"],
            "evaluation_split": "development_cv3_selection", "selection_estimate_only": True}
    final_metrics["training_duration_seconds"] = duration
    final_metrics["total_communication_bytes"] = int(sum(r["communication_bytes"] for r in rounds))
    if dp_enabled:
        final_metrics["privacy"] = {
            "epsilon_per_round": dp_epsilon,
            "delta_per_round": dp_delta,
            "clip_norm": dp_clip_norm,
            "noise_sigma": round(sigma, 6),
            "cumulative_epsilon": round(dp_epsilon * num_rounds, 6),
            "cumulative_delta": dp_delta * num_rounds,
            "accounting": "basic composition (upper bound)",
            "guarantee": "educational_noise_simulation_only",
            "limitations": "Seeded noise, pooled preprocessing and unprotected diagnostics; not a certified DP guarantee.",
        }

    training_config = {
        "training_method": training_method,
        "partition_type": partition_type,
        "dirichlet_alpha": dirichlet_alpha if partition_type == "non_iid" else None,
        "proximal_mu": proximal_mu,
        "model_family": model_family,
        "hidden_units": hidden_units if is_mlp else None,
        "tune_threshold": tune_threshold,
        "num_clients": num_clients,
        "num_rounds": num_rounds,
        "local_epochs": local_epochs,
        "learning_rate": learning_rate,
        "batch_size": batch_size,
        "random_seed": random_seed,
        "test_size": test_size,
        "dp_enabled": dp_enabled,
        "dp_epsilon": dp_epsilon if dp_enabled else None,
        "dp_delta": dp_delta if dp_enabled else None,
        "dp_clip_norm": dp_clip_norm if dp_enabled else None,
        "balance_classes": balance_classes,
        "evaluation_protocol": "per_hospital_stratified_v1" if source_profiles else OPTIMIZATION_PROTOCOL if optimize else EVALUATION_PROTOCOL,
        "optimize": optimize,
        "decision_threshold": decision_threshold,
        "feature_map": "shared_random_fourier" if feature_map is not None else "linear",
        "l2_penalty": l2_penalty,
        "validation_fraction_of_development": 0 if optimize else VALIDATION_FRACTION,
        "preprocessing_scope": "fixed_public_demo_constants_v1" if source_profiles else "pooled_training_split_simulation",
        "hospital_data_mode": "separate_csv_simulation" if source_profiles else "single_csv_partition_simulation",
        "hospital_sources": source_profiles,
        "class_weight_scope": "per_hospital_train" if source_profiles else "pooled_train",
    }

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    created_at = datetime.now(timezone.utc).isoformat()
    model_id: Optional[str] = None
    model_version: Optional[str] = None

    model_type = (neural_model.MODEL_TYPE if is_mlp
                  else "rbf_logistic_regression" if feature_map is not None else "logistic_regression")
    if final_theta is not None:
        prefix = "fedavg_dp" if dp_enabled else f"{training_method}_nn" if is_mlp else training_method
        model_id = f"{prefix}_{timestamp}_{uuid.uuid4().hex[:6]}"
        model_version = f"v1.0_{timestamp}"
        network = (neural_model.FederatedMLPClassifier(hidden_units).set_parameters(final_theta, num_features)
                   if is_mlp else None)
        _save_model(final_theta[:-1], float(final_theta[-1]), imputer, scaler, {
            "model_id": model_id,
            "model_version": model_version,
            "model_type": model_type,
            "training_method": "fedavg_dp" if dp_enabled else training_method,
            "feature_columns": PIMA_FEATURE_COLUMNS,
            "target_column": PIMA_TARGET_COLUMN,
            "preprocessing": {
                "zero_to_nan_columns": PIMA_ZERO_INVALID_COLUMNS,
                "imputer_strategy": "fixed_demo_values" if source_profiles else "median",
                "scaler": "fixed_demo_centers_scales" if source_profiles else "standard",
                **({"fixed_centers": centers.tolist(), "fixed_scales": scales.tolist()} if source_profiles else {}),
            },
            "training_config": training_config,
            "dataset_fingerprint": dataset_fingerprint,
            "metrics": final_metrics,
            "decision_threshold": decision_threshold,
            "created_at": created_at,
            "experiment_id": experiment_id,
            "experiment_name": experiment_name,
            "status": "ready",
        }, feature_map=feature_map, classifier=network)

    return {
        "model_id": model_id,
        "model_version": model_version,
        "model_type": model_type,
        "training_method": training_method,
        "feature_columns": PIMA_FEATURE_COLUMNS,
        "dataset_fingerprint": dataset_fingerprint,
        "metrics": final_metrics,
        "rounds": rounds,
        "clients": client_profiles,
        "training_config": training_config,
        "created_at": created_at,
        "status": "ready",
    }


def _mean_client_metrics(
    client_weights: list[tuple[np.ndarray, float]],
    X_test: np.ndarray,
    y_test: np.ndarray,
) -> dict[str, Any]:
    """Average test metrics across independently trained local models."""
    per_client = [evaluate(w, b, X_test, y_test) for w, b in client_weights]
    keys = ["accuracy", "precision", "recall", "f1_score", "roc_auc", "loss"]
    result: dict[str, Any] = {}
    for key in keys:
        values = [m[key] for m in per_client if m.get(key) is not None]
        result[key] = round(float(np.mean(values)), 6) if values else None
        result[f"{key}_std"] = round(float(np.std(values)), 6) if values else None
    result["confusion_matrix"] = np.sum(
        [np.array(m["confusion_matrix"]) for m in per_client], axis=0
    ).tolist()
    return result
