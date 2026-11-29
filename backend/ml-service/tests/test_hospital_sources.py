"""Separate source membership, leakage rejection, preprocessing and aggregation."""
import joblib
import numpy as np
import pytest

from app.services import federated_service as fs
from tests.test_training_service import make_valid_df


def sources():
    frame = make_valid_df(480)
    # Stratified source creation, preserving distinct records from the fixture.
    return [frame.iloc[np.concatenate([np.flatnonzero(frame.Outcome == c)[i::4] for c in (0, 1)])].copy() for i in range(4)]


def run(frames):
    return fs.train_federated(frames[0], hospital_datasets=frames,
                             hospital_names=[f"demo-{c}.csv" for c in "ABCD"],
                             num_clients=4, num_rounds=3, local_epochs=2, balance_classes=True)


def test_hospital_membership_and_test_boundaries_are_preserved():
    frames = sources()
    result = run(frames)
    assert result["training_config"]["preprocessing_scope"] == "fixed_public_demo_constants_v1"
    total = 0
    for i, client in enumerate(result["clients"]):
        assert client["source_records"] == len(frames[i])
        assert client["source_name"] == f"demo-{'ABCD'[i]}.csv"
        assert client["num_samples"] + client["num_validation_samples"] + client["num_test_samples"] == len(frames[i])
        total += client["num_samples"]
    assert result["metrics"]["num_train_samples"] == total
    previous = np.zeros(9)
    for round in result["rounds"]:
        trace = round["eval_metrics"]["federation_trace"]
        np.testing.assert_array_equal(trace["global_before"], previous)
        for client in trace["client_updates"]:
            assert client["num_samples"] == result["clients"][client["client_id"]]["num_samples"]
        previous = previous + sum(u["num_samples"] / total * np.array(u["delta"]) for u in trace["client_updates"])
        np.testing.assert_allclose(previous, trace["global_after"], atol=1e-14)


def test_preprocessing_does_not_learn_from_hospital_records():
    first = run(sources())
    pipe1 = joblib.load(fs.MODELS_DIR / first["model_id"] / "pipeline.joblib")
    changed = sources()
    for frame in changed:
        frame["Glucose"] += 5
    second = run(changed)
    pipe2 = joblib.load(fs.MODELS_DIR / second["model_id"] / "pipeline.joblib")
    np.testing.assert_array_equal(pipe1.named_steps["imputer"].statistics_, pipe2.named_steps["imputer"].statistics_)
    np.testing.assert_array_equal(pipe1.named_steps["scaler"].mean_, pipe2.named_steps["scaler"].mean_)
    np.testing.assert_array_equal(pipe1.named_steps["scaler"].scale_, pipe2.named_steps["scaler"].scale_)
    assert np.isfinite(pipe2.predict_proba(np.full((1, 8), np.nan))).all()


def test_overlapping_sources_are_rejected_before_training():
    frames = sources()
    frames[1] = frames[0].copy()
    with pytest.raises(ValueError, match="overlapping"):
        run(frames)


def test_separate_sources_cannot_be_repartitioned_or_tuned():
    frames = sources()
    with pytest.raises(ValueError, match="repartitioning"):
        fs.train_federated(frames[0], hospital_datasets=frames, num_clients=4, partition_type="non_iid")
