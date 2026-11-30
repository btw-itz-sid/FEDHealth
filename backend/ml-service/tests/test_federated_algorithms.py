"""FedProx, the federated network, heterogeneity control and validation cutoffs."""

import numpy as np
import pytest

from app.config import PIMA_FEATURE_COLUMNS
from app.services import federated_service, neural_model
from app.services.evaluation_service import make_evaluation_split
from app.services.prediction_service import load_model, predict
from tests.test_api import PATIENT, client, isolated_dirs  # noqa: F401  (fixture)
from tests.test_training_service import make_valid_df


def learnable_df(n=240, seed=3):
    frame = make_valid_df(n, seed)
    frame["Outcome"] = (frame["Glucose"] + 2 * frame["BMI"] > 225).astype(int)
    return frame


def client_data(n=120, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, 8))
    y = (X[:, 0] + 0.5 * X[:, 1] > 0).astype(int)
    return X, y


# ---- FedProx ----

def test_zero_mu_is_bit_identical_to_the_original_fedavg_step():
    X, y = client_data()
    w0, b0 = np.linspace(-0.2, 0.2, 8), 0.1

    def original(rng):
        w, b = w0.copy(), b0
        for _ in range(3):
            order = rng.permutation(len(y))
            for start in range(0, len(y), 16):
                batch = order[start:start + 16]
                err = federated_service._predict_proba(w, b, X[batch]) - y[batch]
                w -= 0.1 * (X[batch].T @ err / len(batch) + federated_service.L2_PENALTY * w)
                b -= 0.1 * float(err.mean())
        return w, b

    expected_w, expected_b = original(np.random.default_rng(5))
    w, b = federated_service.local_sgd(w0, b0, X, y, 3, 0.1, 16, np.random.default_rng(5), proximal_mu=0.0)
    assert np.array_equal(w, expected_w) and b == expected_b
    assert np.array_equal(w0, np.linspace(-0.2, 0.2, 8))  # The global vector is never mutated.


def test_proximal_term_keeps_a_client_closer_to_the_global_model():
    X, y = client_data()
    w0, b0 = np.zeros(8), 0.0
    distances = []
    for mu in (0.0, 0.5, 5.0):
        w, b = federated_service.local_sgd(w0, b0, X, y, 5, 0.1, 16, np.random.default_rng(1), proximal_mu=mu)
        distances.append(np.linalg.norm(np.concatenate([w - w0, [b - b0]])))
    assert distances[0] > distances[1] > distances[2] > 0


def test_fedprox_model_is_saved_labelled_and_served_identically():
    result = federated_service.train_federated(
        learnable_df(), training_method="fedprox", proximal_mu=0.1, partition_type="non_iid",
        dirichlet_alpha=0.3, num_clients=3, num_rounds=4)
    assert result["model_id"].startswith("fedprox_")
    assert result["training_method"] == "fedprox" and result["model_type"] == "logistic_regression"
    config = result["training_config"]
    assert config["proximal_mu"] == 0.1 and config["dirichlet_alpha"] == 0.3
    pipeline, metadata = load_model(result["model_id"])
    assert metadata["training_method"] == "fedprox"
    assert pipeline.named_steps["classifier"].coef_.shape == (1, 8)
    assert result["rounds"][0]["eval_metrics"]["federation_trace"]["global_before"] == [0] * 9


@pytest.mark.parametrize("kwargs", [
    {"training_method": "fedprox"},
    {"training_method": "fedprox", "proximal_mu": 11},
    {"training_method": "fedavg", "proximal_mu": 0.1},
    {"training_method": "local_only", "model_family": "mlp"},
    {"model_family": "mlp", "hidden_units": 1},
    {"model_family": "mlp", "dp_enabled": True},
    {"model_family": "mlp", "optimize": True},
    {"model_family": "tree"},
    {"partition_type": "non_iid", "dirichlet_alpha": 0},
    {"training_method": "local_only", "tune_threshold": True},
    {"dp_enabled": True, "tune_threshold": True},
])
def test_unsupported_combinations_are_rejected(kwargs):
    with pytest.raises(ValueError):
        federated_service.train_federated(make_valid_df(), **kwargs)


# ---- Heterogeneity ----

def test_smaller_alpha_gives_more_label_skew():
    y = np.array([0] * 600 + [1] * 400)

    def skew(alpha):
        spreads = []
        for seed in range(20):
            parts = federated_service.partition_non_iid(y, 5, np.random.default_rng(seed), alpha)
            assert sorted(np.concatenate(parts).tolist()) == list(range(len(y)))  # Disjoint and complete.
            spreads.append(np.std([y[part].mean() for part in parts]))
        return float(np.mean(spreads))

    assert skew(0.1) > skew(1.0) > skew(100.0)


# ---- Federated network ----

def test_backpropagation_matches_a_numerical_gradient():
    rng = np.random.default_rng(0)
    X, y = rng.normal(size=(12, 3)), rng.integers(0, 2, 12)
    hidden, l2 = 4, 0.01
    theta = neural_model.init_parameters(3, hidden, 7)
    split = hidden * 3

    def loss(vector):
        p = np.clip(neural_model.predict_proba(vector, X, hidden), 1e-12, 1 - 1e-12)
        weights = np.concatenate([vector[:split], vector[split + hidden:-1]])
        return -np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)) + l2 / 2 * weights @ weights

    numeric = np.array([(loss(theta + step) - loss(theta - step)) / 2e-6 for step in np.eye(len(theta)) * 1e-6])
    # One full-batch step with a tiny rate exposes the analytic gradient.
    stepped = neural_model.local_sgd(theta, X, y, 1, 1e-6, 12, np.random.default_rng(0), hidden, l2_penalty=l2)
    assert np.allclose((theta - stepped) / 1e-6, numeric, atol=1e-5)


def test_network_start_is_public_seeded_and_not_symmetric():
    first = neural_model.init_parameters(8, 6, 42)
    assert np.array_equal(first, neural_model.init_parameters(8, 6, 42))
    assert not np.array_equal(first, neural_model.init_parameters(8, 6, 43))
    assert len(first) == neural_model.parameter_count(8, 6) == len(neural_model.parameter_names(PIMA_FEATURE_COLUMNS, 6))
    assert len({tuple(row) for row in first[:48].reshape(6, 8).round(8)}) == 6


def test_federated_network_is_reproducible_saved_and_served():
    frame = learnable_df()
    kwargs = dict(model_family="mlp", hidden_units=6, num_clients=3, num_rounds=5, random_seed=11)
    first = federated_service.train_federated(frame, **kwargs)
    second = federated_service.train_federated(frame, **kwargs)
    keys = ("accuracy", "precision", "recall", "f1_score", "roc_auc", "confusion_matrix")
    assert {k: first["metrics"][k] for k in keys} == {k: second["metrics"][k] for k in keys}
    assert first["model_type"] == "federated_mlp" and first["model_id"].startswith("fedavg_nn_")
    assert first["metrics"]["global_model"]["parameter_count"] == 6 * 8 + 6 + 6 + 1

    trace = first["rounds"][0]["eval_metrics"]["federation_trace"]
    assert trace["initialization"] == "seeded_public_weights" and len(trace["global_before"]) == 61
    assert first["rounds"][0]["communication_bytes"] == 2 * 3 * 61 * 8
    # The server contract is unchanged: next = previous + sample-weighted mean of deltas.
    rebuilt = np.array(trace["global_before"]) + sum(
        update["aggregation_weight"] * np.array(update["delta"]) for update in trace["client_updates"])
    assert np.allclose(rebuilt, trace["global_after"])

    pipeline, metadata = load_model(first["model_id"])
    assert metadata["model_type"] == "federated_mlp" and metadata["training_config"]["hidden_units"] == 6
    served = predict(PATIENT, first["model_id"])
    row = np.array([[PATIENT[column] for column in PIMA_FEATURE_COLUMNS]], dtype=float)
    row[0, PIMA_FEATURE_COLUMNS.index("Insulin")] = np.nan  # Zero insulin means unknown.
    assert served["probability"] == round(float(pipeline.predict_proba(row)[0, 1]), 6)
    assert served["model_type"] == "federated_mlp" and served["training_method"] == "fedavg"


def test_saved_network_reproduces_its_recorded_test_metrics():
    frame = learnable_df()
    result = federated_service.train_federated(frame, training_method="fedprox", proximal_mu=0.05,
        model_family="mlp", hidden_units=4, num_clients=3, num_rounds=4, tune_threshold=True)
    pipeline, metadata = load_model(result["model_id"])
    processed = federated_service.preprocess_pima(frame)
    y = processed["Outcome"].to_numpy()
    test = make_evaluation_split(y, 0.2, 42).test
    probability = pipeline.predict_proba(processed[PIMA_FEATURE_COLUMNS].to_numpy(dtype=float)[test])[:, 1]
    predicted = probability >= metadata["decision_threshold"]
    assert result["metrics"]["accuracy"] == round(float((predicted == y[test]).mean()), 6)


# ---- Validation-only cutoff ----

def test_cutoff_selection_receives_validation_records_only(monkeypatch):
    frame = learnable_df()
    y = frame["Outcome"].to_numpy()
    split = make_evaluation_split(y, 0.2, 42)
    seen = {}
    original = federated_service.select_decision_threshold

    def spy(labels, probabilities, objective):
        seen["labels"] = np.array(labels)
        return original(labels, probabilities, objective)

    monkeypatch.setattr(federated_service, "select_decision_threshold", spy)
    result = federated_service.train_federated(frame, num_clients=3, num_rounds=4, tune_threshold=True)
    assert np.array_equal(seen["labels"], y[split.validation])
    metrics = result["metrics"]
    assert metrics["threshold_tuning"]["selection_split"] == "validation"
    assert metrics["threshold_tuning"]["test_used_for_selection"] is False
    assert metrics["decision_threshold"] == result["training_config"]["decision_threshold"]
    assert load_model(result["model_id"])[1]["decision_threshold"] == metrics["decision_threshold"]
    assert metrics["validation_metrics"]["selection_estimate_only"] is True


def test_test_measurements_cannot_change_the_trained_model_or_cutoff():
    frame = learnable_df()
    test = make_evaluation_split(frame["Outcome"].to_numpy(), 0.2, 42).test
    # The split depends on labels only, so altered test measurements keep the same rows held out.
    altered = frame.copy()
    altered.loc[test, "Glucose"] = 199
    altered.loc[test, "BMI"] = 49.0
    kwargs = dict(model_family="mlp", hidden_units=4, num_clients=3, num_rounds=3, tune_threshold=True)
    first = federated_service.train_federated(frame, **kwargs)
    second = federated_service.train_federated(altered, **kwargs)
    assert first["metrics"]["confusion_matrix"] != second["metrics"]["confusion_matrix"]
    assert first["training_config"]["decision_threshold"] == second["training_config"]["decision_threshold"]
    last = lambda run: run["rounds"][-1]["eval_metrics"]["federation_trace"]["global_after"]
    assert last(first) == last(second)


# ---- HTTP ----

def test_new_methods_train_and_predict_over_http(isolated_dirs):
    response = client.post("/api/v1/ml/train/federated", json={
        "dataset_path": "test.csv", "training_method": "fedprox", "proximal_mu": 0.1,
        "model_family": "mlp", "hidden_units": 8, "partition_type": "non_iid", "dirichlet_alpha": 1.0,
        "num_clients": 3, "num_rounds": 3, "tune_threshold": True,
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["model_id"].startswith("fedprox_nn_") and result["model_type"] == "federated_mlp"
    assert result["training_config"]["dirichlet_alpha"] == 1.0
    response = client.post("/api/v1/ml/predict", json={**PATIENT, "model_id": result["model_id"]})
    assert response.status_code == 200, response.text
    assert response.json()["training_method"] == "fedprox"

    rejected = client.post("/api/v1/ml/train/federated", json={"dataset_path": "test.csv", "training_method": "fedprox"})
    assert rejected.status_code == 400
