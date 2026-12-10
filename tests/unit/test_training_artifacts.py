"""Synthetic artifact compatibility and candidate publication checks."""

import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from logintel.features import feature_store, matrix, split_cli, splitting
from logintel.features.schema import load_schema
from logintel.ingestion.dataset import DatasetError
from logintel.training import data as training_data
from logintel.training import experiment, train_cli


@pytest.fixture
def feature_root(source, tmp_path):
    output = tmp_path / "features"
    feature_store.run_features(*source, output, splitting.PROTOCOLS)
    return output


def _load(source, feature_root, protocol="chronological", configuration="A"):
    pair, = training_data.verified_training_data(*source, feature_root, (protocol,), configuration)
    return pair


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _save(path, document):
    path.write_text(json.dumps(document), encoding="utf-8")


def test_train_validation_alignment_and_no_test_arrays_opened(source, feature_root, monkeypatch):
    opened_matrices = []
    opened_arrays = []
    load_matrix = training_data.load_npz
    load_array = np.load

    def checked_matrix(path):
        assert "test" not in Path(path).stem
        opened_matrices.append(Path(path).stem)
        return load_matrix(path)

    def checked_array(path, **kwargs):
        assert "test" not in Path(path).stem
        assert not kwargs.get("allow_pickle")
        opened_arrays.append(Path(path).stem)
        return load_array(path, **kwargs)

    monkeypatch.setattr(training_data, "load_npz", checked_matrix)
    monkeypatch.setattr(training_data.np, "load", checked_array)
    pair = _load(source, feature_root, configuration="B")
    assert opened_matrices == ["X_train", "X_validation"]
    assert opened_arrays.count("y_train") == opened_arrays.count("y_validation") == 1
    assert not hasattr(pair, "test")
    assert pair.schema.configuration == "B"
    assert not set(pair.train.row_ids) & set(pair.validation.row_ids)
    for partition in (pair.train, pair.validation):
        assert partition.row_ids == tuple(sorted(partition.row_ids))
        assert partition.y.tolist() == [1 - int(block[-2:]) % 2 for block in partition.row_ids]
        assert partition.X.shape == (len(partition.row_ids), pair.schema.dimension)


@pytest.mark.parametrize(("file", "error"), [
    ("feature_set_a/X_train.npz", "checksum"),
    ("shared/y_test.npy", "checksum"),  # Integrity-only, with zero test arrays decoded.
    ("shared/rows_validation.txt", "checksum"),
])
def test_corrupt_feature_files_are_rejected(source, feature_root, file, error):
    path = feature_root / "chronological_v1" / file
    path.write_bytes(path.read_bytes() + b"invalid")
    with pytest.raises(DatasetError, match=error):
        _load(source, feature_root)


def test_partial_feature_artifact_and_incompatible_version(source, feature_root):
    folder = feature_root / "chronological_v1" / "feature_set_a"
    manifest = folder / "feature_manifest.json"
    document = _json(manifest)
    _save(manifest, {**document, "artifact_version": 999})
    with pytest.raises(DatasetError, match="semantic identity"):
        _load(source, feature_root)
    _save(manifest, document)
    (folder / "X_validation.npz").unlink()
    with pytest.raises(FileNotFoundError):
        _load(source, feature_root)


@pytest.mark.parametrize(("replacement", "error"), [
    ("chronological_v1/feature_set_b", "ordered feature schema"),
    ("stratified_v1/feature_set_a", "incompatible with the selected split"),
])
def test_cannot_mix_protocol_or_feature_configuration(source, feature_root, replacement, error):
    victim = feature_root / "chronological_v1/feature_set_a/feature_schema.json"
    shutil.copyfile(feature_root / replacement / victim.name, victim)
    with pytest.raises((ValueError, DatasetError), match=error):
        _load(source, feature_root)


@pytest.mark.parametrize("role", ["rows", "target", "matrix"])
def test_rehashed_feature_corruption_still_fails_validation(source, feature_root, role):
    root = feature_root / "chronological_v1"
    split = split_cli.read_split(source[3] / "chronological_v1")
    bundle = root / "feature_set_a"
    schema = load_schema(bundle / "feature_schema.json")
    path = bundle / "feature_manifest.json"
    original = _json(path)
    artifacts = original["partitions"]["validation"]
    relative = artifacts[role]["path"]
    payload = root / relative
    if role == "rows":
        rows = payload.read_bytes().splitlines(keepends=True)
        rows[:2] = rows[1::-1]
        payload.write_bytes(b"".join(rows))
        digest = feature_store._entry(root, relative, "")["file_sha256"]
    elif role == "target":
        y = np.load(payload, allow_pickle=False)
        swap = int(np.flatnonzero(y != y[0])[0])
        y[[0, swap]] = y[[swap, 0]]
        np.save(payload, y, allow_pickle=False)
        digest = matrix.binary_identity(y, len(y))
    else:
        X = feature_store.load_npz(payload)
        X.data[0] = np.nan
        feature_store.save_npz(payload, X)
        digest = matrix.matrix_identity(X)
    artifacts[role] = feature_store._entry(root, relative, digest)
    modified = feature_store._manifest(schema.document(), split, original["partitions"], original["schema"])
    _save(path, modified)
    report_path = root / "feature_report.json"
    report = _json(report_path)
    report["artifact_ids"]["A"] = modified["artifact_id"]
    _save(report_path, report)
    with pytest.raises(DatasetError, match="row identity or target" if role != "matrix" else "finite and positive"):
        _load(source, feature_root)


def test_cli_end_to_end_and_trusted_reload(source, feature_root, tmp_path, monkeypatch):
    root, database, report, splits = source
    output = tmp_path / "experiments"
    base_args = ["--data-dir", str(root), "--database", str(database), "--report", str(report), "--splits", str(splits),
                 "--features", str(feature_root), "--output", str(output)]
    calls = []
    open_eligible = training_data.open_eligible_store

    def tracked_eligible(*args):
        calls.append(args)
        return open_eligible(*args)

    monkeypatch.setattr(training_data, "open_eligible_store", tracked_eligible)
    assert train_cli.main([*base_args, "--protocol", "both", "--configuration", "A", "--model", "all"]) == 0
    assert len(calls) == 1
    assert train_cli.main(base_args) == 1  # Refuse existing candidates before source re-verification.
    assert len(calls) == 1
    for protocol in splitting.PROTOCOLS:
        data = _load(source, feature_root, protocol)
        for model in experiment.MODEL_IDS:
            directory = experiment.candidate_directory(output, protocol, "A", model)
            assert train_cli.main(["--inspect", str(directory)]) == 0
            candidate = experiment.inspect_candidate(directory)
            restored = experiment.load_trusted_model(directory, data.schema)
            scores = np.load(directory / experiment.SCORES_NAME, allow_pickle=False)
            assert np.array_equal(scores, restored.score_anomaly(data.validation.X))
            assert candidate["verification"]["exact_reload_score_and_decision_parity"]
            assert candidate["validation"]["rows"] == len(data.validation.row_ids)
            if model == "dummy_normal":
                assert candidate["decision_threshold"] is candidate["threshold_selected_on"] is None
                assert candidate["validation"]["fn"] == data.validation.y.sum()
            else:
                assert candidate["threshold_selected_on"] == "validation"
            wrong_schema = load_schema(feature_root / splitting.PROTOCOL_VERSIONS[protocol] /
                                       "feature_set_b" / "feature_schema.json")
            with pytest.raises(DatasetError, match="expected feature schema"):
                experiment.load_trusted_model(directory, wrong_schema)
    assert train_cli.main([*base_args, "--protocol", "chronological", "--configuration", "C",
                           "--model", "logistic_balanced"]) == 0
    assert experiment.candidate_directory(output, "chronological", "C", "logistic_balanced").is_dir()
    with pytest.raises(SystemExit, match="2"):
        train_cli.main([*base_args, "--test"])


def test_reproducible_experiment_identity_and_failed_write(source, feature_root, tmp_path, monkeypatch):
    data = _load(source, feature_root)
    first = experiment.run_candidate(data, tmp_path / "one", "statistical_rarity")
    second = experiment.run_candidate(data, tmp_path / "two", "statistical_rarity")
    assert first["experiment_id"] == second["experiment_id"]
    assert first["configuration_id"] == second["configuration_id"]
    assert first["execution_id"] != second["execution_id"]
    assert first["files"][experiment.MODEL_NAME] == second["files"][experiment.MODEL_NAME]
    with pytest.raises(FileExistsError, match="Candidate output exists"):
        experiment.run_candidate(data, tmp_path / "one", "statistical_rarity")

    def interrupted(*args, **kwargs):
        raise OSError("synthetic persistence failure")

    output = tmp_path / "failure"
    monkeypatch.setattr(experiment.joblib, "dump", interrupted)
    with pytest.raises(OSError, match="persistence failure"):
        experiment.run_candidate(data, output, "logistic_unweighted")
    assert not list(output.rglob("experiment.json"))
    assert not list(output.rglob(".experiment-stage-*"))
    assert not experiment.candidate_directory(output, "chronological", "A", "logistic_unweighted").exists()


def test_candidate_inspection_rejects_corruption_without_loading_pickle(source, feature_root, tmp_path, monkeypatch):
    data = _load(source, feature_root)
    result = experiment.run_candidate(data, tmp_path / "experiments", "logistic_balanced")
    directory = Path(result["directory"])
    monkeypatch.setattr(experiment.joblib, "load", lambda *_: pytest.fail("Metadata inspection must only read bytes"))
    assert experiment.inspect_candidate(directory)["experiment_id"] == result["experiment_id"]
    scores = directory / experiment.SCORES_NAME
    scores.write_bytes(b"corrupt")
    with pytest.raises(DatasetError, match="Candidate checksum"):
        experiment.inspect_candidate(directory)
