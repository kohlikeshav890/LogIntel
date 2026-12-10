"""Run the fixed validation suite and compare independently aligned candidate records."""

import hashlib
import json

import numpy as np
import pytest
from sklearn.ensemble import IsolationForest

from logintel.features import feature_store, matrix
from logintel.features.schema import load_schema
from logintel.features.split_cli import read_split
from logintel.ingestion.dataset import DatasetError
from logintel.training import experiment, train_cli
from logintel.training.comparison import (
    JSON_NAME,
    MARKDOWN_NAME,
    ablation_deltas,
    subgroup_metrics,
)
from logintel.training.data import verified_training_data


def test_subgroup_metrics_and_undefined_classes_use_full_validation_threshold():
    flags = np.array([1, 0, 1, 0], dtype=np.uint8)
    y = np.array([0, 1, 0, 1])
    scores = np.array([0.1, 0.9, 0.6, 0.4])
    metrics = subgroup_metrics(y, scores, flags, 0.5)
    assert metrics["seen"]["rows"] == 2 and metrics["seen"]["anomalies"] == 0
    assert metrics["seen"]["average_precision"] is None
    assert metrics["seen"]["fp"] == 1 and metrics["seen"]["recall"] is None
    unseen = metrics["unseen"]
    assert unseen["rows"] == unseen["anomalies"] == 2
    assert unseen["tp"] == unseen["fn"] == 1
    assert unseen["f1"] == pytest.approx(2 / 3)
    assert unseen["roc_auc"] is unseen["false_positive_rate"] is None
    empty = subgroup_metrics(y, scores, np.ones(4, dtype=np.uint8), 0.5)["unseen"]
    assert empty["rows"] == empty["tp"] == 0 and empty["f1"] is None
    with pytest.raises(DatasetError, match="row-aligned"):
        subgroup_metrics(y, scores, flags[:-1], 0.5)


def test_feature_ablation_signed_deltas_and_unavailable_pairs():
    rows = [{"model_id": "logistic_unweighted", "feature_set": f, "status": "completed",
             "validation": {"average_precision": ap, "f1": f1}}
            for f, ap, f1 in (("A", 0.4, 0.5), ("B", 0.8, 0.7), ("C", 0.7, 0.6))]
    changes = ablation_deltas(rows)
    first, second = [change for change in changes if change["baseline_model"] == change["changed_model"]
                     == "logistic_unweighted"]
    assert first["delta_average_precision"] == pytest.approx(0.4)
    assert first["delta_f1"] == pytest.approx(0.2)
    assert second["delta_average_precision"] == pytest.approx(-0.1)
    assert second["delta_f1"] == pytest.approx(-0.1)
    for change in changes:
        if change["baseline_model"] != "logistic_unweighted" or change["kind"] == "class_weight":
            assert change["delta_average_precision"] is change["delta_f1"] is None


def test_verified_validation_flags_reject_swapped_rows_even_after_rehash(source, tmp_path):
    protocol = "chronological"
    name = "chronological_v1"
    features = tmp_path / "features"
    feature_store.run_features(*source, features, (protocol,), ("A",))
    root = features / name
    report_path = root / "feature_report.json"
    path = root / "feature_set_a/feature_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    schema = load_schema(path.parent / "feature_schema.json")
    relative = "shared/pattern_seen_validation.npy"
    flags = np.load(root / relative, allow_pickle=False)
    seen, unseen = [int(np.flatnonzero(flags == value)[0]) for value in (1, 0)]
    flags[[seen, unseen]] = flags[[unseen, seen]]
    np.save(root / relative, flags, allow_pickle=False)
    manifest["partitions"]["validation"]["pattern_seen"] = feature_store._entry(
        root, relative, matrix.binary_identity(flags, len(flags))
    )
    split = read_split(source[3] / name)
    refreshed = feature_store._manifest(schema.document(), split, manifest["partitions"], manifest["schema"])
    path.write_text(json.dumps(refreshed), encoding="utf-8")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["artifact_ids"]["A"] = refreshed["artifact_id"]
    report_path.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(DatasetError, match="pattern flags differ"):
        list(verified_training_data(*source, features, (protocol,), "A", validation_patterns=True))


def test_advanced_suite_resume_failure_publication_native_reload_and_report(source, tmp_path, monkeypatch, capsys):
    pytest.importorskip("xgboost")
    root, database, report, splits = source
    features, output = tmp_path / "features", tmp_path / "candidates"
    protocol, name = "chronological", "chronological_v1"
    feature_store.run_features(*source, features, (protocol,))
    membership = splits / name / "membership.csv"
    original_membership = hashlib.sha256(membership.read_bytes()).hexdigest()
    args = ["--data-dir", str(root), "--database", str(database), "--report", str(report), "--splits", str(splits),
            "--features", str(features), "--output", str(output), "--protocol", protocol]
    assert train_cli.main(args) == 0
    capsys.readouterr()

    original_load = experiment._load_model

    def interrupt_candidate_reload(directory, model):
        if directory.parent.name == "feature_set_c" and model == "xgboost":
            assert (directory / experiment.XGB_MODEL_NAME).is_file()
            raise RuntimeError("controlled reload failure before publication")
        return original_load(directory, model)

    with monkeypatch.context() as patch:
        patch.setattr(experiment, "_load_model", interrupt_candidate_reload)
        with pytest.warns(UserWarning, match="max_samples"):
            assert train_cli.main([*args, "--suite", "task3.2"]) == 1
    run_text = capsys.readouterr().out
    failed_run = json.loads(run_text)
    assert len(failed_run["candidates"]) == 12 and len(failed_run["failures"]) == 1
    missing = experiment.candidate_directory(output, protocol, "C", "xgboost")
    assert not missing.exists()
    assert not list(output.rglob(".experiment-stage-*"))
    run_report = tmp_path / "run.json"
    run_report.write_text(run_text, encoding="utf-8")
    partial = tmp_path / "comparison-partial"
    assert train_cli.main([*args, "--compare", str(partial), "--run-report", str(run_report)]) == 1
    assert json.loads((partial / JSON_NAME).read_text(encoding="utf-8"))["status_counts"] == {
        "completed": 16, "failed": 1, "incomplete": 0,
    }
    capsys.readouterr()

    def reject_refit(*args, **kwargs):
        pytest.fail("Resume must verify existing candidate bytes without refitting")

    monkeypatch.setattr(IsolationForest, "fit", reject_refit)
    assert train_cli.main([*args, "--suite", "task3.2"]) == 0
    resumed = json.loads(capsys.readouterr().out)
    assert len(resumed["reused"]) == 12 and len(resumed["candidates"]) == 1
    assert (missing / experiment.XGB_MODEL_NAME).is_file()
    assert not (missing / experiment.MODEL_NAME).exists()
    assert train_cli.main([*args, "--configuration", "C", "--model", "xgboost"]) == 1
    assert hashlib.sha256(membership.read_bytes()).hexdigest() == original_membership

    result = tmp_path / "comparison"
    assert train_cli.main([*args, "--compare", str(result)]) == 0
    comparison = json.loads((result / JSON_NAME).read_text(encoding="utf-8"))
    assert comparison["status_counts"] == {"completed": 17, "failed": 0, "incomplete": 0}
    assert "Pattern recurrence subgroups" in (result / MARKDOWN_NAME).read_text(encoding="utf-8")
    assert train_cli.main([*args, "--compare", str(result)]) == 1
    candidates = comparison["protocols"][name]["candidates"]
    assert len({row["configuration_id"] for row in candidates}) == 17
    datasets = verified_training_data(*source, features, (protocol,), ("A", "B"))
    data, different = tuple(datasets)
    assert data.validation_pattern_seen is None
    for model in experiment.TREE_MODEL_IDS:
        directory = experiment.candidate_directory(output, protocol, "A", model)
        restored = experiment.load_trusted_model(directory, data.schema)
        scores = np.load(directory / experiment.SCORES_NAME, allow_pickle=False)
        assert np.array_equal(restored.score_anomaly(data.validation.X), scores)
        with pytest.raises(DatasetError, match="expected feature schema"):
            experiment.load_trusted_model(directory, different.schema)
