"""Compare FedAvg, FedProx and a federated network with centralized and local-only training.

PIMA: three seeds, four client data distributions (IID and Dirichlet label skew).
Kaggle clinical profile: the frozen four-hospital partition of the earlier benchmark.

Every setting is chosen on validation records only. Test records are scored once,
for the selected configuration of each method. Outputs are aggregate metrics;
no patient rows are written. Active application models are not changed unless
--save-models is given, which only adds inactive candidate artifacts.

Run: backend/ml-service/.venv/Scripts/python scripts/run_algorithm_benchmark.py
"""

import os

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_name, "1")  # Many small runs in parallel; one thread each.

import argparse
import csv
import itertools
import json
import sys
import time
import uuid
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "ml-service"))
sys.path.insert(0, str(ROOT / "scripts"))

import joblib
import numpy as np
import pandas as pd

PROTOCOL = "algorithm_benchmark_v1"
METRICS = ("accuracy", "precision", "recall", "f1_score", "roc_auc")
DISTRIBUTIONS = (("iid", None), ("dirichlet_1.0", 1.0), ("dirichlet_0.5", 0.5), ("dirichlet_0.1", 0.1))
CLIENTS, LOCAL_EPOCHS, BATCH = 5, 5, 32
METHOD_LABELS = {
    "centralized_lr": "Centralized logistic regression", "centralized_nn": "Centralized network",
    "local_only": "Local only (mean of isolated hospitals)", "fedavg_lr": "FedAvg logistic regression",
    "fedprox_lr": "FedProx logistic regression", "fedavg_nn": "Federated network (FedAvg)",
    "fedprox_nn": "Federated network (FedProx)",
}


def grid(**options):
    return [dict(zip(options, values)) for values in itertools.product(*options.values())]


# Frozen before any test record was scored by this script.
PIMA_GRID = {
    "fedavg_lr": grid(num_rounds=[10, 30], learning_rate=[0.05, 0.1], balance_classes=[False, True]),
    "fedprox_lr": grid(num_rounds=[10, 30], learning_rate=[0.05, 0.1], balance_classes=[False, True],
                       proximal_mu=[0.01, 0.1, 1.0]),
    "fedavg_nn": grid(num_rounds=[30], learning_rate=[0.05, 0.1], balance_classes=[False, True], hidden_units=[8, 16]),
    "fedprox_nn": grid(num_rounds=[30], learning_rate=[0.05, 0.1], balance_classes=[False, True], hidden_units=[8, 16],
                       proximal_mu=[0.01, 0.1]),
    "local_only": grid(num_rounds=[30], learning_rate=[0.1], balance_classes=[False, True]),
    "centralized_lr": grid(balance_classes=[False, True]),
    "centralized_nn": grid(epochs=[150], learning_rate=[0.05, 0.1], balance_classes=[False, True], hidden_units=[8, 16]),
}


def selection_key(validation):
    """Validation F1 decides; ROC-AUC then recall break ties. Test is never consulted."""
    return (validation["f1_score"] or 0, validation.get("roc_auc") or 0, validation["recall"] or 0)


def summarise(values):
    values = [v for v in values if v is not None]
    return (float(np.mean(values)), float(np.std(values, ddof=1)) if len(values) > 1 else 0.0) if values else (None, None)


# ---------------------------------------------------------------- PIMA

def pima_task(seed, distribution, alpha, dataset_path):
    from app.config import PIMA_FEATURE_COLUMNS, PIMA_TARGET_COLUMN
    from app.services import federated_service, neural_model, training_service
    from app.services.evaluation_service import make_evaluation_split
    from app.services.optimization_service import select_decision_threshold
    from app.services.training_service import compute_metrics, preprocess_pima
    from sklearn.impute import SimpleImputer
    from sklearn.preprocessing import StandardScaler

    frame = pd.read_csv(dataset_path)
    processed = preprocess_pima(frame)
    X = processed[PIMA_FEATURE_COLUMNS].to_numpy(dtype=np.float64)
    y = processed[PIMA_TARGET_COLUMN].to_numpy(dtype=np.int32)
    split = make_evaluation_split(y, 0.2, seed)
    partition = {"partition_type": "iid"} if alpha is None else {"partition_type": "non_iid", "dirichlet_alpha": alpha}
    rows = []

    def tuned(validation_probability, test_probability):
        tuning = select_decision_threshold(y[split.validation], validation_probability, "f1")
        cutoff = tuning["decision_threshold"]
        validation = compute_metrics(y[split.validation], (validation_probability >= cutoff).astype(int), validation_probability)
        return cutoff, validation, lambda: compute_metrics(y[split.test], (test_probability >= cutoff).astype(int), test_probability)

    def run(method, config):
        """Return (validation metrics, deferred test metrics, details)."""
        if method == "centralized_lr":
            result = training_service.train_centralized(frame, random_seed=seed, **config)
            pipeline = joblib.load(training_service.MODELS_DIR / result["model_id"] / "pipeline.joblib")
            cutoff, validation, test = tuned(pipeline.predict_proba(X[split.validation])[:, 1],
                                             pipeline.predict_proba(X[split.test])[:, 1])
            return validation, test, {"decision_threshold": cutoff}
        if method == "centralized_nn":
            imputer = SimpleImputer(strategy="median").fit(X[split.train])
            scaler = StandardScaler().fit(imputer.transform(X[split.train]))
            scale = lambda rows_: scaler.transform(imputer.transform(X[rows_]))
            labels = y[split.train]
            weights = (len(labels) / (2 * np.bincount(labels, minlength=2)))[labels] if config["balance_classes"] else None
            theta = neural_model.local_sgd(
                neural_model.init_parameters(X.shape[1], config["hidden_units"], seed), scale(split.train), labels,
                config["epochs"], config["learning_rate"], BATCH, np.random.default_rng(seed),
                config["hidden_units"], weights)
            cutoff, validation, test = tuned(
                neural_model.predict_proba(theta, scale(split.validation), config["hidden_units"]),
                neural_model.predict_proba(theta, scale(split.test), config["hidden_units"]))
            return validation, test, {"decision_threshold": cutoff}
        family = {"model_family": "mlp"} if method.endswith("_nn") else {}
        training_method = "local_only" if method == "local_only" else method.split("_")[0]
        result = federated_service.train_federated(
            frame, training_method=training_method, random_seed=seed, num_clients=CLIENTS,
            local_epochs=LOCAL_EPOCHS, batch_size=BATCH, tune_threshold=method != "local_only",
            **partition, **family, **config)
        metrics = result["metrics"]
        if metrics["evaluation_manifest"]["splits"] != split.manifest()["splits"]:
            raise RuntimeError("Evaluation split mismatch between methods")
        details = {"decision_threshold": metrics.get("decision_threshold", 0.5),
                   "communication_bytes": metrics["total_communication_bytes"],
                   "clients": [c["class_distribution"] for c in result["clients"]]}
        return metrics["validation_metrics"], (lambda: metrics), details

    for method, candidates in PIMA_GRID.items():
        if method.startswith("centralized") and distribution != "iid":
            continue  # Pooled training does not depend on how clients are partitioned.
        outcomes = [(config, *run(method, config)) for config in candidates]
        config, validation, test, details = max(outcomes, key=lambda item: selection_key(item[1]))
        final = test()  # The only test scoring that is read for this method.
        rows.append({
            "dataset": "pima", "seed": seed, "distribution": distribution, "method": method,
            **{key: final[key] for key in METRICS},
            **({f"{key}_client_std": final[f"{key}_std"] for key in ("accuracy", "recall", "f1_score")} if method == "local_only" else {}),
            "confusion_matrix": final["confusion_matrix"],
            "confusion_matrix_scope": "sum over 5 isolated client models" if method == "local_only" else "single held-out test set",
            "majority_class_accuracy": float(max(np.bincount(y[split.test])) / len(split.test)),
            "validation_f1": validation["f1_score"], "validation_recall": validation["recall"],
            "validation_accuracy": validation["accuracy"],
            "train_samples": len(split.train), "validation_samples": len(split.validation), "test_samples": len(split.test),
            "train_split_sha256": split.manifest()["splits"]["train"]["indices_sha256"],
            "selected": config, "candidates_compared": len(candidates), **details,
            "validation_candidates": [{"config": c, **{k: v.get(k) for k in ("accuracy", "recall", "f1_score", "roc_auc")}}
                                      for c, v, _, _ in outcomes],
        })
    return rows


def run_pima(dataset_path, seeds, workers):
    tasks = [(seed, name, alpha, str(dataset_path)) for seed in seeds for name, alpha in DISTRIBUTIONS]
    # Disposable artifacts in the system temp folder, removed when the benchmark ends.
    # The model registry is untouched.
    with TemporaryDirectory(prefix="algorithm-benchmark-") as storage:
        with ProcessPoolExecutor(max_workers=workers, initializer=_isolate_models, initargs=(storage,)) as pool:
            return [row for task_rows in pool.map(pima_task, *zip(*tasks)) for row in task_rows]


def _isolate_models(storage):
    from app.services import federated_service, training_service
    folder = Path(storage) / f"worker-{os.getpid()}"
    folder.mkdir()
    federated_service.MODELS_DIR = training_service.MODELS_DIR = folder


def pima_summary(rows):
    summary = []
    for distribution, _ in DISTRIBUTIONS:
        for method in METHOD_LABELS:
            group = [r for r in rows if r["method"] == method and r["distribution"] == ("iid" if method.startswith("centralized") else distribution)]
            if not group:
                continue
            entry = {"distribution": distribution, "method": method, "label": METHOD_LABELS[method], "seeds": len(group)}
            for key in METRICS:
                entry[f"{key}_mean"], entry[f"{key}_std"] = summarise([r[key] for r in group])
            summary.append(entry)
    return summary


# ---------------------------------------------------------------- Kaggle clinical profile

KAGGLE_GRID = {
    "centralized_lr": grid(learning_rate=[0.02, 0.05], balanced=[False, True]),
    "fedavg_lr": grid(learning_rate=[0.02, 0.05], balanced=[False, True]),
    "fedprox_lr": grid(learning_rate=[0.02, 0.05], balanced=[False, True], proximal_mu=[0.01, 0.1]),
    "centralized_nn": grid(learning_rate=[0.05, 0.1, 0.2], balanced=[False, True], hidden_units=[8, 16]),
    "fedavg_nn": grid(learning_rate=[0.05, 0.1, 0.2], balanced=[False, True], hidden_units=[8, 16]),
    "fedprox_nn": grid(learning_rate=[0.05, 0.1, 0.2], balanced=[False, True], hidden_units=[8, 16], proximal_mu=[0.01, 0.1]),
}
# A first run stopped at 40 rounds. Every network configuration was still improving on
# validation at round 40, so the budget was extended for all methods before the reported run.
KAGGLE_ROUNDS = (10, 20, 40, 80, 160)
KAGGLE_EPOCHS, KAGGLE_BATCH, KAGGLE_CLIP = 5, 256, 5.0


def kaggle_task(method, config):
    """Train one configuration to the last checkpoint; score validation at each checkpoint and cutoff."""
    from app.services import neural_model
    from app.services.aggregation_service import ClientUpdate, aggregate_updates
    from app.services.clinical_profile import PARAMETERS, local_delta
    from app.services.optimization_service import PREDICTION_THRESHOLDS

    clients = _kaggle_clients()
    network = method.endswith("_nn")
    hidden = config.get("hidden_units")
    width = clients[0][0].shape[1]
    if method.startswith("centralized"):
        # Pooled training rows as one site: the same optimizer and epoch budget, no federation.
        offsets = np.cumsum([0] + [len(x) for x, _, _ in clients])
        parts = [(np.concatenate([x for x, _, _ in clients]), np.concatenate([y for _, y, _ in clients]),
                  np.concatenate([split.train + offset for (_, _, split), offset in zip(clients, offsets)]))]
    else:
        parts = [(x, y, split.train) for x, y, split in clients]
    theta = neural_model.init_parameters(width, hidden, 42) if network else np.zeros(len(PARAMETERS))
    names = neural_model.parameter_names(PARAMETERS[:-1], hidden) if network else PARAMETERS
    mu = config.get("proximal_mu", 0.0)

    def predict(vector, features):
        if network:
            return neural_model.predict_proba(vector, features, hidden)
        return 1 / (1 + np.exp(-np.clip(features @ vector[:-1] + vector[-1], -35, 35)))

    def network_delta(x, y, train, round_number, client_id):
        labels = y[train]
        weights = (len(train) / (2 * np.bincount(labels, minlength=2)))[labels] if config["balanced"] else None
        rng = np.random.default_rng(42 + client_id * 1000 + round_number)
        delta = neural_model.local_sgd(theta, x[train], labels, KAGGLE_EPOCHS, config["learning_rate"], KAGGLE_BATCH,
                                       rng, hidden, weights, 1e-4, mu) - theta
        norm = np.linalg.norm(delta)
        return delta * (KAGGLE_CLIP / norm) if norm > KAGGLE_CLIP else delta

    validation_x = np.concatenate([x[split.validation] for x, _, split in clients])
    validation_y = np.concatenate([y[split.validation] for _, y, split in clients])
    candidates, best = [], None
    for round_number in range(1, max(KAGGLE_ROUNDS) + 1):
        updates = []
        for client_id, (x, y, train) in enumerate(parts):
            delta = (network_delta(x, y, train, round_number, client_id) if network else
                     np.array(local_delta(theta, x, y, train, round_number, client_id,
                                          learning_rate=config["learning_rate"], balanced=config["balanced"], proximal_mu=mu)))
            updates.append(ClientUpdate(client_id, len(train), delta))
        theta, _ = aggregate_updates(theta, updates, names, round_number=round_number)
        if round_number not in KAGGLE_ROUNDS:
            continue
        probability = predict(theta, validation_x)
        for cutoff in PREDICTION_THRESHOLDS:
            counts = np.bincount(2 * validation_y + (probability >= cutoff), minlength=4)
            tn, fp, fn, tp = (int(v) for v in counts)
            accuracy, recall = (tn + tp) / len(validation_y), tp / max(tp + fn, 1)
            f1 = 2 * tp / max(2 * tp + fp + fn, 1)
            row = {"num_rounds": round_number, "decision_threshold": cutoff, "accuracy": accuracy,
                   "recall": recall, "precision": tp / max(tp + fp, 1), "f1_score": f1}
            candidates.append(row)
            # Same frozen rule as the first Kaggle benchmark.
            rank = (accuracy >= .90 and recall >= .70, f1, accuracy, -round_number)
            if best is None or rank > best[0]:
                best = (rank, theta.copy(), row)
    return {"method": method, "config": config, "parameters": best[1], "selected": best[2],
            "eligible": bool(best[0][0]), "candidates": candidates}


_kaggle_cache = None


def _kaggle_clients():
    global _kaggle_cache
    if _kaggle_cache is None:
        from benchmark_kaggle_federation import prepare
        from app.services.clinical_profile import FEATURES, TARGET, ClinicalEncoder
        from app.services.evaluation_service import make_evaluation_split
        _kaggle_cache = []
        for frame in prepare()[3]:
            labels = frame[TARGET].to_numpy(dtype=int)
            _kaggle_cache.append((ClinicalEncoder().fit_transform(frame[FEATURES]), labels,
                                  make_evaluation_split(labels, .2, 42)))
    return _kaggle_cache


def run_kaggle(workers, save_models):
    from sklearn.metrics import average_precision_score, balanced_accuracy_score
    from app.services import neural_model
    from app.services.training_service import compute_metrics

    clients = _kaggle_clients()
    tasks = [(method, config) for method, configs in KAGGLE_GRID.items() for config in configs]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        outcomes = list(pool.map(kaggle_task, *zip(*tasks)))
    test_x = np.concatenate([x[split.test] for x, _, split in clients])
    test_y = np.concatenate([y[split.test] for _, y, split in clients])
    results = []
    for method in KAGGLE_GRID:
        runs = [o for o in outcomes if o["method"] == method]
        chosen = max(runs, key=lambda o: (o["eligible"], o["selected"]["f1_score"], o["selected"]["accuracy"],
                                          -o["selected"]["num_rounds"]))
        theta, hidden = chosen["parameters"], chosen["config"].get("hidden_units")
        probability = (neural_model.predict_proba(theta, test_x, hidden) if hidden else
                       1 / (1 + np.exp(-np.clip(test_x @ theta[:-1] + theta[-1], -35, 35))))
        cutoff = chosen["selected"]["decision_threshold"]
        predicted = (probability >= cutoff).astype(int)
        metrics = compute_metrics(test_y, predicted, probability)
        metrics["balanced_accuracy"] = float(balanced_accuracy_score(test_y, predicted))
        metrics["average_precision"] = float(average_precision_score(test_y, probability))
        per_hospital, offset = [], 0
        for index, (_, _, split) in enumerate(clients):
            rows = slice(offset, offset + len(split.test))
            local = compute_metrics(test_y[rows], predicted[rows], probability[rows])
            per_hospital.append({"hospital": "ABCD"[index], **{key: local[key] for key in ("accuracy", "recall", "f1_score")}})
            offset += len(split.test)
        entry = {
            "dataset": "kaggle_clinical", "method": method, "label": METHOD_LABELS[method],
            "selected": {**chosen["config"], **{k: chosen["selected"][k] for k in ("num_rounds", "decision_threshold")}},
            "validation": {k: chosen["selected"][k] for k in ("accuracy", "precision", "recall", "f1_score")},
            "validation_constraint_met": chosen["eligible"], "test": metrics, "per_hospital_test": per_hospital,
            "parameter_count": int(len(theta)),
            "communication_bytes": 0 if method.startswith("centralized") else 2 * 4 * len(theta) * 8 * chosen["selected"]["num_rounds"],
            "configurations_compared": len(runs),
            "validation_candidates": [{"config": o["config"], "best": o["selected"], "constraint_met": o["eligible"]} for o in runs],
        }
        if save_models and method in ("fedprox_lr", "fedavg_nn"):
            entry["saved_model_id"] = save_clinical_model(method, theta, hidden, entry)
        results.append(entry)
    majority = compute_metrics(test_y, np.zeros(len(test_y), dtype=int))
    return {"results": results, "test_samples": int(len(test_y)), "test_positive": int(test_y.sum()),
            "train_samples": int(sum(len(s.train) for _, _, s in clients)),
            "validation_samples": int(sum(len(s.validation) for _, _, s in clients)),
            "majority_negative_baseline": {key: majority[key] for key in ("accuracy", "recall", "f1_score")}}


def save_clinical_model(method, theta, hidden, entry):
    """Write an inactive candidate artifact. An administrator must review it before release."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from app.config import MODELS_DIR
    from app.services import neural_model
    from app.services.clinical_profile import FEATURES, PARAMETERS, ClinicalEncoder

    if hidden:
        classifier = neural_model.FederatedMLPClassifier(hidden).set_parameters(theta, len(PARAMETERS) - 1)
    else:
        classifier = LogisticRegression()
        classifier.coef_, classifier.intercept_ = theta[:-1].reshape(1, -1), np.array([theta[-1]])
        classifier.classes_, classifier.n_features_in_ = np.array([0, 1]), len(PARAMETERS) - 1
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    training_method = method.split("_")[0]
    model_id = f"sim_{training_method}{'_nn' if hidden else ''}_clinical_{stamp}_{uuid.uuid4().hex[:6]}"
    selected = entry["selected"]
    metadata = {
        "model_id": model_id, "model_version": f"sim-clinical-{training_method}{'-nn' if hidden else ''}-v1-{stamp}",
        "model_type": neural_model.MODEL_TYPE if hidden else "fixed_polynomial_logistic_regression",
        "training_method": training_method, "input_profile": "clinical-demographic-v1",
        "feature_columns": FEATURES, "target_column": "diabetes", "dataset_fingerprint": None,
        "preprocessing": {"zero_to_nan_columns": [], "encoder": "fixed_clinical_polynomial_v1"},
        "training_config": {
            "hospital_data_mode": "four_partition_public_data_simulation", "protocol_id": PROTOCOL,
            "num_clients": 4, "num_rounds": selected["num_rounds"], "local_epochs": KAGGLE_EPOCHS,
            "learning_rate": selected["learning_rate"], "batch_size": KAGGLE_BATCH, "random_seed": 42,
            "balance_classes": selected["balanced"], "proximal_mu": selected.get("proximal_mu", 0.0),
            "model_family": "mlp" if hidden else "logistic", "hidden_units": hidden,
            "decision_threshold": selected["decision_threshold"], "clip_norm": KAGGLE_CLIP,
            "selection": "hospital-local validation only; accuracy >= 0.90 and recall >= 0.70, then F1",
            "preprocessing_scope": "fixed_shared_clinical_coordinates_v1",
        },
        "metrics": {**entry["test"], "num_test_samples": int(sum(entry["test"]["confusion_matrix"][0]) + sum(entry["test"]["confusion_matrix"][1])),
                    "evaluation_protocol": PROTOCOL, "validation_metrics": entry["validation"]},
        "decision_threshold": selected["decision_threshold"],
        "created_at": datetime.now(timezone.utc).isoformat(), "status": "ready",
        "research_context": "Current-status classification using contemporaneous HbA1c/glucose. In-process four-partition simulation of one public source. Not future-risk prediction or clinical validation.",
    }
    folder = MODELS_DIR / model_id
    folder.mkdir(parents=True, exist_ok=True)
    joblib.dump(Pipeline([("encoder", ClinicalEncoder().fit(None)), ("classifier", classifier)]), folder / "pipeline.joblib")
    (folder / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf8")
    return model_id


def save_pima_models(dataset_path, rows, distribution, seed):
    """Retrain the validation-selected FedProx and network settings as inactive candidates."""
    from app.services import federated_service
    frame = pd.read_csv(dataset_path)
    alpha = dict(DISTRIBUTIONS)[distribution]
    partition = {"partition_type": "iid"} if alpha is None else {"partition_type": "non_iid", "dirichlet_alpha": alpha}
    saved = {}
    for method in ("fedavg_lr", "fedprox_lr", "fedavg_nn"):
        row = next(r for r in rows if r["method"] == method and r["seed"] == seed and r["distribution"] == distribution)
        result = federated_service.train_federated(
            frame, training_method=method.split("_")[0], random_seed=seed, num_clients=CLIENTS,
            local_epochs=LOCAL_EPOCHS, batch_size=BATCH, tune_threshold=True,
            experiment_name=f"{METHOD_LABELS[method]} ({PROTOCOL}, {distribution}, seed {seed})",
            **partition, **({"model_family": "mlp"} if method.endswith("_nn") else {}), **row["selected"])
        if any(result["metrics"][key] != row[key] for key in METRICS):
            raise RuntimeError(f"Saved {method} model does not reproduce its benchmark row")
        saved[method] = result["model_id"]
    return saved


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", type=Path, default=ROOT / "data" / "diabetes.csv")
    parser.add_argument("--seeds", type=int, nargs="+", default=[7, 21, 42])
    parser.add_argument("--skip-pima", action="store_true")
    parser.add_argument("--skip-kaggle", action="store_true")
    parser.add_argument("--workers", type=int, default=max(1, min(4, (os.cpu_count() or 2) - 2)),
                        help="Each worker needs roughly 250 MB of memory")
    parser.add_argument("--reuse-pima", action="store_true",
                        help="Keep the PIMA section of an interrupted run with identical settings")
    parser.add_argument("--save-models", action="store_true", help="Also write inactive candidate artifacts for the app")
    parser.add_argument("--save-distribution", default="dirichlet_0.5", choices=[name for name, _ in DISTRIBUTIONS])
    parser.add_argument("--save-seed", type=int, default=42)
    parser.add_argument("--output", type=Path, default=ROOT / "docs" / "benchmarks" / "algorithm-benchmark-v1.json")
    args = parser.parse_args()
    started = time.time()
    report = {"protocol": PROTOCOL, "generated_at": datetime.now(timezone.utc).isoformat(),
              "selection": "Validation records only. Test is scored once for the selected configuration of each method.",
              "privacy_note": "Clients are partitions inside one process. No secure aggregation or differential privacy."}
    args.output.parent.mkdir(parents=True, exist_ok=True)

    def write(complete):
        report["complete"] = complete
        report["duration_seconds"] = round(time.time() - started, 1)
        args.output.write_text(json.dumps(report, indent=2, default=lambda value: value.tolist()) + "\n", encoding="utf-8")

    pima_settings = {"seeds": args.seeds, "clients": CLIENTS, "local_epochs": LOCAL_EPOCHS, "batch_size": BATCH,
                     "distributions": dict(DISTRIBUTIONS), "grid": PIMA_GRID,
                     "cutoff": "F1-selected on validation for every method except local-only"}
    previous = json.loads(args.output.read_text(encoding="utf-8")) if args.reuse_pima and args.output.exists() else {}
    if previous.get("pima", {}).get("settings") == json.loads(json.dumps(pima_settings)):
        report["pima"] = previous["pima"]
        report["pima_generated_at"] = previous.get("pima_generated_at", previous["generated_at"])
        print("Reusing the PIMA section of the interrupted run", flush=True)
    elif not args.skip_pima:
        rows = run_pima(args.dataset, args.seeds, args.workers)
        report["pima"] = {"settings": pima_settings, "summary": pima_summary(rows), "runs": rows}
        if args.save_models:
            report["pima"]["saved_models"] = save_pima_models(args.dataset, rows, args.save_distribution, args.save_seed)
        columns = list(dict.fromkeys(key for row in rows for key in row if key not in ("validation_candidates", "clients")))
        with args.output.with_name(args.output.stem + "-pima.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows({k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in row.items()} for row in rows)
        for entry in report["pima"]["summary"]:
            print("pima", entry["distribution"], entry["method"],
                  " ".join(f"{key}={entry[f'{key}_mean']:.4f}" for key in METRICS), flush=True)
        write(args.skip_kaggle)  # Keep the finished PIMA section if the longer clinical phase is interrupted.

    if not args.skip_kaggle:
        report["kaggle_clinical"] = {
            "settings": {"grid": KAGGLE_GRID, "round_checkpoints": KAGGLE_ROUNDS, "local_epochs": KAGGLE_EPOCHS,
                         "batch_size": KAGGLE_BATCH, "seed": 42, "hospitals": 4,
                         "rule": "validation accuracy >= 0.90 and recall >= 0.70, then highest F1"},
            **run_kaggle(args.workers, args.save_models),
        }
        for entry in report["kaggle_clinical"]["results"]:
            print("kaggle", entry["method"], " ".join(f"{key}={entry['test'][key]:.4f}" for key in METRICS), flush=True)

    write(True)
    print(f"Saved {args.output}", flush=True)


if __name__ == "__main__":
    main()
