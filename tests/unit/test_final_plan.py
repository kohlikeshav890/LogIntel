"""Regression tests for validation-only selection and immutable decisions."""

import json
import shutil
import sqlite3
import sys
from fractions import Fraction
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest
from scipy.sparse import csr_matrix
from sklearn.pipeline import Pipeline

from logintel.features import feature_store
from logintel.features.schema import FeatureSchema, Template, Vocabulary, json_identity
from logintel.ingestion.dataset import DatasetError
from logintel.training import experiment, final_evaluate, final_plan, selection
from logintel.training.baselines import AlwaysNormal
from logintel.training.data import verified_training_data
from logintel.training.estimators import AnomalyEstimator
from logintel.training.thresholds import decisions


def test_always_normal_ignores_numeric_threshold_and_exact_decision_round_trip():
    X = csr_matrix([[0, 1], [2, 0]], dtype=np.float32)
    assert AlwaysNormal().fit(X, np.array([0, 1])).predict(X, 0.0).tolist() == [0, 0]
    threshold = 0.9978576646369541
    scores = np.array([np.nextafter(threshold, -np.inf), threshold, np.nextafter(threshold, np.inf)])
    policy = final_plan._frozen_decision(threshold)
    restored = json.loads(json.dumps(policy))["threshold"]
    assert restored.hex() == threshold.hex()
    assert decisions(scores, restored).tolist() == [0, 1, 1]
    assert decisions(scores, np.nextafter(restored, np.inf)).tolist() == [0, 0, 1]


def test_exact_ap_resolves_near_ties_and_ranking_is_deterministic():
    y = np.array([0, 1, 0, 1], dtype=np.uint8)
    scores = {
        "C": np.array([1., 2., 1., 3.]), "B": np.array([1., 2., 1., 4.]),
        "other": np.array([0., 8., 0., 9.]), "worse": np.array([2., 1., 0., 3.]),
        "same_width": np.array([0., 7., 0., 8.]),
    }
    assert final_plan.exact_average_precision(y, scores["worse"]) == Fraction(5, 6)
    assert final_plan.exact_average_precision(y, np.zeros(4)) == Fraction(1, 2)
    records = [{"experiment_id": identifier, "feature_dimension": dimension, "model_id": model,
                "feature_configuration": feature, "validation": {"average_precision": ap}}
               for identifier, dimension, model, feature, ap in (
                   ("B", 91, "logistic_balanced", "B", 1.0),
                   ("C", 90, "logistic_balanced", "C", float(np.nextafter(1.0, 0.0))),
                   ("worse", 85, "random_forest", "A", 1.0),
                   ("other", 90, "random_forest", "C", 1.0),
                   ("same_width", 90, "logistic_balanced", "B", 1.0),
               )]
    for order in (records, records[::-1]):
        ranked = final_plan.rank_candidates(order, y, scores)
        assert [row["experiment_id"] for row in ranked] == ["same_width", "C", "other", "B", "worse"]
        assert [row["exact_average_precision"] for row in ranked] == ["1", "1", "1", "1", "5/6"]


@pytest.mark.parametrize("setting", ["C", "with_mean", "protocol"])
def test_rejects_self_consistent_wrong_configuration(setting):
    schema = FeatureSchema(Vocabulary((Template("a" * 64),)), "chronological", "b" * 64, "A")
    model = "logistic_balanced"
    config = experiment.configuration_document(schema, model, experiment.new_estimator(model, "A"))
    if setting == "C":
        config["estimator_parameters"]["C"] = 0.1
    elif setting == "with_mean":
        config["preprocessing_parameters"]["with_mean"] = True
    else:
        config["evaluation_protocol"] = "stratified_v1"
    binding = {"split_id": schema.split_id}
    report = {"configuration_id": json_identity(config), "configuration": config, "provenance": binding}
    with pytest.raises(DatasetError, match="declared configuration"):
        experiment.verify_candidate_binding(report, schema, binding, model)


@pytest.fixture
def audited_fixture(source, monkeypatch):
    pytest.importorskip("xgboost")
    root, database, report, splits = source
    hdfs = root / "HDFS_v1"
    shutil.move(splits, hdfs / "splits")
    splits = hdfs / "splits"
    features = hdfs / "features"
    output = hdfs / "experiments"
    protocols = ("chronological", "stratified")
    feature_store.run_features(root, database, report, splits, features, protocols)
    old, new = [], []
    for data in verified_training_data(root, database, report, splits, features, protocols, ("A", "B", "C")):
        for model in selection.approved_models(data.schema.configuration):
            result = experiment.run_candidate(data, output, model)
            collection = old if data.schema.configuration == "A" and model in experiment.MODEL_IDS else new
            collection.append(result)
    originals = {path.relative_to(root).as_posix(): selection.file_sha256(path)
                 for directory in (splits, features) for path in directory.rglob("*") if path.is_file()}
    inventories = {}
    for name, payload in (("task_3_1_run.json", {"candidates": old}),
                          ("task_3_2_run.json", {"candidates": new, "unchanged_input_and_baseline_files": originals})):
        path = output / name
        path.write_text(json.dumps(payload, allow_nan=False), encoding="utf-8")
        inventories[name] = selection.file_sha256(path)
    for module in (selection, final_plan):
        monkeypatch.setattr(module, "AUDITED_INVENTORIES", inventories)
    monkeypatch.setattr(selection, "AUDITED_DATABASE", selection.file_sha256(database))
    return root


@pytest.mark.filterwarnings("ignore:max_samples.*:UserWarning")
def test_frozen_plan_uses_only_validation_and_rejects_tampering(audited_fixture, tmp_path, monkeypatch):
    root = audited_fixture
    audited = [*root.rglob("*test.npy"), *root.rglob("*test.npz")]
    names = {file.name for file in audited}
    active = True

    def audit(event, args):
        if active and event.startswith("sqlite3.connect"):
            pytest.fail(f"SQLite access during selection: {args}")

    def reject_sqlite(*args, **kwargs):
        pytest.fail("Selection attempted to connect to SQLite")

    def reject_holdout(path):
        path = getattr(path, "name", path)
        if isinstance(path, (str, Path)) and Path(path).name in names:
            pytest.fail(f"Selection attempted numerical loading of {path}")

    open_array, open_matrix, open_zip = np.load, selection.load_npz, ZipFile.__init__

    def guard_array(path, *args, **kwargs):
        reject_holdout(path)
        return open_array(path, *args, **kwargs)

    def guard_matrix(path, *args, **kwargs):
        reject_holdout(path)
        return open_matrix(path, *args, **kwargs)

    def guard_zip(self, path, *args, **kwargs):
        reject_holdout(path)
        return open_zip(self, path, *args, **kwargs)

    sys.addaudithook(audit)
    try:
        monkeypatch.setattr(sqlite3, "connect", reject_sqlite)
        monkeypatch.setattr(np, "load", guard_array)
        monkeypatch.setattr(selection, "load_npz", guard_matrix)
        monkeypatch.setattr(ZipFile, "__init__", guard_zip)
        plan = final_plan.build_plan(root, {"git_head": "synthetic"}, {"python": "synthetic"})
        assert len(audited) > 0
        assert sum(len(data["candidates_in_rank_order"]) for data in plan["protocols"].values()) == 34
        assert not plan["test_scoring_has_occurred"]
        destination = tmp_path / "evaluation"
        final_plan.publish_plan(destination, plan)
        assert final_plan.inspect_plan(root, destination, plan["plan_id"]) == plan
        with pytest.raises(FileExistsError):
            final_plan.publish_plan(destination, plan)
        with pytest.raises(DatasetError, match="plan identity"):
            final_plan.inspect_plan(root, destination, "0" * 64)

        record = plan["protocols"]["chronological_v1"]["candidates_in_rank_order"][0]
        directory = root / record["directory"]
        model = directory / record["model_file"]
        original = model.read_bytes()
        model.write_bytes(original + b"changed")
        with pytest.raises(DatasetError, match="checksum or size differs"):
            final_plan.inspect_plan(root, destination)
        model.write_bytes(original)
        report = directory / experiment.REPORT_NAME
        report.write_bytes(report.read_bytes() + b"\n")
        with pytest.raises(DatasetError, match="candidate report checksum differs"):
            final_plan.inspect_plan(root, destination)
    finally:
        active = False


def test_failed_plan_publication_leaves_no_destination(tmp_path, monkeypatch):
    destination = tmp_path / "failed-plan"

    def fail(_):
        raise OSError("controlled summary write failure")

    monkeypatch.setattr(final_plan, "_summary", fail)
    with pytest.raises(OSError, match="controlled summary"):
        final_plan.publish_plan(destination, {"schema_version": 1})
    assert not destination.exists()
    assert not list(tmp_path.glob(".evaluation-stage-*"))


def test_final_test_refuses_unauthorized_or_wrong_id_before_any_read(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Artifact access before explicit authorization")

    monkeypatch.setattr(final_evaluate, "inspect_plan", forbidden)
    monkeypatch.setattr(final_evaluate, "connect_store", forbidden)
    monkeypatch.setattr(final_evaluate, "_test_matrix", forbidden)
    for authorized, expected in ((True, "wrong"), (False, final_evaluate.APPROVED_PLAN_ID)):
        with pytest.raises(DatasetError, match="authorization"):
            final_evaluate.run_evaluation(tmp_path, tmp_path, expected, tmp_path / "absent", authorized=authorized)

    monkeypatch.setattr(final_evaluate, "_checkpoint", lambda: "committed")
    with monkeypatch.context() as patch:
        patch.setattr(final_evaluate, "inspect_plan", final_plan.inspect_plan)
        with pytest.raises(FileNotFoundError):
            final_evaluate.run_evaluation(tmp_path, tmp_path, final_evaluate.APPROVED_PLAN_ID,
                                          tmp_path / "absent", authorized=True)
    assert not (tmp_path / "absent").exists()


@pytest.mark.filterwarnings("ignore:max_samples.*:UserWarning")
def test_final_evaluation_reuses_frozen_candidates_without_refit(audited_fixture, tmp_path, monkeypatch):
    root = audited_fixture
    database = root / "HDFS_v1/sessionization/sessions_v1_full.sqlite3"
    database.parent.mkdir()
    shutil.copyfile(root / "sessions.sqlite3", database)
    plan = final_plan.build_plan(root, {"git_head": "synthetic"}, {"python": "synthetic"})
    plan_dir = tmp_path / "frozen"
    final_plan.publish_plan(plan_dir, plan)
    monkeypatch.setattr(final_evaluate, "APPROVED_PLAN_ID", plan["plan_id"])
    monkeypatch.setattr(final_evaluate, "_checkpoint", lambda: "committed")

    def forbidden(*args, **kwargs):
        pytest.fail("Final evaluation must never refit or rerank")

    monkeypatch.setattr(final_plan, "rank_candidates", forbidden)
    monkeypatch.setattr(AnomalyEstimator, "fit", forbidden)
    monkeypatch.setattr(Pipeline, "fit", forbidden)
    destination = tmp_path / "results"
    manifest = final_evaluate.run_evaluation(root, plan_dir, plan["plan_id"], destination, authorized=True)
    _, results = final_evaluate.inspect_evaluation(destination, plan["plan_id"])
    for protocol, group in plan["protocols"].items():
        records = results["protocols"][protocol]
        comparisons = list(final_evaluate.frozen_comparisons(group))
        assert len(records) == len(comparisons)
        for item, (candidate, roles) in zip(records, comparisons, strict=True):
            assert item["decision_policy"] == candidate["decision_policy"]
            assert item["roles"] == roles and item["experiment_id"] == candidate["experiment_id"]
            assert sum(item["test"][name] for name in ("tp", "tn", "fp", "fn")) == item["test"]["rows"]
            assert sum(row["anomalies"] for row in item["subgroups"].values()) == item["test"]["anomalies"]
            if candidate["model_id"] == "dummy_normal":
                assert item["test"]["tp"] == item["test"]["fp"] == 0
        feature = group["feature_sets"]["A"]
        files = root / "HDFS_v1/features" / protocol
        targets = np.load(files / "shared/y_test.npy", allow_pickle=False)
        rows = (files / "shared/rows_test.txt").read_bytes()
        with pytest.raises(DatasetError, match="membership"):
            final_evaluate._test_matrix(files, feature, protocol, group["split_id"], rows[::-1], targets, 0, None)
        with pytest.raises(DatasetError, match="source labels"):
            final_evaluate._test_matrix(files, feature, protocol, group["split_id"], rows, 1 - targets, 0, None)
        wrong_protocol = "stratified_v1" if protocol == "chronological_v1" else "chronological_v1"
        with pytest.raises(ValueError, match="incompatible"):
            final_evaluate._test_matrix(files, feature, wrong_protocol, group["split_id"], rows, targets, 0, None)
    repeated = final_evaluate.run_evaluation(root, plan_dir, plan["plan_id"], tmp_path / "repeat", authorized=True)
    assert repeated["evaluation_id"] == manifest["evaluation_id"]
    with pytest.raises(FileExistsError):
        final_evaluate.run_evaluation(root, plan_dir, plan["plan_id"], destination, authorized=True)


def test_final_artifact_stage_cleans_up_on_failure(tmp_path):
    destination = tmp_path / "failed"
    with pytest.raises(OSError, match="aborted"), final_evaluate.staged_directory(destination) as stage:
        (stage / "partial.json").write_text("{}", encoding="utf-8")
        raise OSError("aborted")
    assert not destination.exists() and not list(tmp_path.glob(".final-stage-*"))
